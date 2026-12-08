"""Nifty 50 holders: parsing NSE's list, matching stocks to fund holdings, the snapshot maths and the build."""

import pandas as pd
import pytest

import src.moves as moves
import src.stocks as stocks
from src.data import DataError
from src.stocks import (
    Snapshot,
    category_breakdown,
    equity_universe,
    holders_of,
    match_constituents,
    parse_nifty50,
    pick_stock,
    read_snapshot,
    slug,
    stock_summary,
)

NSE_CSV = """Company Name,Industry,Symbol,Series,ISIN Code
HDFC Bank Ltd.,Financial Services,HDFCBANK,EQ,INE040A01034
Eternal Ltd.,Consumer Services,ETERNAL,EQ,INE758T01015
Mahindra & Mahindra Ltd.,Automobile and Auto Components,M&M,EQ,INE101A01026
"""


def test_parse_nifty50():
    df = parse_nifty50(NSE_CSV)
    assert list(df.columns) == ["Symbol", "Company", "Industry", "ISIN"]
    assert df.loc[0, "Company"] == "HDFC Bank Ltd"  # trailing full stop dropped
    assert list(df["Symbol"]) == ["HDFCBANK", "ETERNAL", "M&M"]
    with pytest.raises(DataError):
        parse_nifty50("<!DOCTYPE html><html></html>")


@pytest.mark.parametrize("name, expected", [
    ("Mahindra & Mahindra Ltd.", "mahindra-mahindra-ltd"),
    ("Dr. Reddy's Laboratories Ltd.", "dr-reddys-laboratories-ltd"),
    ("Adani Ports and Special Economic Zone Ltd", "adani-ports-and-special-economic-zone-ltd"),
])
def test_slug(name, expected):
    assert slug(name) == expected


def test_pick_stock_prefers_isin_then_symbol():
    results = [{"search_id": "tata-motors-ltd-22", "isin": "INE1TAE01010", "nse_scrip_code": "TMCV"},
               {"search_id": "tata-motors-ltd", "isin": "INE155A01022", "nse_scrip_code": "TMPV"}]
    assert pick_stock(results, "INE155A01022", "XXX") == "tata-motors-ltd"
    assert pick_stock(results, "", "tmcv") == "tata-motors-ltd-22"
    assert pick_stock(results, "INE000000000", "NONE") is None


def test_match_constituents_order():
    nifty = parse_nifty50(NSE_CSV)
    names = {"hdfc-bank-ltd": "HDFC Bank Ltd", "zomato-ltd": "Zomato Ltd",
             "mahindra-and-mahindra-limited": "Mahindra and Mahindra Limited"}
    keys = match_constituents(nifty, names, {"ETERNAL": "zomato-ltd"})
    assert list(keys) == ["hdfc-bank-ltd",                  # slug of the NSE name
                          "zomato-ltd",                     # renamed: only the search knows
                          "mahindra-and-mahindra-limited"]  # close name match
    assert match_constituents(nifty.iloc[[1]], {"hdfc-bank-ltd": "HDFC Bank Ltd"}).isna().all()


def test_equity_universe_lists_each_fund_once():
    schemes = pd.DataFrame({"scheme_code": [1, 2, 3, 4], "scheme_name": [
        "Alpha Flexi Cap Fund - Direct Plan - Growth",
        "Beta ELSS Tax Saver Flexi Cap Fund - Direct Growth",  # matches two categories: kept once
        "Gamma Nifty 50 Index Fund - Direct Growth",            # passive: left out
        "Delta Small Cap Fund - Regular Growth",                # Regular plan: left out
    ]})
    out = equity_universe(schemes)
    assert sorted(out["scheme_code"]) == [1, 2]
    assert out.set_index("scheme_code").loc[2, "category"] == "Flexi cap"


def _snap():
    nifty = pd.DataFrame({"Symbol": ["AAA", "BBB", "CCC"], "Company": ["Aaa Ltd", "Bbb Ltd", "Ccc Ltd"],
                          "Industry": ["Banks", "IT", "Oil"], "ISIN": ["1", "2", "3"], "Key": ["a", "b", "c"]})
    funds = pd.DataFrame({"scheme_code": [1, 2, 3, 4], "fund": ["F1", "F2", "F3", "F4"],
                          "category": ["Large cap", "Large cap", "Mid cap", "Flexi cap"],
                          "portfolio_date": pd.to_datetime(["2026-10-31"] * 3 + ["2026-11-30"]),
                          "aum_cr": [1.0] * 4, "stocks": [50] * 4, "scanned_on": pd.to_datetime(["2026-12-08"] * 4)})
    holdings = pd.DataFrame({"symbol": ["AAA", "AAA", "AAA", "BBB"], "scheme_code": [1, 2, 4, 3],
                             "weight": [8.0, 2.0, 5.0, 1.0]})
    return Snapshot(nifty=nifty, funds=funds, holdings=holdings)


