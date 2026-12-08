"""What equity funds bought and sold in Nifty 50 stocks between two monthly portfolios.

Finance background
------------------
A monthly portfolio gives the value of each holding, not the number of shares. A bigger value
can mean the fund bought more, or only that the price went up. So we ask what last month's
holding would be worth now if the fund had done nothing, and call the difference trading:

    bought (Rs crore) = value now - value last month x (price now / price last month)

Example: Rs 100 cr of a stock last month, and its price is up 10% since. Doing nothing, the fund
would now hold Rs 110 cr of it. If it holds Rs 130 cr, it bought about Rs 20 cr; if it holds
Rs 95 cr, it sold about Rs 15 cr. A holding's value is its weight x the fund's net assets, both
from the portfolio. Positive = bought, negative = sold.

Prices come from NSE's daily price files (the "bhavcopy"). A split or bonus issue cuts the price
without changing what anyone owns (a 1:1 bonus gives twice the shares at half the price), so a
day when a price drops to about 1/2, 1/5 or 1/10 of the previous close is read as a split or
bonus and the price is adjusted for it.

Weights are published to two decimals, so a small change in a holding can be rounding alone.
Changes smaller than that rounding (or under 1%) count as "held".

Files (added to by `python -m src.stocks` every month; the last 13 months are kept)
    data/history_funds.csv     month, scheme_code, fund, category, aum_cr
    data/history_holdings.csv  month, scheme_code, symbol, weight
    data/nifty50_prices.csv    month, symbol, close, factor
`month` is the portfolio's month-end date. `factor` counts splits and bonuses: a 1:1 bonus
doubles it, so close x factor can be compared across months.
"""

from __future__ import annotations

import io
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

import numpy as np
import pandas as pd
import requests
import streamlit as st

from src.data import DataError
from src.groww import HEADERS

DATA_DIR = Path(__file__).resolve().parent.parent / "data"  # the same folder src.stocks writes to
HISTORY_FILES = {"funds": "history_funds.csv", "holdings": "history_holdings.csv", "prices": "nifty50_prices.csv"}
COLUMNS = {"funds": ["month", "scheme_code", "fund", "category", "aum_cr"],
           "holdings": ["month", "scheme_code", "symbol", "weight"],
           "prices": ["month", "symbol", "close", "factor"]}
KEEP_MONTHS = 13
BHAVCOPY_URL = "https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_{:%Y%m%d}_F_0000.csv.zip"
SPLIT_RATIOS = (1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0, 10.0)  # shares for one in usual splits and bonus issues
SPLIT_TOLERANCE = 0.07  # how far a real price move that day can shift the ratio
WEIGHT_STEP = 0.01  # weights are published to two decimals (% of the fund)
MIN_CHANGE = 0.01  # share changes under 1% count as "held"
BUYING = ("New", "Added")
SELLING = ("Trimmed", "Sold out")


# ---------------------------------------------------------------------------
# History of monthly portfolios (pure functions)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class History:
    """Monthly portfolios and month-end prices (see the module docstring for the columns)."""

    funds: pd.DataFrame
    holdings: pd.DataFrame
    prices: pd.DataFrame


def _empty(kind: str) -> pd.DataFrame:
    frame = pd.DataFrame({c: pd.Series(dtype=object) for c in COLUMNS[kind]})
    frame["month"] = pd.Series(dtype="datetime64[ns]")
    return frame


def _stack(frames: list[pd.DataFrame], kind: str) -> pd.DataFrame:
    """Concatenate the non-empty frames (an empty result keeps the columns)."""
    frames = [f for f in frames if not f.empty]
    return pd.concat(frames, ignore_index=True)[COLUMNS[kind]] if frames else _empty(kind)


def month_end(dates: pd.Series) -> pd.Series:
    """Any date -> the last day of its month, which names a portfolio's month."""
    return (pd.to_datetime(dates) + pd.offsets.MonthEnd(0)).dt.normalize()


