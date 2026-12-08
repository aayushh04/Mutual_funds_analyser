"""Tests for src/ui.py: formatting and the research-note blocks."""

import pandas as pd
import pytest

from src.ui import (
    brief_names,
    category_label,
    display_case,
    leaders_sentence,
    fund_ratings,
    headline_html,
    inr,
    leader,
    metrics_table_html,
    pct,
    rating_summary_html,
    short_name,
    thesis_html,
)


@pytest.mark.parametrize("value, expected", [
    (999, "Rs 999"),
    (1000, "Rs 1,000"),
    (300000, "Rs 3,00,000"),
    (452508.4, "Rs 4,52,508"),
    (12345678, "Rs 1,23,45,678"),
    (-71441, "-Rs 71,441"),
    (None, "—"),
])
def test_inr_uses_indian_grouping(value, expected):
    assert inr(value) == expected


def test_pct_and_missing():
    assert pct(0.12345) == "12.35%"
    assert pct(float("nan")) == "—"


def test_short_name_drops_plan_suffix():
    assert short_name("HDFC Flexi Cap Fund - Direct Plan - Growth Option") == "HDFC Flexi Cap Fund"


def _table():
    return pd.DataFrame({
        "A": {"Absolute return (%)": 127.3, "CAGR (%)": 17.8, "Volatility (%)": 12.8, "Sharpe ratio": 0.88,
              "Sortino ratio": 1.26, "Max drawdown (%)": -13.3, "Drawdown peak": "06 Jan 2026",
              "Drawdown trough": "31 Mar 2026", "Recovered on": "03 Aug 2026", "Beta": 0.87, "Alpha (%)": 9.41},
        "B": {"Absolute return (%)": 75.1, "CAGR (%)": 11.8, "Volatility (%)": 11.4, "Sharpe ratio": 0.47,
              "Sortino ratio": 0.67, "Max drawdown (%)": -17.6, "Drawdown peak": "13 Dec 2021",
              "Drawdown trough": "17 Jun 2022", "Recovered on": "27 Apr 2023", "Beta": 0.69, "Alpha (%)": 3.83},
        "N": {"Absolute return (%)": 51.8, "CAGR (%)": 8.7, "Volatility (%)": 13.9, "Sharpe ratio": 0.16,
              "Sortino ratio": 0.22, "Max drawdown (%)": -15.9, "Drawdown peak": "17 Jan 2022",
              "Drawdown trough": "17 Jun 2022", "Recovered on": "01 Nov 2022", "Beta": 1.0, "Alpha (%)": 0.0},
    })


SHORTS = {"A": "Fund A", "B": "Fund B", "N": "Nifty"}


def test_leader_and_ratings():
    t = _table()
    assert leader(t, ["A", "B"]) == "A"
    assert fund_ratings(t, ["A", "B"], "N") == {"A": "OUTPERFORM", "B": "OUTPERFORM"}


def test_headline_names_leader_and_sharpe():
    text = headline_html(_table(), ["A", "B"], SHORTS, "Flexi cap", "5 years")
    assert "Flexi cap comparison: Fund A leads on return and risk-adjusted return" in text


def test_thesis_is_written_from_the_numbers():
    text = thesis_html(_table(), "A", "N", SHORTS, 22726)
    assert "compounded 17.80% a year against 8.70% for Nifty, turning Rs 10,000 into Rs 22,726" in text
    assert "less bumpy than the index" in text and "shallower, -13.30% vs -15.90%" in text
    assert "beta of 0.87" in text and "9.41% a year above" in text


def test_thesis_handles_missing_history():
    empty = _table().copy()
    empty["A"] = None
    assert "Not enough history" in thesis_html(empty, "A", "N", SHORTS, None)


def test_rating_summary_lists_benchmark_last():
    html = rating_summary_html(_table(), ["A", "B"], "N", {"A": "#000", "B": "#111"}, SHORTS)
    assert html.index("Fund B") < html.index("BENCHMARK")
    assert html.count('class="mfa-rin"') == 3 and html.count(">OUTPERFORM<") == 2
    assert "Sharpe" in html and "0.88" in html


def test_rating_summary_puts_leader_first():
    # B is listed first by the user, but A has the higher CAGR with the same rating.
    html = rating_summary_html(_table(), ["B", "A"], "N", {"A": "#000", "B": "#111"}, SHORTS)
    assert html.index("Fund A") < html.index("Fund B")


