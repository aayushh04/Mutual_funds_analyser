"""Portfolio holdings: what a fund owns, grouped by sector, with each stock's weight.

Finance background
------------------
SEBI requires every fund house to publish each scheme's full portfolio every month
(the "monthly portfolio disclosure"). Each line is one holding and its weight as a
% of the fund's net assets ("% to NAV"). Direct and Regular plans of a scheme share
one portfolio, so their holdings are the same.

Portfolio overlap: the share of two funds' money that sits in the same stocks
(the sum, over stocks both own, of the smaller of the two weights). High overlap means
buying both adds little diversification.

Data source: the holdings on Groww's public fund pages (see src/groww.py). The official
source is always the AMC's monthly portfolio file.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from itertools import combinations
from typing import Any, Optional

import pandas as pd

from src.data import DataError
from src.groww import PAGE_URL, get_fund_page, normalise, to_date

EQUITY_FUND_MIN = 50.0  # % in stocks above which holdings are grouped by sector, not by instrument

# Groww's asset type ("nature") -> group name for holdings that are not stocks.
ASSET_GROUPS = {"DEBT": "Debt & money market", "CASH": "Cash & receivables", "REALEST": "REITs & InvITs",
                "MF": "Mutual fund units"}
DERIVATIVES = "Derivatives (hedges)"
# Futures and options. Funds mostly sell futures against stocks they hold (arbitrage or hedging), so these
# lines carry negative weights; they are grouped apart so they don't net down a stock sector.
_DERIVATIVE = re.compile(r"futur|derivativ|\boption", re.IGNORECASE)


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
    table: pd.DataFrame  # columns: Holding, Key, Sector, Asset, Instrument, Weight (%)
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
# Parsing and grouping (pure functions)
# ---------------------------------------------------------------------------

def parse_scheme(payload: Any, search_id: str) -> Holdings:
    """Build Holdings from Groww's scheme JSON. Raises DataError if there are no holdings."""
    if not isinstance(payload, dict):
        raise DataError("The holdings source sent a response we could not read.")
    rows = [h for h in (payload.get("holdings") or []) if isinstance(h, dict)]
    if not rows:
        raise DataError("No holdings are published for this fund on the source site.")
    table = pd.DataFrame({
        "Holding": [str(h.get("company_name") or "Unnamed holding").strip() for h in rows],
        # Same stock across funds: Groww's stock id when it has one, else the normalised name.
        "Key": [str(h.get("stock_search_id") or "").strip() or normalise(str(h.get("company_name") or ""))
                for h in rows],
        "Sector": [str(h.get("sector_name") or "Unspecified").strip() for h in rows],
        "Asset": [str(h.get("nature_name") or "OTHER").strip().upper() for h in rows],
        "Instrument": [str(h.get("instrument_name") or "Other").strip() for h in rows],
        "Weight (%)": pd.to_numeric(pd.Series([h.get("corpus_per") for h in rows]), errors="coerce").fillna(0.0),
    })
    table = table.sort_values("Weight (%)", ascending=False, kind="stable").reset_index(drop=True)
    aum = pd.to_numeric(pd.Series([payload.get("aum")]), errors="coerce").iloc[0]
    return Holdings(
        fund_name=str(payload.get("scheme_name") or payload.get("fund_name") or "").strip(),
        portfolio_date=to_date(rows[0].get("portfolio_date")),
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
# Portfolio overlap (pure functions)
# ---------------------------------------------------------------------------

def stock_weights(h: Holdings) -> pd.DataFrame:
    """Stocks held (Indian and foreign, no derivatives), one row per stock: Key, Holding, Weight (%)."""
    stocks = h.table[_is_stock(h.table)]
    return (stocks.groupby("Key", sort=False)
            .agg(Holding=("Holding", "first"), **{"Weight (%)": ("Weight (%)", "sum")})
            .reset_index())


def overlap(a: Holdings, b: Holdings) -> tuple[float, pd.DataFrame]:
    """Overlap % of two portfolios and the stocks they share.

    Overlap = sum over common stocks of min(weight in A, weight in B), in % of each fund's net
    assets: the part of the money that sits in the same stocks in both funds. Returns
    (overlap %, table of common stocks with columns Holding, A (%), B (%), Common (%), biggest first).
    """
    both = stock_weights(a).merge(stock_weights(b), on="Key", suffixes=(" A", " B"))
    table = pd.DataFrame({
        "Holding": both["Holding A"],
        "A (%)": both["Weight (%) A"],
        "B (%)": both["Weight (%) B"],
        "Common (%)": both[["Weight (%) A", "Weight (%) B"]].min(axis=1),
    }).sort_values("Common (%)", ascending=False, kind="stable").reset_index(drop=True)
    return float(table["Common (%)"].sum()), table


def only_in(a: Holdings, b: Holdings) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Stocks only one fund of the pair holds: (in A but not B, in B but not A).

    Each table has Holding and Weight (%), biggest first. Together with the common stocks they
    cover every stock either fund holds.
    """
    wa, wb = stock_weights(a), stock_weights(b)

    def rest(x: pd.DataFrame, y: pd.DataFrame) -> pd.DataFrame:
        out = x.loc[~x["Key"].isin(y["Key"]), ["Holding", "Weight (%)"]]
        return out.sort_values("Weight (%)", ascending=False, kind="stable").reset_index(drop=True)

    return rest(wa, wb), rest(wb, wa)


def overlap_matrix(portfolios: dict[str, Holdings]) -> pd.DataFrame:
    """Pairwise overlap %, one row and one column per fund (the diagonal is left empty)."""
    names = list(portfolios)
    out = pd.DataFrame(index=names, columns=names, dtype=float)
    for x, y in combinations(names, 2):
        out.loc[x, y] = out.loc[y, x] = overlap(portfolios[x], portfolios[y])[0]
    return out


def overlap_level(pct: float) -> str:
    """Plain-English reading of an overlap %: LOW under 30, MODERATE to 50, HIGH above (a common rule of thumb)."""
    return "LOW" if pct < 30 else "MODERATE" if pct <= 50 else "HIGH"


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------

def get_holdings(scheme_code: int, scheme_name: str) -> tuple[Optional[Holdings], str]:
    """This fund's latest portfolio, from its cached Groww page. Returns (holdings, "") or (None, error message)."""
    page, error = get_fund_page(scheme_code, scheme_name)
    if page is None:
        return None, error.replace("fund details", "holdings")
    try:
        return parse_scheme(page, str(page.get("search_id") or "")), ""
    except DataError as err:
        return None, str(err)


if __name__ == "__main__":
    holdings, error = get_holdings(118955, "HDFC Flexi Cap Fund - Growth Option - Direct Plan")
    if holdings is None:
        print(error)
    else:
        print(holdings.fund_name, holdings.portfolio_date, holdings.aum_cr, len(holdings.table))
        print(group_weights(with_groups(holdings)).head(12).to_string(index=False))
