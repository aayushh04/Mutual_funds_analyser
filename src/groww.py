"""Fund pages from Groww: finding a fund, downloading its page, and reading its facts.

Data source
-----------
mfapi.in has NAVs only. Holdings, expense ratios, exit loads and fund managers come from
the JSON behind Groww's public fund pages: the same unofficial, undocumented endpoints its
website uses. They are free and need no key, but can change or be blocked without notice,
so every failure becomes a friendly message instead of a crash. The official sources are
the fund house's monthly portfolio file and its scheme documents.

Lookup: Groww's search does not accept AMFI scheme codes and lists Direct plans only, so we
search by the fund's name. Each result carries its AMFI code; we take the result whose code
matches, else the one whose name matches closely enough. Direct and Regular plans share one
portfolio and fund manager, so the Direct plan's page serves both.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any, Optional

import pandas as pd
import requests
import streamlit as st

from src.data import DataError

SEARCH_URL = "https://groww.in/v1/api/search/v1/entity"
SCHEME_URL = "https://groww.in/v1/api/data/mf/web/v2/scheme/search/{}"
PAGE_URL = "https://groww.in/mutual-funds/{}"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; MF-Analyser/1.0)", "Accept": "application/json"}
TIMEOUT = (4, 10)  # short: this data is optional and must not hold up the rest of the app
MIN_NAME_MATCH = 0.85  # name similarity (0 to 1) needed when no search result has the same AMFI code

# Words that name a plan or option, not the fund itself.
_PLAN_WORD = (r"direct|regular|plan|growth|option|options|idcw|dividend|payout|reinvestment|reinvest|bonus"
              r"|income distribution cum capital withdrawal|income distribution|capital withdrawal|dir")
_PLAN_WORDS = re.compile(rf"\b(?:{_PLAN_WORD}|the|fund)\b")


# ---------------------------------------------------------------------------
# Matching a fund to Groww's listing (pure functions)
# ---------------------------------------------------------------------------

def search_query(scheme_name: str) -> str:
    """The fund's own name, without plan and option parts (what Groww's search expects).

    'HDFC Flexi Cap Fund - Growth Option - Direct Plan' -> 'HDFC Flexi Cap Fund'
    'UTI - Flexi Cap Fund. - Direct Plan - Growth'     -> 'UTI Flexi Cap Fund'
    'Axis Small Cap Fund Direct Growth'                -> 'Axis Small Cap Fund'
    A part is dropped only if it is made of plan words alone, so a fund whose own name
    contains one (e.g. 'Nippon India Growth Fund') keeps it.
    """
    plan_only = re.compile(rf"^(?:\s|{_PLAN_WORD}|[.&,])*$", re.IGNORECASE)
    parts = [p.strip(" .,") for p in re.split(r"[-–()]", scheme_name)]
    base = " ".join(p for p in parts if p and not plan_only.match(p))
    trailing = re.compile(rf"(?:\s+(?:{_PLAN_WORD}))+\s*$", re.IGNORECASE)  # 'Axis Small Cap Fund Direct Growth'
    return re.sub(r"\s+", " ", trailing.sub("", base)).strip()


def normalise(name: str) -> str:
    """Comparable form of a fund name: lower case, '&' as 'and', no punctuation or plan words."""
    name = name.lower().replace("&", " and ")
    name = re.sub(r"[^a-z0-9 ]", " ", name)
    return re.sub(r"\s+", " ", _PLAN_WORDS.sub(" ", name)).strip()


def pick_match(results: list[dict[str, Any]], scheme_code: int, scheme_name: str) -> Optional[dict[str, Any]]:
    """The search result for this fund: same AMFI code first, else the closest name above MIN_NAME_MATCH."""
    for r in results:
        if str(r.get("scheme_code")) == str(scheme_code):
            return r
    target = normalise(search_query(scheme_name))
    scored = [(SequenceMatcher(None, target, normalise(str(r.get("title", "")))).ratio(), r) for r in results]
    scored = [(s, r) for s, r in scored if r.get("search_id")]
    if not scored:
        return None
    score, best = max(scored, key=lambda t: t[0])
    return best if score >= MIN_NAME_MATCH else None


# ---------------------------------------------------------------------------
# Fund facts (pure functions)
# ---------------------------------------------------------------------------

def to_date(raw: Any) -> Optional[pd.Timestamp]:
    """Groww dates -> a plain date. '2026-10-30T18:30:00.000Z' is midnight in India written in UTC,
    so it becomes 31 Oct 2026; '01-Jan-2013' is read as day first."""
    if raw in (None, ""):
        return None
    try:
        ts = pd.Timestamp(raw) if "T" in str(raw) else pd.to_datetime(str(raw), dayfirst=True)
    except (TypeError, ValueError):
        return None
    if pd.isna(ts):
        return None
    if ts.tzinfo is not None:
        ts = ts.tz_convert("Asia/Kolkata").tz_localize(None)
    return ts.normalize()


def _number(raw: Any) -> Optional[float]:
    value = pd.to_numeric(pd.Series([raw]), errors="coerce").iloc[0]
    return None if pd.isna(value) else float(value)


def _code(raw: Any) -> Optional[int]:
    value = _number(raw)
    return None if value is None else int(value)


@dataclass(frozen=True)
class FundFacts:
    """The facts an analyst checks before recommending a scheme (one plan's page)."""

    name: str
    plan: str  # "Direct" or "Regular"
    scheme_code: Optional[int]  # AMFI code of this plan
    fund_house: str
    category: str  # e.g. "Equity · Flexi Cap"
    benchmark: str  # the scheme's official benchmark index
    expense_ratio: Optional[float]  # total expense ratio, % a year
    exit_load: str
    lock_in: str  # e.g. "3 years", or "" when there is none
    min_sip: Optional[float]
    min_lumpsum: Optional[float]
    turnover: Optional[float]  # portfolio turnover, % a year
    aum_cr: Optional[float]  # fund size, Rs crore
    plan_since: Optional[pd.Timestamp]  # this plan's launch date
    managers: list[tuple[str, Optional[pd.Timestamp]]] = field(default_factory=list)  # (name, managing since)
    source_url: str = ""


def _lock_in(raw: Any) -> str:
    """{'years': 3, 'months': None, 'days': None} -> '3 years'; nothing -> ''."""
    if not isinstance(raw, dict):
        return ""
    parts = [f"{int(v)} {unit if int(v) != 1 else unit[:-1]}" for unit in ("years", "months", "days")
             if (v := _number(raw.get(unit))) is not None and v > 0]
    return " ".join(parts)


def _managers(raw: Any) -> list[tuple[str, Optional[pd.Timestamp]]]:
    """Current managers from fund_manager_details, earliest first. (Groww's single 'fund_manager' field can be
    years out of date, so it is not used.)"""
    seen: dict[str, Optional[pd.Timestamp]] = {}
    for m in raw if isinstance(raw, list) else []:
        name = str((m or {}).get("person_name") or "").strip()
        if name and name not in seen:
            seen[name] = to_date(m.get("date_from"))
    return sorted(seen.items(), key=lambda t: (t[1] is None, t[1] or pd.Timestamp.max))


def parse_facts(payload: Any) -> FundFacts:
    """Read the fund facts from one Groww scheme page. Raises DataError if the page is empty."""
    if not isinstance(payload, dict) or not (payload.get("fund_name") or payload.get("scheme_name")):
        raise DataError("The fund details source sent a page we could not read.")
    category = " · ".join(str(payload[k]).strip() for k in ("category", "sub_category") if payload.get(k))
    exit_load = re.sub(r"\s+", " ", str(payload.get("exit_load") or "")).strip()
    search_id = str(payload.get("search_id") or "")
    return FundFacts(
        name=str(payload.get("fund_name") or payload.get("scheme_name")).strip(),
        plan=str(payload.get("plan_type") or "").strip() or "Direct",
        scheme_code=_code(payload.get("scheme_code")),
        fund_house=str(payload.get("fund_house") or "").strip(),
        category=category,
        benchmark=str(payload.get("benchmark_name") or payload.get("benchmark") or "").strip(),
        expense_ratio=_number(payload.get("expense_ratio")),
        exit_load=exit_load or "Nil",
        lock_in=_lock_in(payload.get("lock_in")),
        min_sip=_number(payload.get("min_sip_investment")),
        min_lumpsum=_number(payload.get("min_investment_amount")),
        turnover=_number(payload.get("portfolio_turnover")),
        aum_cr=_number(payload.get("aum")),
        plan_since=to_date(payload.get("launch_date")),
        managers=_managers(payload.get("fund_manager_details")),
        source_url=PAGE_URL.format(search_id) if search_id else "",
    )


# ---------------------------------------------------------------------------
# Network
# ---------------------------------------------------------------------------

def _get_json(url: str, params: Optional[dict[str, Any]] = None) -> Any:
    """GET JSON from Groww; raises DataError with a friendly message."""
    try:
        response = requests.get(url, params=params, headers=HEADERS, timeout=TIMEOUT)
        response.raise_for_status()
        return response.json()
    except requests.Timeout:
        problem = "the request timed out"
    except requests.ConnectionError:
        problem = "the site could not be reached"
    except requests.HTTPError as exc:
        problem = f"the site returned an error (HTTP {exc.response.status_code})"
    except ValueError:
        problem = "the site sent a response we could not read"
    raise DataError(f"Could not load fund details: {problem}. Please try again later.")


def fetch_page(search_id: str) -> dict[str, Any]:
    """Download one scheme page. A renamed fund answers with HTTP 308 and an empty page that carries its
    new id (e.g. 'hdfc-equity-fund-growth' -> 'hdfc-flexi-cap-fund-regular-growth'); that is followed once."""
    payload = _get_json(SCHEME_URL.format(search_id))
    moved = payload.get("search_id") if isinstance(payload, dict) else None
    if isinstance(payload, dict) and payload.get("scheme_code") is None and moved and moved != search_id:
        payload = _get_json(SCHEME_URL.format(moved))
    if not isinstance(payload, dict) or payload.get("scheme_code") is None:
        raise DataError("This fund's page on the details source is empty.")
    return payload


def find_search_id(scheme_code: int, scheme_name: str) -> str:
    """Groww's id for this fund (its Direct plan page)."""
    query = search_query(scheme_name)
    found = _get_json(SEARCH_URL, {"app": "false", "entity_type": "scheme", "page": 0, "q": query, "size": 10})
    results = found.get("content") if isinstance(found, dict) else None
    match = pick_match(results or [], scheme_code, scheme_name)
    if match is None:
        raise DataError(f'Could not find "{query}" on the fund details source.')
    return str(match["search_id"])


@st.cache_data(ttl=3 * 3600, show_spinner="Loading fund details...")
def get_fund_page(scheme_code: int, scheme_name: str) -> tuple[Optional[dict[str, Any]], str]:
    """This fund's Groww page (Direct plan), cached for 3 hours. Returns (page, "") or (None, error message).

    Failures are cached too, so a blocked or slow source costs one wait, not one on every rerun.
    """
    try:
        return fetch_page(find_search_id(scheme_code, scheme_name)), ""
    except DataError as err:
        return None, str(err)


def get_facts(scheme_code: int, scheme_name: str) -> tuple[Optional[FundFacts], str]:
    """This fund's facts, from its cached page. Returns (facts, "") or (None, error message)."""
    page, error = get_fund_page(scheme_code, scheme_name)
    if page is None:
        return None, error
    try:
        return parse_facts(page), ""
    except DataError as err:
        return None, str(err)