@pytest.mark.parametrize("raw, expected", [
    ("BANK OF INDIA FLEXI CAP FUND", "Bank of India Flexi Cap Fund"),
    ("ICICI Prudential Flexi Cap fund", "ICICI Prudential Flexi Cap Fund"),
    ("SBI SMALL CAP FUND", "SBI Small Cap Fund"),
    ("360 ONE Flexicap Fund", "360 ONE Flexicap Fund"),
])
def test_display_case(raw, expected):
    assert display_case(raw) == expected


def test_brief_names_drop_shared_words():
    assert brief_names(["Parag Parikh Flexi Cap Fund - Direct Plan - Growth", "HDFC Flexi Cap Fund - Direct Plan - Growth"]) \
        == {"Parag Parikh Flexi Cap Fund - Direct Plan - Growth": "Parag Parikh",
            "HDFC Flexi Cap Fund - Direct Plan - Growth": "HDFC"}
    assert brief_names(["HDFC Flexi Cap Fund"]) == {"HDFC Flexi Cap Fund": "HDFC Flexi Cap"}


def test_plan_sentence_reads_naturally():
    from src.advisor import build_plan
    from src.ui import plan_sentence
    plan = build_plan("Conservative", "Tax saving (80C)", 5)
    text = plan_sentence(plan, [("ELSS (tax saver)", "HDFC ELSS Tax Saver - Direct Plan - Growth"),
                                ("Corporate bond", "DSP Corporate Bond Fund - Direct Plan - Growth")])
    assert ("For a conservative investor saving tax under section 80C over 5 years: 25% in growth funds, "
            "75% in stability (debt) funds.") in text
    assert "HDFC ELSS Tax Saver (ELSS) and DSP Corporate Bond Fund (corporate bond)." in text
    assert "For an emergency fund kept for 1 year: 100% in stability" in plan_sentence(
        build_plan("Moderate", "Emergency fund", 1), [])


def test_leaders_sentence():
    text = leaders_sentence("Flexi cap", {3: "ITI Flexi Cap Fund", 5: "HDFC Flexi Cap Fund", 10: "Quant Flexi Cap Fund"})
    assert ("Quant Flexi Cap Fund leads flexi cap over 10 years, HDFC Flexi Cap Fund over 5 "
            "and ITI Flexi Cap Fund over 3.") in text


@pytest.mark.parametrize("cats, expected", [
    (["Equity Scheme - Flexi Cap Fund", "Equity Scheme - Flexi Cap Fund"], "Flexi cap"),
    (["Equity Scheme - Flexi Cap Fund", "Equity Scheme - Small Cap Fund"], "Fund"),
])
def test_category_label(cats, expected):
    assert category_label(cats) == expected


def test_metrics_table_marks_best_with_hidden_text():
    html = metrics_table_html(_table(), {"CAGR (%)": ["A"]}, {"A": "#000", "B": "#111"}, "N", {})
    assert 'class="mfa-best"' in html and "Best: " in html
    assert 'title="Compound Annual Growth Rate' in html
    assert "Versus benchmark" in html


@pytest.mark.parametrize("raw, expected", [
    ("360 ONE Flexicap Fund - Direct Plan - GROWTH", "360 ONE Flexicap Fund"),
    ("Sundaram Mid Cap Fund Direct Plan - GROWTH", "Sundaram Mid Cap Fund Direct Plan"),
    ("Canara Robeco Large Cap Fund - Direct Plan - Growth Option", "Canara Robeco Large Cap Fund"),
    ("UTI Nifty 50 Index Fund - Direct Plan - Growth", "UTI Nifty 50 Index Fund"),
    ("Some Fund (Direct) Growth", "Some Fund"),
])
def test_short_name_handles_inconsistent_suffixes(raw, expected):
    assert short_name(raw, 80) == expected


# ---------- Fund deep-dive ----------

def test_deep_dive_sentence_one_and_many_years():
    from src.ui import deep_dive_sentence
    one = deep_dive_sentence("HDFC Flexi Cap Fund", 1, 0.12, 0.08, 11_200)
    assert "Over the last year, HDFC Flexi Cap Fund returned 12.00% against 8.00%" in one
    assert "Rs 11,200" in one
    five = deep_dive_sentence("X", 5, 0.15, None, None)
    assert "grew at 15.00% a year." in five and "benchmark" not in five


def test_trailing_table_rows_and_gap():
    from src.ui import trailing_table_html
    rows = pd.DataFrame({"From": [pd.Timestamp("2025-12-01"), pd.Timestamp("2024-12-01")],
                         "To": [pd.Timestamp("2026-12-01"), pd.Timestamp("2025-12-01")],
                         "Return": [0.10, -0.05], "CAGR": [0.10, 0.02]}, index=[1, 2])
    bench = rows.iloc[:1].assign(Return=[0.08], CAGR=[0.08])
    out = trailing_table_html(rows, bench, "#3987e5")
    assert out.count("<tr><th scope=\"row\">") == 2
    assert "+2.00 pts" in out and "Year 2" in out
    assert out.count("—") == 3  # benchmark has no year 2: return, gap and CAGR are blank


