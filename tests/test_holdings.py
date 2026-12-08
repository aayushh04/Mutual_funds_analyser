"""Tests for src/holdings.py: matching a fund to the holdings source, parsing and grouping. No network."""

import pandas as pd
import pytest

from src.data import DataError
from src.groww import normalise, pick_match, search_query
from src.holdings import (
    asset_mix,
    group_weights,
    holdings_in_group,
    only_in,
    overlap,
    overlap_level,
    overlap_matrix,
    parse_scheme,
    stock_weights,
    top_holdings,
    with_groups,
)


def _row(name, sector, nature, weight, instrument="Equity"):
    return {"company_name": name, "sector_name": sector, "nature_name": nature, "instrument_name": instrument,
            "corpus_per": weight, "portfolio_date": "2026-10-30T18:30:00.000Z"}


EQUITY_FUND = {
    "scheme_name": "Sample Flexi Cap Direct Growth", "aum": 1234.5,
    "holdings": [
        _row("Bank A", "Financial", "EQUITY", 30.0),
        _row("Bank B", "Financial", "EQUITY", 10.0),
        _row("Soft Co", "Technology", "EQUITY", 25.0),
        _row("Pharma Co", "Healthcare", "EQUITY", 20.0),
        _row("Bank A CD", "Financial", "DEBT", 8.0, "Certificate of Deposit"),
        _row("A REIT", "Real Estate", "REALEST", 4.0, "REITs & InvITs"),
        _row("TREPS", "Unspecified", "CASH", 3.5, "TREPS"),
        _row("Net Payables", "Unspecified", "CASH", -0.5, "Net Payables"),
    ],
}
DEBT_FUND = {
    "scheme_name": "Sample Liquid Fund", "aum": 500,
    "holdings": [
        _row("91 DTB", "Unspecified", "DEBT", 40.0, "Treasury Bills"),
        _row("Co CP", "Financial", "DEBT", 35.0, "Commercial Paper"),
        _row("Bank CD", "Financial", "DEBT", 20.0, "Certificate of Deposit"),
        _row("TREPS", "Unspecified", "CASH", 5.0, "TREPS"),
    ],
}


# ---------- Matching ----------

def test_search_query_drops_plan_and_option():
    assert search_query("HDFC Flexi Cap Fund - Growth Option - Direct Plan") == "HDFC Flexi Cap Fund"
    assert search_query("Parag Parikh Flexi Cap Fund - Direct Plan - Growth") == "Parag Parikh Flexi Cap Fund"
    assert search_query("Axis Small Cap Fund Direct Growth") == "Axis Small Cap Fund"
    assert search_query("Quant Small Cap Fund (Direct) Growth") == "Quant Small Cap Fund"
    assert search_query("UTI - Flexi Cap Fund. - Direct Plan - Growth") == "UTI Flexi Cap Fund"
    # A plan word inside the fund's own name stays.
    assert search_query("Nippon India Growth Fund - Direct Plan Growth Plan - Growth Option") == "Nippon India Growth Fund"
    assert search_query("Edelweiss Liquid Fund-Direct Plan-Growth Option") == "Edelweiss Liquid Fund"


def test_normalise_makes_names_comparable():
    assert normalise("Large & Mid Cap Fund Direct-Growth") == normalise("Large and Mid Cap")


def test_pick_match_prefers_same_amfi_code():
    results = [{"scheme_code": "1", "search_id": "other", "title": "HDFC Flexi Cap Fund"},
               {"scheme_code": "118955", "search_id": "hdfc-equity", "title": "HDFC Flexi Cap"}]
    assert pick_match(results, 118955, "HDFC Flexi Cap Fund")["search_id"] == "hdfc-equity"


