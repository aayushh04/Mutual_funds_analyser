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


def test_fund_check_says_whether_a_fund_holds_the_stock():
    from src.ui import fund_check_html
    h = _holders()
    first = h.iloc[0]
    held = fund_check_html(first["Fund"], int(first["scheme_code"]), h, "HDFC Bank", 200)
    assert "HOLDS IT" in held and f"{first['Weight (%)']:.2f}%" in held and f"number 1 of {len(h)}" in held
    assert "DOESN'T HOLD IT" in fund_check_html("Some Fund", 999999, h, "HDFC Bank", 200)
    missing = fund_check_html("Nifty <Index> Fund", None, h, "HDFC Bank", 200)
    assert "NOT IN THE SCAN" in missing and "200 funds" in missing and "&lt;Index&gt;" in missing


def test_nifty_sentence_and_category_split():
    from src.ui import category_split_html, nifty_sentence
    summary = pd.DataFrame({"Stock": ["ICICI Bank Ltd", "Jio Financial Services Ltd"], "Funds": [145, 7]})
    assert "ICICI Bank Ltd is in 145 of 225 equity funds" in nifty_sentence(summary, 225)
    assert "Jio Financial Services Ltd is in the fewest (7)" in nifty_sentence(summary, 225)
    split = pd.DataFrame({"Category": ["Large cap"], "Hold it": [33], "Funds": [35], "Share (%)": [94.2857]})
    assert "94%" in category_split_html(split) and "Large cap" in category_split_html(split)



def test_money_and_month_formats():
    from src.ui import day_text, duration, month_pair, signed_cr
    assert signed_cr(1240.4) == "+Rs 1,240 cr" and signed_cr(-3.46) == "-Rs 3.5 cr" and signed_cr(None) == "—"
    assert signed_cr(12_345.0) == "+Rs 12,345 cr" and signed_cr(0.0) == "Rs 0.0 cr"
    assert month_pair(pd.Timestamp("2026-10-31"), pd.Timestamp("2026-11-30")) == "October and November 2026"
    assert month_pair(pd.Timestamp("2026-12-31"), pd.Timestamp("2027-01-31")) == "December 2026 and January 2027"
    assert duration(3) == "3 days" and duration(1) == "1 day" and duration(300) == "10 months"
    assert duration(1000) == "2.7 years" and duration(None) == "Not yet" and duration(float("nan")) == "Not yet"
    assert day_text(pd.Timestamp("2020-03-23")) == "23 Mar 2020" and day_text(None) == "—"
    assert day_text(pd.NaT, missing="Not yet") == "Not yet"


def _moved():
    return pd.DataFrame({"Symbol": ["HDFCBANK", "TCS", "INFY"], "Stock": ["HDFC Bank", "TCS", "Infosys"],
                         "Sector": ["Financial Services", "IT", "IT"], "Net (cr)": [1240.0, 10.0, -860.0],
                         "Buying": [38, 5, 4], "Selling": [12, 5, 41], "New": [5, 0, 0], "Sold out": [0, 0, 2],
                         "Held": [80, 90, 60], "Holders before": [140, 95, 105], "Holders after": [145, 95, 103],
                         "Price change": [0.032, 0.0, -0.05], "Shares change": [0.021, 0.0, -0.03]})


def test_moves_sentence_and_boxes():
    from src.ui import moves_box_html, moves_price_html, moves_sentence
    oct_, nov = pd.Timestamp("2026-10-31"), pd.Timestamp("2026-11-30")
    text = moves_sentence(_moved(), 150, oct_, nov)
    assert "Between their October and November 2026 portfolios, 150 equity funds put a net Rs 390 cr into" in text
    assert "bought HDFC Bank the most (+Rs 1,240 cr, 38 funds buying)" in text
    assert "sold Infosys the most (-Rs 860 cr, 41 funds selling)" in text
    selling = _moved().assign(**{"Net (cr)": [-1.0, -2.0, -3.0]})
    assert "took a net Rs 6.0 cr out of" in moves_sentence(selling, 150, oct_, nov)
    row = _moved().iloc[2]
    box = moves_box_html(row, nov)
    assert "<caption>November moves</caption>" in box and "-Rs 860 cr" in box and "41 (2 sold out)" in box
    price = moves_price_html(row, 2.0)
    assert "-5.0%" in price and "2 shares for 1, price adjusted" in price and "105 to 103" in price
    assert "Split or bonus" not in moves_price_html(row, None)


