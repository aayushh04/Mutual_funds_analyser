"""Portfolio holdings: what a fund owns, grouped by sector, with each stock's weight.

Finance background
------------------
SEBI requires every fund house to publish each scheme's full portfolio every month
(the "monthly portfolio disclosure"). Each line is one holding and its weight as a
% of the fund's net assets ("% to NAV"). Direct and Regular plans of a scheme share
one portfolio, so their holdings are the same.

Data source
-----------
mfapi.in has NAVs only, no holdings. This module reads the holdings that Groww shows
on its public fund pages, through the same (unofficial, undocumented) JSON endpoints
its website uses. They are free and need no key, but they can change or be blocked
without notice, so every failure becomes a friendly message instead of a crash.
The official source is always the AMC's monthly portfolio file.

Lookup: Groww's search does not accept AMFI scheme codes, so we search by the fund's
name. Each result carries its AMFI code; we take the result whose code matches, else
the result whose name matches closely enough.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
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
TIMEOUT = (4, 10)  # short: holdings are optional and must not hold up the rest of the app
MIN_NAME_MATCH = 0.85  # name similarity (0 to 1) needed when no search result has the same AMFI code
EQUITY_FUND_MIN = 50.0  # % in stocks above which holdings are grouped by sector, not by instrument

# Groww's asset type ("nature") -> group name for holdings that are not stocks.
ASSET_GROUPS = {"DEBT": "Debt & money market", "CASH": "Cash & receivables", "REALEST": "REITs & InvITs",
                "MF": "Mutual fund units"}
DERIVATIVES = "Derivatives (hedges)"
# Futures and options. Funds mostly sell futures against stocks they hold (arbitrage or hedging), so these
# lines carry negative weights; they are grouped apart so they don't net down a stock sector.
_DERIVATIVE = re.compile(r"futur|derivativ|\boption", re.IGNORECASE)
_PLAN_WORDS = re.compile(r"\b(direct|regular|plan|growth|option|idcw|dividend|the|fund)\b")


def _is_derivative(table: pd.DataFrame) -> pd.Series:
    """True for futures and options lines."""
    return table["Instrument"].str.contains(_DERIVATIVE)


def _is_stock(table: pd.DataFrame) -> pd.Series:
    """True for shares the fund holds (Indian or foreign), not derivatives on them."""
    return (table["Asset"] == "EQUITY") & ~_is_derivative(table)


@dataclass(frozen=True)
class Holdings:
    """One fund's latest disclosed portfolio."""

    fund_name: str
    portfolio_date: Optional[pd.Timestamp]
    aum_cr: Optional[float]  # assets under management, Rs crore (1 crore = 1,00,00,000)
    table: pd.DataFrame  # columns: Holding, Sector, Asset, Instrument, Weight (%)
    source_url: str

    @property
    def equity_share(self) -> float:
        """% of the fund in stocks it holds (before any hedges)."""
        return float(self.table.loc[_is_stock(self.table), "Weight (%)"].sum())

    @property
    def by_sector(self) -> bool:
        """True for a mostly-equity fund (group by sector); False for debt-heavy funds (group by instrument)."""
        return self.equity_share >= EQUITY_FUND_MIN


# ---------------------------------------------------------------------------
# Matching a fund to Groww's listing (pure functions)
# ---------------------------------------------------------------------------