def test_pick_match_falls_back_to_close_name_and_rejects_others():
    results = [{"scheme_code": "999", "search_id": "hdfc-mid", "title": "HDFC Mid Cap Fund"},
               {"scheme_code": "118955", "search_id": "hdfc-flexi", "title": "HDFC Flexi Cap Fund"}]
    # A Regular-plan code is not in Groww's search (Direct plans only), so the name decides.
    assert pick_match(results, 101762, "HDFC Flexi Cap Fund - Growth Plan")["search_id"] == "hdfc-flexi"
    assert pick_match(results[:1], 101762, "HDFC Flexi Cap Fund - Growth Plan") is None


# ---------- Parsing ----------

def test_parse_scheme_reads_holdings_date_and_size():
    h = parse_scheme(EQUITY_FUND, "sample-flexi")
    assert h.portfolio_date == pd.Timestamp("2026-10-31")  # UTC 18:30 = midnight in India
    assert h.aum_cr == 1234.5
    assert h.source_url.endswith("/sample-flexi")
    assert list(h.table["Holding"][:2]) == ["Bank A", "Soft Co"]  # biggest first
    assert h.equity_share == pytest.approx(85.0)
    assert h.by_sector


def test_parse_scheme_without_holdings_is_a_friendly_error():
    with pytest.raises(DataError):
        parse_scheme({"holdings": []}, "x")


# ---------- Grouping ----------

def test_equity_fund_groups_stocks_by_sector_and_the_rest_by_asset():
    h = parse_scheme(EQUITY_FUND, "x")
    groups = group_weights(with_groups(h)).set_index("Group")
    assert groups.loc["Financial", "Weight (%)"] == pytest.approx(40.0)  # the bank CD is not a stock
    assert groups.loc["Financial", "Holdings"] == 2
    assert groups.loc["Debt & money market", "Weight (%)"] == pytest.approx(8.0)
    assert groups.loc["Cash & receivables", "Weight (%)"] == pytest.approx(3.0)
    assert groups["Weight (%)"].sum() == pytest.approx(100.0)
    assert groups.index[0] == "Financial"


def test_holdings_in_group_share_of_sector():
    grouped = with_groups(parse_scheme(EQUITY_FUND, "x"))
    fin = holdings_in_group(grouped, "Financial")
    assert list(fin["Holding"]) == ["Bank A", "Bank B"]
    assert list(fin["Share of group (%)"]) == pytest.approx([75.0, 25.0])


def test_debt_fund_groups_by_instrument():
    h = parse_scheme(DEBT_FUND, "x")
    assert not h.by_sector
    groups = group_weights(with_groups(h)).set_index("Group")
    assert list(groups.index) == ["Treasury Bills", "Commercial Paper", "Certificate of Deposit",
                                  "Cash & receivables"]


def test_asset_mix_and_top_holdings():
    h = parse_scheme(EQUITY_FUND, "x")
    assert asset_mix(h) == pytest.approx({"Stocks": 85.0, "Debt": 8.0, "Cash": 3.0, "Other": 4.0})
    top = top_holdings(h, 3)
    assert list(top["Holding"]) == ["Bank A", "Soft Co", "Pharma Co"]
    assert "TREPS" not in set(top_holdings(h, 10)["Holding"])


def test_futures_are_grouped_apart_and_left_out_of_sectors():
    from src.holdings import DERIVATIVES, has_derivatives, securities_count
    payload = {"scheme_name": "Hedged Fund", "holdings": [
        _row("Bank A", "Financial", "EQUITY", 60.0),
        _row("Bank A Nov Future", "Financial", "EQUITY", -20.0, "Futures"),
        _row("Soft Co", "Technology", "EQUITY", 30.0),
        _row("TREPS", "Unspecified", "CASH", 30.0, "TREPS"),
    ]}
    h = parse_scheme(payload, "x")
    assert h.equity_share == pytest.approx(90.0)  # stocks held, before the hedge
    groups = group_weights(with_groups(h)).set_index("Group")
    assert groups.loc["Financial", "Weight (%)"] == pytest.approx(60.0)
    assert groups.loc[DERIVATIVES, "Weight (%)"] == pytest.approx(-20.0)
    assert groups.index[-1] == DERIVATIVES
    assert asset_mix(h)["Derivatives"] == pytest.approx(-20.0)
    assert securities_count(h) == 2 and has_derivatives(h)
    assert "Bank A Nov Future" not in set(top_holdings(h)["Holding"])