def test_trades_list():
    from src.ui import trades_html
    rows = pd.DataFrame({"scheme_code": [11, 22], "Fund": ["Fund A - Direct Plan - Growth", "Fund B - Direct Growth"],
                         "Category": ["Large cap", "Mid cap"], "Action": ["New", "Added"],
                         "Shares change": [None, 0.124], "Bought (cr)": [210.0, 45.5]})
    out = trades_html(rows, "Bought", "HDFC Bank", {22})
    assert "2 funds, biggest amount first" in out and out.count("IN COMPARISON") == 1
    assert ">New<" in out and "+12%" in out and "+Rs 210 cr" in out and "Mid cap" in out
    assert "No fund." in trades_html(rows.iloc[0:0], "Sold", "HDFC Bank", set())


def _crash():
    return pd.DataFrame({
        "From": [pd.Timestamp("2020-01-14")] * 3,
        "Fall": [-0.301, -0.35, -0.384],
        "Lowest on": [pd.Timestamp("2020-03-23")] * 3,
        "Of benchmark's fall": [0.78, 0.91, None],
        "Back on": [pd.Timestamp("2020-08-03"), pd.Timestamp("2020-07-20"), pd.Timestamp("2020-11-09")],
        "Days to recover": [202, 188, 300],
    }, index=["Fund A", "Fund B", "Bench"])


def test_crash_sentence_and_box():
    from src.ui import crash_box_html, crash_sentence
    shorts = {"Fund A": "Parag Parikh", "Fund B": "HDFC"}
    text = crash_sentence("In the COVID crash of 2020", _crash(), "Bench", shorts)
    assert "the benchmark fell 38.4% between 14 Jan and 23 Mar 2020 and was back at its starting level on 09 Nov 2020" in text
    assert "Parag Parikh fell the least, 30.1%; HDFC was back first, on 20 Jul 2020." in text
    same = _crash().assign(**{"Days to recover": [150, 188, 300]})
    assert "and was also back first, on 03 Aug 2020" in crash_sentence("In X", same, "Bench", shorts)
    stuck = _crash().assign(**{"Back on": [None, None, None], "Days to recover": [None, None, None]})
    assert "none is back at its starting level yet" in crash_sentence("In X", stuck, "Bench", shorts)
    assert "is not back at its starting level yet" in crash_sentence("In X", stuck, "Bench", shorts)
    one = crash_sentence("In X", _crash().drop(index="Fund B"), "Bench", shorts)
    assert "Parag Parikh fell 30.1% and was back on 03 Aug 2020." in one
    assert "the benchmark has no NAV from then" in crash_sentence("In X", _crash().drop(index="Bench"), "Bench", shorts)
    box = crash_box_html(_crash(), "Bench")
    assert "<caption>The fall</caption>" in box and "38.4%" in box and "10 months" in box and "14 Jan 2020" in box
    assert "No NAV from then" in crash_box_html(_crash().drop(index="Bench"), "Bench")


def test_crash_record_and_sip_box():
    from types import SimpleNamespace
    from src.ui import crash_record_html, research_heading_html, sip_box_html
    rec = pd.DataFrame({"Fall": [-0.3], "Benchmark fall": [-0.4], "Of benchmark's fall": [0.75],
                        "Back on": [None], "Days to recover": [None]}, index=["COVID crash 2020"])
    out = crash_record_html(rec)
    assert "COVID crash 2020" in out and "-30.0%" in out and "75%" in out and "Not yet" in out
    assert "started after every listed" in crash_record_html(rec.iloc[0:0])
    sip = SimpleNamespace(transactions=pd.DataFrame({"NAV date": pd.to_datetime(["2021-01-05", "2021-02-05"])}),
                          total_invested=10_000, current_value=12_000, profit=2_000, xirr=0.15)
    box = sip_box_html(sip, 5_000)
    assert "Rs 12,000" in box and "15.00%" in box and "05 Jan 2021" in box
    head = research_heading_html("Axis Small Cap Fund - Direct Plan - Growth", "Axis Mutual Fund", "Unknown",
                                 pd.Timestamp("2013-01-01"), 123.456, pd.Timestamp("2026-12-08"))
    assert "Axis Small Cap Fund" in head and "Unknown" not in head and "Rs 123.46" in head
