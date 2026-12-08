"""Nifty 50 stocks: which mutual funds hold each one, and how much of their money is in it.

Data
----
The 50 stocks come from NSE's official constituent list. Fund portfolios come
from the same unofficial Groww pages the deep-dive uses, for every actively managed equity fund in
the app's six equity categories (Direct plan, Growth option, about 250 funds).

Reading 250 portfolios takes about 500 requests, too many to make while someone waits, so this is a
monthly snapshot: `python -m src.stocks` downloads everything and writes three small CSV files in
data/. The app reads those files. Funds disclose their portfolios once a month, so a monthly refresh
loses nothing. Each run also files the portfolios into a month-by-month history, which shows what
funds bought and sold (see src/moves.py).

    data/nifty50.csv           Symbol, Company, Industry, ISIN, Key (Groww's id for the stock)
    data/equity_funds.csv      scheme_code, fund, category, portfolio_date, aum_cr, stocks, scanned_on
    data/nifty50_holdings.csv  symbol, scheme_code, weight (% of the fund's net assets)
"""

from __future__ import annotations

import io
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import Optional

import pandas as pd
import requests
import streamlit as st

from src.data import EQUITY_CATEGORIES, DataError, category_universe, fetch_scheme_list
from src.groww import HEADERS, fetch_page, find_search_id
from src.holdings import parse_scheme, stock_weights
from src.moves import record_history

# NSE's official constituent file, tried in order (niftyindices.com sometimes answers with a web page).
NIFTY50_URLS = ("https://nsearchives.nseindia.com/content/indices/ind_nifty50list.csv",
                "https://www.niftyindices.com/IndexConstituent/ind_nifty50list.csv")
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
FILES = {"nifty": "nifty50.csv", "funds": "equity_funds.csv", "holdings": "nifty50_holdings.csv"}
STALE_DAYS = 75  # a portfolio this much older than the newest one belongs to a closed or merged fund
MIN_NAME_MATCH = 0.9  # name similarity needed when Groww's stock search can't confirm a stock's id
STOCK_SEARCH_URL = "https://groww.in/v1/api/search/v1/entity"


# ---------------------------------------------------------------------------
# Nifty 50 list and matching it to fund holdings (pure functions)
# ---------------------------------------------------------------------------

def parse_nifty50(csv_text: str) -> pd.DataFrame:
    """NSE's constituent CSV -> Symbol, Company, Industry, ISIN. Raises DataError if it isn't that file."""
    try:
        raw = pd.read_csv(io.StringIO(csv_text))
    except (ValueError, pd.errors.ParserError) as err:
        raise DataError("The Nifty 50 list could not be read.") from err
    need = {"Company Name": "Company", "Industry": "Industry", "Symbol": "Symbol", "ISIN Code": "ISIN"}
    if not set(need) <= set(raw.columns) or raw.empty:
        raise DataError("The Nifty 50 list is not in the expected format.")
    out = raw[list(need)].rename(columns=need)
    for col in out:
        out[col] = out[col].astype(str).str.strip()
    out["Company"] = out["Company"].str.rstrip(".")
    return out[["Symbol", "Company", "Industry", "ISIN"]].reset_index(drop=True)


def slug(name: str) -> str:
    """How Groww writes a stock's id: 'Mahindra & Mahindra Ltd.' -> 'mahindra-mahindra-ltd',
    "Dr. Reddy's Laboratories Ltd." -> 'dr-reddys-laboratories-ltd'."""
    name = re.sub(r"['’.]", "", name.lower().replace("&", " "))
    return re.sub(r"[^a-z0-9]+", "-", name).strip("-")


def _bare(name: str) -> str:
    """A company name without case, punctuation and 'Ltd' / 'Limited', for fuzzy matching."""
    name = re.sub(r"[^a-z0-9 ]", " ", name.lower().replace("&", " and "))
    return re.sub(r"\s+", " ", re.sub(r"\b(?:ltd|limited|the)\b", " ", name)).strip()