def test_small_pct_for_holdings():
    from src.ui import _small_pct
    assert _small_pct(7.4912, 2) == "7.49%"
    assert _small_pct(0.003, 2) == "<0.01%"
    assert _small_pct(-0.00005, 2) == "-<0.01%"
    assert _small_pct(0.04, 1) == "<0.1%"
    assert _small_pct(0.0, 2) == "0.00%"


# ---------- Fund facts and overlap ----------

def test_facts_tables():
    from src.groww import parse_facts
    from src.ui import facts_html
    from tests.test_groww import PAGE
    about, managers, costs = facts_html(parse_facts(PAGE))
    assert "NIFTY 500 Total Return Index" in about and "Direct plan since" in about and "29% a year" in about
    assert "<caption>Fund managers</caption>" in managers
    assert managers.index("Dhruv Muchhal") < managers.index("Amit Ganatra") and "since Jun 2023" in managers
    assert "Expense ratio (Direct)" in costs and "0.74% a year" in costs
    assert 'class="mfa-long"' in costs and "Exit load of 1%" in costs
    assert "Regular" not in costs


def test_overlap_sentence_reads_the_level():
    from src.ui import overlap_sentence
    assert "overlap 62.0% (31 stocks in common): holding both is close to" in overlap_sentence("A", "B", 62, 31, "HIGH")
    assert "1 stock in common" in overlap_sentence("A", "B", 3, 1, "LOW")


def test_only_stocks_table():
    from src.ui import only_stocks_html
    rows = pd.DataFrame({"Holding": ["Big A", "Small A"], "Weight (%)": [30.0, 2.004]})
    out = only_stocks_html(rows, "PPFAS", "#123456")
    assert "Only in PPFAS" in out and "2 stocks, 32.0% of the fund" in out and "mfa-scroll" in out
    assert out.index("Big A") < out.index("Small A") and "2.00%" in out
    assert "also in the other fund" in only_stocks_html(rows.iloc[0:0], "PPFAS", "#123456")


# ---------- Nifty 50 stocks ----------

def _holders():
    return pd.DataFrame({"scheme_code": [11, 22, 33], "Fund": ["Fund A - Direct Plan - Growth", "Fund B - Direct Growth",
                                                               "Fund C - Direct Growth"],
                         "Category": ["Large cap", "Flexi cap", "Large cap"], "Weight (%)": [9.5, 4.0, 1.5]})


def test_stock_box_and_holders_list():
    from src.ui import stock_box_html, stock_heading_html, stock_holders_html
    stock = pd.Series({"Symbol": "HDFCBANK", "Stock": "HDFC Bank", "Sector": "Financial Services"})
    heading = stock_heading_html(stock)
    assert ">HDFC Bank</h2>" in heading and "NSE: HDFCBANK · Financial Services" in heading
    box = stock_box_html(stock, _holders(), 10, (1, 2))
    assert "<caption>Who holds it</caption>" in box and "3 of 10" in box and "30%" in box
    assert "<td>5.00%</td>" in box and "Fund A, 9.50% of the fund" in box  # average and biggest holder
    assert "Your funds holding it" in box and "1 of 2" in box
    assert "Your funds" not in stock_box_html(stock, _holders(), 10, (0, 0))
    listing = stock_holders_html(_holders(), "HDFC Bank Ltd", {22})
    assert listing.count("IN COMPARISON") == 1 and listing.index("Fund A") < listing.index("Fund B")
    assert "None of the scanned funds" in stock_holders_html(_holders().iloc[0:0], "X", set())


def test_nifty_sentence_and_category_split():
    from src.ui import category_split_html, nifty_sentence
    summary = pd.DataFrame({"Stock": ["ICICI Bank Ltd", "Jio Financial Services Ltd"], "Funds": [145, 7]})
    assert "ICICI Bank Ltd is in 145 of 225 equity funds" in nifty_sentence(summary, 225)
    assert "Jio Financial Services Ltd is in the fewest (7)" in nifty_sentence(summary, 225)
    split = pd.DataFrame({"Category": ["Large cap"], "Hold it": [33], "Funds": [35], "Share (%)": [94.2857]})
    assert "94%" in category_split_html(split) and "Large cap" in category_split_html(split)