# ---------- Overlap ----------

def _fund(rows):
    return parse_scheme({"scheme_name": "F", "holdings": rows}, "x")


def _stock(name, weight, key=None):
    row = _row(name, "Financial", "EQUITY", weight)
    if key:
        row["stock_search_id"] = key
    return row


def test_overlap_known_answer():
    a = _fund([_stock("HDFC Bank Ltd", 10, "hdfc-bank"), _stock("ICICI Bank Ltd", 8, "icici-bank"),
               _stock("Only In A", 30), _row("TREPS", "Unspecified", "CASH", 52, "TREPS")])
    b = _fund([_stock("HDFC Bank Limited", 6, "hdfc-bank"), _stock("ICICI Bank Ltd", 9, "icici-bank"),
               _stock("Only In B", 85)])
    pct, common = overlap(a, b)
    assert pct == pytest.approx(6 + 8)  # min(10, 6) + min(8, 9); cash is not a stock
    assert list(common["Holding"]) == ["ICICI Bank Ltd", "HDFC Bank Ltd"]  # biggest common part first
    assert list(common["Common (%)"]) == pytest.approx([8, 6])
    assert overlap(b, a)[0] == pytest.approx(pct)  # symmetric


def test_only_in_lists_each_funds_own_stocks():
    a = _fund([_stock("HDFC Bank Ltd", 10, "hdfc-bank"), _stock("Small A", 2, "sa"), _stock("Big A", 30, "ba"),
               _row("TREPS", "Unspecified", "CASH", 58, "TREPS")])
    b = _fund([_stock("HDFC Bank Limited", 6, "hdfc-bank"), _stock("Only In B", 94, "ob")])
    only_a, only_b = only_in(a, b)
    assert list(only_a["Holding"]) == ["Big A", "Small A"]  # biggest first; cash is not a stock
    assert list(only_a["Weight (%)"]) == pytest.approx([30, 2])
    assert list(only_b["Holding"]) == ["Only In B"]
    same = only_in(a, a)
    assert same[0].empty and same[1].empty


def test_overlap_matches_by_name_without_a_stock_id_and_ignores_futures():
    a = _fund([_stock("Infosys Ltd", 5), _row("Infosys Ltd Nov Future", "Technology", "EQUITY", -2, "Futures")])
    b = _fund([_stock("INFOSYS LTD.", 4)])
    assert overlap(a, b)[0] == pytest.approx(4)
    assert len(stock_weights(a)) == 1


def test_identical_and_disjoint_portfolios():
    rows = [_stock("A", 60, "a"), _stock("B", 40, "b")]
    assert overlap(_fund(rows), _fund(rows))[0] == pytest.approx(100)
    assert overlap(_fund(rows), _fund([_stock("C", 100, "c")]))[0] == 0


def test_overlap_matrix_and_levels():
    f1, f2, f3 = (_fund([_stock("A", 50, "a"), _stock("B", 50, "b")]), _fund([_stock("A", 40, "a"), _stock("C", 60, "c")]),
                  _fund([_stock("D", 100, "d")]))
    mx = overlap_matrix({"one": f1, "two": f2, "three": f3})
    assert mx.loc["one", "two"] == mx.loc["two", "one"] == pytest.approx(40)
    assert mx.loc["one", "three"] == 0
    assert pd.isna(mx.loc["one", "one"])
    assert [overlap_level(v) for v in (10, 30, 50, 50.1)] == ["LOW", "MODERATE", "MODERATE", "HIGH"]