def pick_stock(results: list[dict], isin: str, symbol: str) -> Optional[str]:
    """Groww's id for a stock from its search results: the result with the same ISIN, else the same NSE symbol."""
    for field, value in (("isin", isin), ("nse_scrip_code", symbol)):
        for r in results:
            if value and str(r.get(field) or "").upper() == value.upper() and r.get("search_id"):
                return str(r["search_id"])
    return None


def match_constituents(nifty: pd.DataFrame, names: dict[str, str],
                       searched: Optional[dict[str, str]] = None) -> pd.Series:
    """Groww's id for each Nifty 50 stock, given {Groww id: company name} seen in fund holdings.

    In order: the id Groww's stock search gave for its symbol (checked by ISIN), the slug of the
    NSE name, then the closest holding name above MIN_NAME_MATCH. Ids are needed because a renamed
    company keeps its old one (Eternal is still 'zomato-ltd'). Unmatched stocks get None.
    """
    searched = searched or {}
    bare = {key: _bare(n) for key, n in names.items()}

    def one(row: pd.Series) -> Optional[str]:
        if searched.get(row["Symbol"]):
            return searched[row["Symbol"]]
        if slug(row["Company"]) in names:
            return slug(row["Company"])
        target = _bare(row["Company"])
        scored = [(SequenceMatcher(None, target, b).ratio(), key) for key, b in bare.items()]
        best = max(scored, default=(0.0, None))
        return best[1] if best[0] >= MIN_NAME_MATCH else None

    return nifty.apply(one, axis=1) if not nifty.empty else pd.Series(dtype=object)


def equity_universe(schemes: pd.DataFrame) -> pd.DataFrame:
    """Every fund in the six equity categories, once each: scheme_code, scheme_name, category."""
    parts = [category_universe(schemes, c).assign(category=c) for c in EQUITY_CATEGORIES]
    both = pd.concat(parts, ignore_index=True)
    return both.drop_duplicates("scheme_code")[["scheme_code", "scheme_name", "category"]].reset_index(drop=True)


# ---------------------------------------------------------------------------
# Reading the snapshot (pure functions)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Snapshot:
    """Who holds each Nifty 50 stock, as of the latest monthly portfolios."""

    nifty: pd.DataFrame  # Symbol, Company, Industry, ISIN, Key
    funds: pd.DataFrame  # scheme_code, fund, category, portfolio_date, aum_cr, stocks, scanned_on
    holdings: pd.DataFrame  # symbol, scheme_code, weight

    @property
    def portfolio_date(self) -> Optional[pd.Timestamp]:
        """The month-end most funds' portfolios are from."""
        dates = self.funds["portfolio_date"].dropna()
        return None if dates.empty else dates.mode().iloc[0]


def stock_summary(snap: Snapshot) -> pd.DataFrame:
    """One row per Nifty 50 stock, most widely held first: Symbol, Stock, Sector, Funds, Share (%), Avg weight (%).

    Stock is the company's name without 'Ltd'.

    Share is the % of all scanned funds that hold the stock; Avg weight is its average % of the
    fund among the funds that hold it.
    """
    held = snap.holdings.groupby("symbol")["weight"].agg(["count", "mean"])
    out = snap.nifty[["Symbol", "Company", "Industry"]].rename(columns={"Company": "Stock", "Industry": "Sector"})
    out["Stock"] = out["Stock"].str.replace(r"\s+(?:Ltd|Limited)\.?$", "", regex=True)  # 'HDFC Bank Ltd' -> 'HDFC Bank'
    out["Funds"] = out["Symbol"].map(held["count"]).fillna(0).astype(int)
    out["Share (%)"] = out["Funds"] / max(len(snap.funds), 1) * 100
    out["Avg weight (%)"] = out["Symbol"].map(held["mean"])
    return out.sort_values(["Funds", "Stock"], ascending=[False, True], kind="stable").reset_index(drop=True)


