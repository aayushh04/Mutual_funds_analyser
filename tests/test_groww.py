"""Tests for src/groww.py: reading fund facts from a scheme page. No network."""

import pandas as pd
import pytest

from src.data import DataError
from src.groww import parse_facts, to_date

PAGE = {
    "fund_name": "HDFC Flexi Cap Fund", "scheme_name": "HDFC Flexi Cap Direct Plan Growth", "plan_type": "Direct",
    "scheme_code": "118955", "fund_house": "HDFC Mutual Fund", "category": "Equity", "sub_category": "Flexi Cap",
    "benchmark": "NIFTY 500 TRI", "benchmark_name": "NIFTY 500 Total Return Index", "expense_ratio": "0.74",
    "exit_load": "Exit load of 1% if redeemed\r\n within 1 year\r\n", "lock_in": {"years": None, "months": None},
    "min_sip_investment": 100.0, "min_investment_amount": 100.0, "portfolio_turnover": 29.0, "aum": 110441.27,
    "launch_date": "01-Jan-2013",
    "search_id": "hdfc-equity-fund-direct-growth", "fund_manager": "Someone Who Left Years Ago",
    "fund_manager_details": [
        {"person_name": "Amit Ganatra", "date_from": "2026-01-31T18:30:00.000Z"},
        {"person_name": "Dhruv Muchhal", "date_from": "2023-06-21T18:30:00.000Z"},
        {"person_name": "Dhruv Muchhal", "date_from": "2023-06-21T18:30:00.000Z"},
    ],
}


def test_parse_facts_reads_the_page():
    f = parse_facts(PAGE)
    assert (f.name, f.plan, f.scheme_code) == ("HDFC Flexi Cap Fund", "Direct", 118955)
    assert f.category == "Equity · Flexi Cap"
    assert f.benchmark == "NIFTY 500 Total Return Index"
    assert f.expense_ratio == pytest.approx(0.74)
    assert f.exit_load == "Exit load of 1% if redeemed within 1 year"  # line breaks tidied
    assert f.lock_in == ""
    assert (f.min_sip, f.min_lumpsum, f.turnover) == (100.0, 100.0, 29.0)
    assert f.plan_since == pd.Timestamp("2013-01-01")
    assert f.source_url.endswith("/hdfc-equity-fund-direct-growth")


def test_managers_come_from_details_not_the_stale_field():
    f = parse_facts(PAGE)
    assert [name for name, _ in f.managers] == ["Dhruv Muchhal", "Amit Ganatra"]  # earliest first, no repeats
    assert f.managers[0][1] == pd.Timestamp("2023-06-22")  # UTC 18:30 = midnight the next day in India


def test_lock_in_and_missing_values():
    f = parse_facts({**PAGE, "lock_in": {"years": 3, "months": None, "days": None}, "expense_ratio": None,
                     "exit_load": "", "fund_manager_details": None})
    assert f.lock_in == "3 years"
    assert f.expense_ratio is None
    assert f.exit_load == "Nil"
    assert f.managers == []


def test_empty_page_is_a_friendly_error():
    with pytest.raises(DataError):
        parse_facts({"scheme_code": None})


def test_to_date_formats():
    assert to_date("2026-10-30T18:30:00.000Z") == pd.Timestamp("2026-10-31")
    assert to_date("01-Jan-2013") == pd.Timestamp("2013-01-01")
    assert to_date(None) is None and to_date("not a date") is None