def search_query(scheme_name: str) -> str:
    """'HDFC Flexi Cap Fund - Growth Option - Direct Plan' -> 'HDFC Flexi Cap Fund' (what Groww's search expects)."""
    base = re.split(r"\s+[-–]\s+|\(", scheme_name, maxsplit=1)[0]
    base = re.sub(r"\b(direct|regular|plan|growth|option|idcw)\b", " ", base, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", base).strip(" -")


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
# Parsing and grouping (pure functions)
# ---------------------------------------------------------------------------

def _portfolio_date(raw: Any) -> Optional[pd.Timestamp]:
    """'2026-10-30T18:30:00.000Z' (midnight in India, written in UTC) -> 31 Oct 2026."""
    try:
        ts = pd.Timestamp(raw)
    except (TypeError, ValueError):
        return None
    if pd.isna(ts):
        return None
    if ts.tzinfo is not None:
        ts = ts.tz_convert("Asia/Kolkata").tz_localize(None)
    return ts.normalize()


def parse_scheme(payload: Any, search_id: str) -> Holdings:
    """Build Holdings from Groww's scheme JSON. Raises DataError if there are no holdings."""
    if not isinstance(payload, dict):
        raise DataError("The holdings source sent a response we could not read.")
    rows = [h for h in (payload.get("holdings") or []) if isinstance(h, dict)]
    if not rows:
        raise DataError("No holdings are published for this fund on the source site.")
    table = pd.DataFrame({
        "Holding": [str(h.get("company_name") or "Unnamed holding").strip() for h in rows],
        "Sector": [str(h.get("sector_name") or "Unspecified").strip() for h in rows],
        "Asset": [str(h.get("nature_name") or "OTHER").strip().upper() for h in rows],
        "Instrument": [str(h.get("instrument_name") or "Other").strip() for h in rows],
        "Weight (%)": pd.to_numeric(pd.Series([h.get("corpus_per") for h in rows]), errors="coerce").fillna(0.0),
    })
    table = table.sort_values("Weight (%)", ascending=False, kind="stable").reset_index(drop=True)
    aum = pd.to_numeric(pd.Series([payload.get("aum")]), errors="coerce").iloc[0]
    return Holdings(
        fund_name=str(payload.get("scheme_name") or payload.get("fund_name") or "").strip(),
        portfolio_date=_portfolio_date(rows[0].get("portfolio_date")),
        aum_cr=None if pd.isna(aum) else float(aum),
        table=table,
        source_url=PAGE_URL.format(search_id),
    )


def with_groups(h: Holdings) -> pd.DataFrame:
    """Holdings table plus a Group column.

    Mostly-equity fund: stocks by their sector; everything else by asset type (debt, cash, REITs),
    so a bank's deposit doesn't count towards the 'Financial' stock sector.
    Debt-heavy fund: by instrument (Treasury bills, government securities, commercial paper...),
    which is how a debt portfolio is read.
    Either way, futures and options form their own group (see DERIVATIVES).
    """
    t = h.table.copy()
    if h.by_sector:
        sector = t["Sector"].where(t["Sector"].str.lower() != "unspecified", "Other")
        t["Group"] = sector.where(_is_stock(t), t["Asset"].map(ASSET_GROUPS).fillna("Other"))
    else:
        cash = t["Asset"] == "CASH"
        t["Group"] = t["Instrument"].where(~cash, ASSET_GROUPS["CASH"])
    t.loc[_is_derivative(t), "Group"] = DERIVATIVES
    return t


def group_weights(grouped: pd.DataFrame) -> pd.DataFrame:
    """One row per group: Group, Weight (%), Holdings (count), biggest first."""
    out = (grouped.groupby("Group", sort=False)
           .agg(**{"Weight (%)": ("Weight (%)", "sum"), "Holdings": ("Holding", "size")})
           .reset_index())
    return out.sort_values("Weight (%)", ascending=False, kind="stable").reset_index(drop=True)


def holdings_in_group(grouped: pd.DataFrame, group: str) -> pd.DataFrame:
    """Holdings inside one group with their weight in the fund and their share of the group, biggest first."""
    part = grouped.loc[grouped["Group"] == group, ["Holding", "Instrument", "Weight (%)"]].copy()
    total = part["Weight (%)"].sum()
    part["Share of group (%)"] = part["Weight (%)"] / total * 100 if total else float("nan")
    return part.sort_values("Weight (%)", ascending=False, kind="stable").reset_index(drop=True)


def asset_mix(h: Holdings) -> dict[str, float]:
    """% in stocks, debt, cash, derivatives (hedges, usually negative) and other assets; non-zero ones only."""
    label = h.table["Asset"].map({"EQUITY": "Stocks", "DEBT": "Debt", "CASH": "Cash"}).fillna("Other")
    label = label.where(~_is_derivative(h.table), "Derivatives")
    mix = h.table.groupby(label)["Weight (%)"].sum()
    order = [k for k in ("Stocks", "Debt", "Cash", "Derivatives", "Other") if k in mix and abs(mix[k]) >= 0.005]
    return {k: float(mix[k]) for k in order}


def securities_count(h: Holdings) -> int:
    """Number of securities held: every line except cash, receivables and derivatives."""
    return int(((h.table["Asset"] != "CASH") & ~_is_derivative(h.table)).sum())


def has_derivatives(h: Holdings) -> bool:
    """True if the portfolio lists any futures or options."""
    return bool(_is_derivative(h.table).any())


def top_holdings(h: Holdings, n: int = 10) -> pd.DataFrame:
    """The n biggest holdings, leaving out cash, net receivables and derivatives."""
    keep = (h.table["Asset"] != "CASH") & ~_is_derivative(h.table)
    return h.table[keep].head(n).reset_index(drop=True)


# ---------------------------------------------------------------------------
# Network
# ---------------------------------------------------------------------------

def _get_json(url: str, params: Optional[dict[str, Any]] = None) -> Any:
    """GET JSON from the holdings source; raises DataError with a friendly message."""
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
    raise DataError(f"Could not load holdings: {problem}. Please try again later.")


def fetch_holdings(scheme_code: int, scheme_name: str) -> Holdings:
    """Find the fund on Groww and download its latest disclosed portfolio."""
    query = search_query(scheme_name)
    found = _get_json(SEARCH_URL, {"app": "false", "entity_type": "scheme", "page": 0, "q": query, "size": 10})
    results = found.get("content") if isinstance(found, dict) else None
    match = pick_match(results or [], scheme_code, scheme_name)
    if match is None:
        raise DataError(f'Could not find "{query}" on the holdings source, so its portfolio is not shown.')
    search_id = str(match["search_id"])
    return parse_scheme(_get_json(SCHEME_URL.format(search_id)), search_id)


@st.cache_data(ttl=3 * 3600, show_spinner="Loading portfolio holdings...")
def get_holdings(scheme_code: int, scheme_name: str) -> tuple[Optional[Holdings], str]:
    """Cached for 3 hours (portfolios change monthly). Returns (holdings, "") or (None, error message).

    Failures are cached too, so a blocked or slow source costs one wait, not one on every rerun.
    """
    try:
        return fetch_holdings(scheme_code, scheme_name), ""
    except DataError as err:
        return None, str(err)


if __name__ == "__main__":
    holdings, error = None, ""
    try:
        holdings = fetch_holdings(118955, "HDFC Flexi Cap Fund - Growth Option - Direct Plan")
    except DataError as err:
        error = str(err)
    if holdings is None:
        print(error)
    else:
        print(holdings.fund_name, holdings.portfolio_date, holdings.aum_cr, len(holdings.table))
        print(group_weights(with_groups(holdings)).head(12).to_string(index=False))