def holders_of(snap: Snapshot, symbol: str) -> pd.DataFrame:
    """Funds holding one stock, biggest weight first: scheme_code, Fund, Category, Weight (%)."""
    rows = snap.holdings[snap.holdings["symbol"] == symbol].merge(snap.funds, on="scheme_code")
    out = rows.rename(columns={"fund": "Fund", "category": "Category", "weight": "Weight (%)"})
    out = out[["scheme_code", "Fund", "Category", "Weight (%)"]]
    return out.sort_values(["Weight (%)", "Fund"], ascending=[False, True], kind="stable").reset_index(drop=True)


def category_breakdown(snap: Snapshot, symbol: str) -> pd.DataFrame:
    """For one stock, per category: Category, Hold it, Funds (scanned in that category), Share (%)."""
    holding = holders_of(snap, symbol)["Category"].value_counts()
    scanned = snap.funds["category"].value_counts()
    cats = [c for c in EQUITY_CATEGORIES if c in scanned] + sorted(set(scanned.index) - set(EQUITY_CATEGORIES))
    out = pd.DataFrame({"Category": cats})
    out["Hold it"] = out["Category"].map(holding).fillna(0).astype(int)
    out["Funds"] = out["Category"].map(scanned).astype(int)
    out["Share (%)"] = out["Hold it"] / out["Funds"] * 100
    return out


# ---------------------------------------------------------------------------
# Loading the snapshot in the app
# ---------------------------------------------------------------------------

def read_snapshot(folder: Path = DATA_DIR) -> Snapshot:
    """Read the three CSV files. Raises DataError if any is missing or unreadable."""
    try:
        nifty = pd.read_csv(folder / FILES["nifty"], dtype=str, keep_default_na=False)
        funds = pd.read_csv(folder / FILES["funds"], parse_dates=["portfolio_date", "scanned_on"])
        holdings = pd.read_csv(folder / FILES["holdings"], dtype={"symbol": str})
    except (OSError, ValueError, pd.errors.ParserError) as err:
        raise DataError("The Nifty 50 holdings snapshot is missing. Build it with: python -m src.stocks") from err
    if nifty.empty or funds.empty:
        raise DataError("The Nifty 50 holdings snapshot is empty. Rebuild it with: python -m src.stocks")
    return Snapshot(nifty=nifty, funds=funds, holdings=holdings)


@st.cache_data(show_spinner=False)
def _cached_snapshot(folder: str, stamp: float) -> tuple[Optional[Snapshot], str]:
    try:
        return read_snapshot(Path(folder)), ""
    except DataError as err:
        return None, str(err)


def load_snapshot(folder: Path = DATA_DIR) -> tuple[Optional[Snapshot], str]:
    """The snapshot, cached until its files change. Returns (snapshot, "") or (None, error message)."""
    try:
        stamp = max((folder / f).stat().st_mtime for f in FILES.values())
    except OSError:
        stamp = 0.0
    return _cached_snapshot(str(folder), stamp)


# ---------------------------------------------------------------------------
# Building the snapshot (network; run monthly: python -m src.stocks)
# ---------------------------------------------------------------------------

def download_nifty50() -> pd.DataFrame:
    """Today's Nifty 50 constituents from NSE."""
    problem = ""
    for url in NIFTY50_URLS:
        try:
            response = requests.get(url, headers={"User-Agent": HEADERS["User-Agent"]}, timeout=(5, 20))
            response.raise_for_status()
            return parse_nifty50(response.text)
        except (requests.RequestException, DataError) as err:
            problem = str(err)
    raise DataError(f"Could not download the Nifty 50 list: {problem}")


def find_stock_id(symbol: str, isin: str) -> Optional[str]:
    """Groww's id for one stock, looked up by its NSE symbol and checked by ISIN; None if not found."""
    params = {"app": "false", "entity_type": "stocks", "page": 0, "q": symbol, "size": 5}
    try:
        response = requests.get(STOCK_SEARCH_URL, params=params, headers=HEADERS, timeout=(5, 15))
        response.raise_for_status()
        results = response.json().get("content") or []
    except (requests.RequestException, ValueError, AttributeError):
        return None
    return pick_stock(results, isin, symbol)