def add_portfolios(hist_funds: pd.DataFrame, hist_holdings: pd.DataFrame, funds: pd.DataFrame,
                   holdings: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Add one snapshot (the equity_funds and nifty50_holdings tables) to the history.

    Each portfolio is filed under its month. A fund's portfolio for a month that is already in
    the history replaces the old one (a newer scan of the same month). Only the last KEEP_MONTHS
    months are kept.
    """
    new_f = funds.dropna(subset=["portfolio_date"]).assign(
        month=lambda d: month_end(d["portfolio_date"]), scheme_code=lambda d: d["scheme_code"].astype(int))
    new_f = new_f[COLUMNS["funds"]]
    new_h = (holdings.assign(scheme_code=holdings["scheme_code"].astype(int))
             .merge(new_f[["scheme_code", "month"]], on="scheme_code")[COLUMNS["holdings"]])
    replaced = pd.MultiIndex.from_frame(new_f[["month", "scheme_code"]])

    def kept(old: pd.DataFrame) -> pd.DataFrame:
        if old.empty:
            return old
        return old[~pd.MultiIndex.from_frame(old[["month", "scheme_code"]]).isin(replaced)]

    out_f = _stack([kept(hist_funds), new_f], "funds")
    out_h = _stack([kept(hist_holdings), new_h], "holdings")
    months = sorted(out_f["month"].unique())[-KEEP_MONTHS:]
    out_f = out_f[out_f["month"].isin(months)].sort_values(["month", "scheme_code"]).reset_index(drop=True)
    out_h = out_h[out_h["month"].isin(months)].sort_values(["month", "scheme_code", "symbol"]).reset_index(drop=True)
    return out_f, out_h


# ---------------------------------------------------------------------------
# NSE prices, adjusted for splits and bonus issues (pure functions)
# ---------------------------------------------------------------------------

def parse_bhavcopy(raw: bytes) -> pd.DataFrame:
    """NSE's zipped daily price file -> symbol, isin, close, prev_close for ordinary shares (EQ series)."""
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            table = pd.read_csv(z.open(z.namelist()[0]))
    except (zipfile.BadZipFile, IndexError, ValueError, pd.errors.ParserError) as err:
        raise DataError("NSE's price file could not be read.") from err
    need = ["TckrSymb", "SctySrs", "ISIN", "ClsPric", "PrvsClsgPric"]
    if not set(need) <= set(table.columns):
        raise DataError("NSE's price file is not in the expected format.")
    eq = table[table["SctySrs"].astype(str).str.strip() == "EQ"]
    out = pd.DataFrame({"symbol": eq["TckrSymb"].astype(str).str.strip(),
                        "isin": eq["ISIN"].astype(str).str.strip(),
                        "close": pd.to_numeric(eq["ClsPric"], errors="coerce"),
                        "prev_close": pd.to_numeric(eq["PrvsClsgPric"], errors="coerce")})
    return out.dropna().reset_index(drop=True)


def split_ratio(close: float, prev_close: float) -> Optional[float]:
    """Shares for one in a split or bonus issue that took effect this day, read from the price; None if none.

    The day a 1:1 bonus takes effect, the price halves: twice the shares, the same money. So a
    close of about 1/k of the previous close, for a usual k (1.5 to 10), is read as k shares for
    one. A real price move that day can shift the ratio by up to SPLIT_TOLERANCE. For a Nifty 50
    stock, a one-day fall of 30% or more for any other reason is almost unheard of.
    """
    if not prev_close or not close or close <= 0:
        return None
    k = prev_close / close
    best = min(SPLIT_RATIOS, key=lambda r: abs(k / r - 1))
    return best if abs(k / best - 1) <= SPLIT_TOLERANCE else None


def day_prices(day: pd.DataFrame, nifty: pd.DataFrame) -> pd.DataFrame:
    """Each Nifty 50 stock's close and previous close in one day's price file: symbol, close, prev_close.

    `symbol` is the stock's NSE symbol today. A stock is found by its symbol, else by its ISIN: a
    renamed company keeps its ISIN, and a company that splits its shares keeps its symbol.
    """
    by_symbol = day.drop_duplicates("symbol").set_index("symbol")
    by_isin = day.drop_duplicates("isin").set_index("isin")
    rows = []
    for symbol, isin in zip(nifty["Symbol"], nifty["ISIN"]):
        if symbol in by_symbol.index:
            found = by_symbol.loc[symbol]
        elif isin in by_isin.index:
            found = by_isin.loc[isin]
        else:
            continue
        rows.append({"symbol": symbol, "close": float(found["close"]), "prev_close": float(found["prev_close"])})
    return pd.DataFrame(rows, columns=["symbol", "close", "prev_close"])


def month_prices(days: dict[pd.Timestamp, pd.DataFrame], month: pd.Timestamp,
                 previous: Optional[pd.DataFrame]) -> tuple[pd.DataFrame, list[str]]:
    """Closing prices at one month-end, with each stock's split-and-bonus factor.

    `days` maps each trading date after the previous stored month-end (up to `month`) to its
    day_prices table; the last close seen is the month-end close. `previous` holds the stored
    rows of the previous month-end, or None for the first month (then every factor starts at 1).
    Returns (rows with month, symbol, close, factor; one note per split or bonus found).
    """
    factor = {} if previous is None else dict(zip(previous["symbol"], previous["factor"]))
    close: dict[str, float] = {}
    notes = []
    for date in sorted(days):
        for r in days[date].itertuples(index=False):
            k = split_ratio(r.close, r.prev_close) if previous is not None else None
            if k:
                factor[r.symbol] = factor.get(r.symbol, 1.0) * k
                notes.append(f"{r.symbol}: split or bonus on {date:%d %b %Y}, {k:g} shares for 1")
            close[r.symbol] = r.close
    rows = pd.DataFrame({"month": pd.Series([month] * len(close), dtype="datetime64[ns]"),
                         "symbol": list(close), "close": list(close.values()),
                         "factor": [float(factor.get(s, 1.0)) for s in close]})
    return rows, notes


def price_changes(prices: pd.DataFrame, before: pd.Timestamp, after: pd.Timestamp) -> tuple[pd.Series, pd.Series]:
    """Per stock (index: symbol): price at `after` / price at `before`, adjusted for splits and bonuses,
    and the shares for one from splits and bonuses in between (1 when there were none)."""
    a = prices[prices["month"] == before].set_index("symbol")
    b = prices[prices["month"] == after].set_index("symbol")
    both = a.index.intersection(b.index)
    split = b.loc[both, "factor"] / a.loc[both, "factor"]
    return b.loc[both, "close"] / a.loc[both, "close"] * split, split


# ---------------------------------------------------------------------------
# Who bought and sold (pure functions)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Moves:
    """What funds did in Nifty 50 stocks between two month-end portfolios."""

    before: pd.Timestamp  # the earlier month-end
    after: pd.Timestamp  # the later month-end
    n_funds: int  # funds with a portfolio for both months
    trades: pd.DataFrame  # one row per fund and stock held in either month (see classify)
    stocks: pd.DataFrame  # Symbol, Stock, Sector
    price_change: pd.Series  # symbol -> price now / price then, adjusted
    splits: pd.Series  # symbol -> shares for one, where a split or bonus happened in between


def pick_months(funds: pd.DataFrame) -> Optional[tuple[pd.Timestamp, pd.Timestamp]]:
    """The two months to compare.

    A new month fills in over about two weeks as fund houses publish, so this is the latest pair
    of months in which at least half the earlier month's funds have both portfolios; failing that,
    the latest pair with any fund in both. None if no fund has two months.
    """
    months = sorted(funds["month"].unique())
    codes = {m: set(funds.loc[funds["month"] == m, "scheme_code"]) for m in months}
    pairs = [(a, b) for a, b in zip(months, months[1:]) if codes[a] & codes[b]]
    full = [(a, b) for a, b in pairs if len(codes[a] & codes[b]) >= len(codes[a]) / 2]
    chosen = (full or pairs or [None])[-1]
    return None if chosen is None else (pd.Timestamp(chosen[0]), pd.Timestamp(chosen[1]))


def classify(t: pd.DataFrame) -> pd.DataFrame:
    """Add Shares change, Bought (cr) and Action to holdings in two months.

    Needs columns weight before, weight after (% of the fund), Before (cr), After (cr) and
    Price change (price now / price then). Actions: New (not held before), Sold out (not held
    now), Added / Trimmed (shares up / down by more than the weights' rounding and at least
    MIN_CHANGE), Held (a smaller change), No price (the stock's price is missing).
    Bought (cr) = value now - value before x price change, so negative means sold; 0 for Held.
    """
    t = t.copy()
    w0, w1 = t["weight before"], t["weight after"]
    v0, v1, ratio = t["Before (cr)"], t["After (cr)"], t["Price change"]
    expected = v0 * ratio  # what last month's holding would be worth now, had the fund done nothing
    with np.errstate(divide="ignore", invalid="ignore"):
        change = (v1 / expected - 1).where((v0 > 0) & (v1 > 0))
        rounding = WEIGHT_STEP / 2 * (1 / w0 + 1 / w1)
    action = np.select(
        [v0 <= 0, v1 <= 0, ratio.isna(), change.abs() <= np.maximum(rounding, MIN_CHANGE), change > 0],
        ["New", "Sold out", "No price", "Held", "Added"], default="Trimmed")
    t["Action"] = action
    t["Shares change"] = change.where(t["Action"].isin(["Added", "Trimmed", "Held"]))
    t.loc[t["Action"] == "Sold out", "Shares change"] = -1.0
    t["Bought (cr)"] = (v1 - expected).where(t["Action"].isin(["Added", "Trimmed", "Sold out"]))
    t.loc[t["Action"] == "New", "Bought (cr)"] = v1
    t.loc[t["Action"] == "Held", "Bought (cr)"] = 0.0
    return t


def month_moves(history: History, stocks: pd.DataFrame) -> Optional[Moves]:
    """Every fund's trades in each stock of `stocks` (Symbol, Stock, Sector) between the two months
    pick_months chooses. Funds without a fund size in either month can't be valued and are left out."""
    picked = pick_months(history.funds)
    if picked is None:
        return None
    before, after = picked
    f = history.funds.dropna(subset=["aum_cr"])
    fb = f[f["month"] == before].drop_duplicates("scheme_code").set_index("scheme_code")
    fa = f[f["month"] == after].drop_duplicates("scheme_code").set_index("scheme_code")
    common = fb.index.intersection(fa.index)
    h = history.holdings[history.holdings["scheme_code"].isin(common)
                         & history.holdings["symbol"].isin(stocks["Symbol"])]
    cols = ["scheme_code", "symbol", "weight"]
    t = (h.loc[h["month"] == before, cols]
         .merge(h.loc[h["month"] == after, cols], on=["scheme_code", "symbol"], how="outer",
                suffixes=(" before", " after"))
         .fillna({"weight before": 0.0, "weight after": 0.0}))
    t["Before (cr)"] = t["weight before"] * t["scheme_code"].map(fb["aum_cr"]) / 100
    t["After (cr)"] = t["weight after"] * t["scheme_code"].map(fa["aum_cr"]) / 100
    ratio, split = price_changes(history.prices, before, after)
    t["Price change"] = t["symbol"].map(ratio)
    t = classify(t)
    t["Fund"] = t["scheme_code"].map(fa["fund"])
    t["Category"] = t["scheme_code"].map(fa["category"])
    return Moves(before=before, after=after, n_funds=len(common), trades=t.reset_index(drop=True),
                 stocks=stocks[["Symbol", "Stock", "Sector"]].reset_index(drop=True),
                 price_change=ratio, splits=split[split != 1])


def stock_moves(moves: Moves) -> pd.DataFrame:
    """One row per stock, most net buying first.

    Columns: Symbol, Stock, Sector, Net (cr) (bought minus sold, Rs crore), Buying, Selling (funds),
    New, Sold out, Held (funds), Holders before, Holders after, Price change and Shares change
    (decimals; Shares change is all these funds' holding together). Net is empty when the
    stock's price is missing.
    """
    t = moves.trades
    out = moves.stocks.copy()

    def count(mask: pd.Series) -> pd.Series:
        return out["Symbol"].map(t[mask].groupby("symbol").size()).fillna(0).astype(int)

    traded = t[t["Action"].isin(BUYING + SELLING)].groupby("symbol")["Bought (cr)"].sum()
    out["Net (cr)"] = out["Symbol"].map(traded).fillna(0.0).where(out["Symbol"].isin(moves.price_change.index))
    out["Buying"], out["Selling"] = count(t["Action"].isin(BUYING)), count(t["Action"].isin(SELLING))
    for action in ("New", "Sold out", "Held"):
        out[action] = count(t["Action"] == action)
    out["Holders before"], out["Holders after"] = count(t["Before (cr)"] > 0), count(t["After (cr)"] > 0)
    out["Price change"] = out["Symbol"].map(moves.price_change) - 1
    sums = t.groupby("symbol")[["Before (cr)", "After (cr)"]].sum()
    with np.errstate(divide="ignore", invalid="ignore"):
        shares = sums["After (cr)"] / (sums["Before (cr)"] * moves.price_change.reindex(sums.index)) - 1
    out["Shares change"] = out["Symbol"].map(shares.replace([np.inf, -np.inf], np.nan))
    return out.sort_values(["Net (cr)", "Stock"], ascending=[False, True], kind="stable",
                           na_position="last").reset_index(drop=True)


def stock_trades(moves: Moves, symbol: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(funds that bought, funds that sold) one stock, biggest amount first.

    Each has scheme_code, Fund, Category, Action, Shares change, Bought (cr).
    """
    t = moves.trades[moves.trades["symbol"] == symbol]
    cols = ["scheme_code", "Fund", "Category", "Action", "Shares change", "Bought (cr)"]

    def side(actions: tuple[str, ...], biggest_first: bool) -> pd.DataFrame:
        part = t.loc[t["Action"].isin(actions), cols]
        return part.sort_values(["Bought (cr)", "Fund"], ascending=[not biggest_first, True],
                                kind="stable").reset_index(drop=True)

    return side(BUYING, True), side(SELLING, False)


def sector_moves(table: pd.DataFrame) -> pd.DataFrame:
    """Net buying per sector, from stock_moves: Sector, Net (cr), Stocks; most bought first."""
    out = (table.dropna(subset=["Net (cr)"]).groupby("Sector")
           .agg(**{"Net (cr)": ("Net (cr)", "sum"), "Stocks": ("Symbol", "size")}).reset_index())
    return out.sort_values("Net (cr)", ascending=False, kind="stable").reset_index(drop=True)


# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------

def read_history(folder: Path = DATA_DIR) -> History:
    """The history files; a missing file reads as an empty table."""
    def read(kind: str) -> pd.DataFrame:
        path = folder / HISTORY_FILES[kind]
        if not path.exists():
            return _empty(kind)
        try:
            return pd.read_csv(path, parse_dates=["month"], dtype={"symbol": str})[COLUMNS[kind]]
        except (OSError, ValueError, KeyError, pd.errors.ParserError) as err:
            raise DataError(f"{HISTORY_FILES[kind]} could not be read. Rebuild it with: python -m src.stocks") from err
    return History(funds=read("funds"), holdings=read("holdings"), prices=read("prices"))


def write_history(folder: Path, history: History) -> None:
    """Write the three history files."""
    folder.mkdir(parents=True, exist_ok=True)
    for kind, table in (("funds", history.funds), ("holdings", history.holdings), ("prices", history.prices)):
        table.to_csv(folder / HISTORY_FILES[kind], index=False, date_format="%Y-%m-%d")


@st.cache_data(show_spinner=False)
def _cached_moves(folder: str, stamp: float, _stocks: pd.DataFrame) -> tuple[Optional[Moves], str]:
    try:
        history = read_history(Path(folder))
    except DataError as err:
        return None, str(err)
    if history.funds.empty:
        return None, "There is no portfolio history yet. It builds up month by month with: python -m src.stocks"
    moves = month_moves(history, _stocks)
    if moves is None:
        counts = [f"{m:%B %Y} portfolios for {n} fund{'s' if n != 1 else ''}"
                  for m, n in history.funds.groupby("month").size().items()]
        have = " and ".join([", ".join(counts[:-1]), counts[-1]]) if len(counts) > 1 else counts[0]
        return None, (f"Buying and selling compares each fund's portfolios from two months. So far there are {have}, "
                      "but no fund has both yet. Fund houses publish each month's portfolio within 10 days of the "
                      "month-end; this view fills in at the next refresh after that.")
    return moves, ""


def load_moves(stocks: pd.DataFrame, folder: Path = DATA_DIR) -> tuple[Optional[Moves], str]:
    """The latest month's trades, cached until the history files change. Returns (moves, "") or
    (None, a message saying why there are none). `stocks` has Symbol, Stock, Sector."""
    try:
        stamp = max((folder / f).stat().st_mtime for f in HISTORY_FILES.values())
    except OSError:
        stamp = 0.0
    return _cached_moves(str(folder), stamp, stocks)


# ---------------------------------------------------------------------------
# Updating the history (network; run monthly as part of: python -m src.stocks)
# ---------------------------------------------------------------------------

def download_day(day: pd.Timestamp) -> Optional[pd.DataFrame]:
    """NSE's price file for one date (parse_bhavcopy), or None when there was no trading that day."""
    problem = ""
    for _ in range(3):
        try:
            response = requests.get(BHAVCOPY_URL.format(day), headers={"User-Agent": HEADERS["User-Agent"]},
                                    timeout=(5, 30))
            if response.status_code == 404:  # weekend or market holiday
                return None
            response.raise_for_status()
            return parse_bhavcopy(response.content)
        except requests.RequestException as err:
            problem = str(err)
    raise DataError(f"Could not download NSE's price file for {day:%d %b %Y}: {problem}")


def _last_trading_day(month: pd.Timestamp) -> tuple[pd.Timestamp, pd.DataFrame]:
    """The price file of the last trading day on or before a month-end."""
    for back in range(8):
        day = month - pd.Timedelta(days=back)
        table = download_day(day)
        if table is not None:
            return day, table
    raise DataError(f"NSE has no price file for the week before {month:%d %b %Y}.")


def update_prices(history: History, nifty: pd.DataFrame, workers: int = 4,
                  log: Callable[[str], None] = print) -> pd.DataFrame:
    """Month-end prices for every portfolio month that has none yet, oldest first.

    The first month uses its last trading day. Every later month reads each trading day since the
    previous month-end, to catch splits and bonuses. A failed download stops the update (later
    months build on earlier ones); the next run fills in what is missing.
    """
    prices = history.prices
    for month in sorted(set(history.funds["month"]) - set(prices["month"])):
        month = pd.Timestamp(month)
        earlier = prices[prices["month"] < month]
        try:
            if earlier.empty:
                day, table = _last_trading_day(month)
                rows, notes = month_prices({day: day_prices(table, nifty)}, month, None)
            else:
                previous = earlier["month"].max()
                dates = list(pd.date_range(previous + pd.Timedelta(days=1), month))
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    tables = list(pool.map(download_day, dates))
                days = {d: day_prices(t, nifty) for d, t in zip(dates, tables) if t is not None}
                if not days:
                    raise DataError(f"NSE has no price files between {previous:%d %b} and {month:%d %b %Y}.")
                rows, notes = month_prices(days, month, earlier[earlier["month"] == previous])
        except DataError as err:
            log(f"Prices for {month:%b %Y} not added: {err} Run the build again later to fill them in.")
            break
        for note in notes:
            log(note)
        prices = _stack([prices, rows], "prices")
    months = set(history.funds["month"])
    return prices[prices["month"].isin(months)].sort_values(["month", "symbol"]).reset_index(drop=True)


def record_history(folder: Path, snapshots: list[tuple[pd.DataFrame, pd.DataFrame]], nifty: pd.DataFrame,
                   log: Callable[[str], None] = print) -> History:
    """Add snapshots ((equity_funds, nifty50_holdings) tables, oldest first) to the history files,
    then add NSE prices for any month that has none."""
    history = read_history(folder)
    funds, holdings = history.funds, history.holdings
    for snap_funds, snap_holdings in snapshots:
        funds, holdings = add_portfolios(funds, holdings, snap_funds, snap_holdings)
    history = History(funds, holdings, history.prices)
    history = History(funds, holdings, update_prices(history, nifty, log=log))
    write_history(folder, history)
    counts = funds.groupby("month").size()
    log("Portfolio history: " + ", ".join(f"{m:%b %Y} {n} funds" for m, n in counts.items()))
    return history