def test_stock_summary_counts_and_order():
    s = stock_summary(_snap())
    assert list(s["Symbol"]) == ["AAA", "BBB", "CCC"]
    assert list(s["Funds"]) == [3, 1, 0]
    assert list(s["Stock"]) == ["Aaa", "Bbb", "Ccc"]  # shown without "Ltd"
    assert s.loc[0, "Share (%)"] == pytest.approx(75)
    assert s.loc[0, "Avg weight (%)"] == pytest.approx(5)  # among the funds that hold it
    assert pd.isna(s.loc[2, "Avg weight (%)"])
    assert _snap().portfolio_date == pd.Timestamp("2026-10-31")  # the date most portfolios share


def test_holders_and_category_breakdown():
    h = holders_of(_snap(), "AAA")
    assert list(h["Fund"]) == ["F1", "F4", "F2"] and list(h["Weight (%)"]) == [8.0, 5.0, 2.0]
    split = category_breakdown(_snap(), "AAA").set_index("Category")
    assert list(split.index) == ["Flexi cap", "Large cap", "Mid cap"]  # app order, scanned categories only
    assert split.loc["Large cap", "Hold it"] == 2 and split.loc["Large cap", "Funds"] == 2
    assert split.loc["Mid cap", "Share (%)"] == 0
    assert holders_of(_snap(), "CCC").empty


def test_read_snapshot_missing_files(tmp_path):
    with pytest.raises(DataError, match="python -m src.stocks"):
        read_snapshot(tmp_path)


def _holdings(rows):
    return pd.DataFrame(rows, columns=["Key", "Holding", "Weight (%)"])


def test_build_snapshot_end_to_end(tmp_path, monkeypatch):
    schemes = pd.DataFrame({"scheme_code": [1, 2, 3], "scheme_name": [
        "Alpha Large Cap Fund - Direct Growth", "Beta Mid Cap Fund - Direct Growth", "Old Small Cap Fund - Direct Growth"]})
    portfolios = {
        1: (pd.Timestamp("2026-10-31"), [("hdfc-bank-ltd", "HDFC Bank Ltd", 9.0), ("zomato-ltd", "Zomato Ltd", 3.0),
                                         ("tiny-co", "Tiny Co", 1.0)]),
        2: (pd.Timestamp("2026-10-31"), [("zomato-ltd", "Zomato Ltd", 2.5)]),
        3: (pd.Timestamp("2022-10-31"), [("hdfc-bank-ltd", "HDFC Bank Ltd", 7.0)]),  # closed fund: dropped
    }

    def fake_scan(code, name, category):
        date, rows = portfolios[code]
        return ({"scheme_code": code, "fund": name, "category": category, "portfolio_date": date,
                 "aum_cr": 100.0, "stocks": len(rows)}, _holdings(rows))

    monkeypatch.setattr(stocks, "download_nifty50", lambda: parse_nifty50(NSE_CSV))
    monkeypatch.setattr(stocks, "fetch_scheme_list", lambda: schemes)
    monkeypatch.setattr(stocks, "scan_fund", fake_scan)
    monkeypatch.setattr(stocks, "find_stock_id", lambda symbol, isin: "zomato-ltd" if symbol == "ETERNAL" else None)
    monkeypatch.setattr(moves, "download_day", lambda day: None)  # no NSE prices offline; the build still finishes
    stocks.build_snapshot(tmp_path, workers=2, log=lambda *_: None)

    snap = read_snapshot(tmp_path)
    history = moves.read_history(tmp_path)
    assert sorted(history.funds["scheme_code"]) == [1, 2]  # filed into the month-by-month history too
    assert len(history.holdings) == len(snap.holdings)
    assert sorted(snap.funds["scheme_code"]) == [1, 2]
    assert set(snap.holdings["symbol"]) == {"HDFCBANK", "ETERNAL"}  # Tiny Co is not in the Nifty 50
    summary = stock_summary(snap).set_index("Symbol")
    assert summary.loc["ETERNAL", "Funds"] == 2 and summary.loc["HDFCBANK", "Funds"] == 1
    assert summary.loc["M&M", "Funds"] == 0