def scan_fund(code: int, name: str, category: str) -> Optional[tuple[dict, pd.DataFrame]]:
    """One fund's portfolio: ({fund details}, stocks with Key, Holding, Weight (%)), or None if unavailable."""
    try:
        page = fetch_page(find_search_id(code, name))
        holdings = parse_scheme(page, str(page.get("search_id") or ""))
    except DataError:
        return None
    stocks = stock_weights(holdings)
    details = {"scheme_code": int(code), "fund": name, "category": category,
               "portfolio_date": holdings.portfolio_date, "aum_cr": holdings.aum_cr, "stocks": len(stocks)}
    return details, stocks


def build_snapshot(folder: Path = DATA_DIR, workers: int = 4, log=print) -> Snapshot:
    """Download the Nifty 50 list and every equity fund's portfolio, write the three CSV files, and add
    the portfolios to the month-by-month history (src/moves.py), with NSE's month-end prices."""
    try:
        previous: Optional[Snapshot] = read_snapshot(folder)  # filed into the history too, before it is replaced
    except DataError:
        previous = None
    nifty = download_nifty50()
    universe = equity_universe(fetch_scheme_list())
    log(f"Scanning {len(universe)} equity funds with {workers} workers...")
    jobs = list(universe.itertuples(index=False))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(lambda r: scan_fund(int(r.scheme_code), r.scheme_name, r.category), jobs))
    found = [r for r in results if r is not None]
    if not found:
        raise DataError("No fund portfolios could be downloaded.")

    funds = pd.DataFrame([d for d, _ in found])
    newest = funds["portfolio_date"].max()
    fresh = funds["portfolio_date"].notna() & (funds["portfolio_date"] >= newest - pd.Timedelta(days=STALE_DAYS))
    funds = funds[fresh].reset_index(drop=True)
    funds["scanned_on"] = pd.Timestamp.today().normalize()
    keep = set(funds["scheme_code"])

    stocks = pd.concat([s.assign(scheme_code=d["scheme_code"]) for d, s in found if d["scheme_code"] in keep],
                       ignore_index=True)
    names = stocks.groupby("Key")["Holding"].agg(lambda s: s.mode().iloc[0]).to_dict()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        ids = list(pool.map(lambda r: find_stock_id(r.Symbol, r.ISIN), nifty.itertuples(index=False)))
    nifty["Key"] = match_constituents(nifty, names, dict(zip(nifty["Symbol"], ids)))
    symbol_of = dict(zip(nifty["Key"].dropna(), nifty.loc[nifty["Key"].notna(), "Symbol"]))
    held = stocks[stocks["Key"].isin(symbol_of)]
    holdings = pd.DataFrame({"symbol": held["Key"].map(symbol_of), "scheme_code": held["scheme_code"],
                             "weight": held["Weight (%)"].round(4)})
    holdings = holdings.groupby(["symbol", "scheme_code"], as_index=False)["weight"].sum()

    folder.mkdir(parents=True, exist_ok=True)
    nifty.to_csv(folder / FILES["nifty"], index=False)
    funds.sort_values(["category", "fund"]).to_csv(folder / FILES["funds"], index=False, date_format="%Y-%m-%d")
    holdings.sort_values(["symbol", "scheme_code"]).to_csv(folder / FILES["holdings"], index=False)

    log(f"Funds with a portfolio: {len(found)} of {len(universe)}; current (kept): {len(funds)}; "
        f"portfolios as of {newest:%d %b %Y}.")
    unmatched = nifty.loc[nifty["Key"].isna(), "Company"].tolist()
    log("Nifty 50 stocks not matched to holdings: " + (", ".join(unmatched) if unmatched else "none"))

    snapshots = ([(previous.funds, previous.holdings)] if previous is not None else []) + [(funds, holdings)]
    record_history(folder, snapshots, nifty, log)
    return Snapshot(nifty=nifty, funds=funds, holdings=holdings)


if __name__ == "__main__":
    try:
        build_snapshot()
    except DataError as err:
        sys.exit(str(err))
