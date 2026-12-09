"""Mutual Fund Analyser: Streamlit layout only. All calculations live in src/.

Design: "Research Desk". The app reads like a broker's research note: controls in a header bar,
tabs as report sections, and a Summary that leads with a computed rating and three reasons.
"""

from __future__ import annotations

from itertools import combinations

import pandas as pd
import streamlit as st

from src import charts
from src import metrics as m
from src.advisor import (
    FIT_WEIGHTS,
    GOALS,
    RISK_LEVELS,
    build_plan,
    investment_notes,
    lookback_years,
    score_funds,
    split_amount,
)
from src.content import FOOTER, GLOSSARY, METRIC_GROUPS, METRIC_TIPS
from src.crashes import DEFAULT_EVENT, EVENTS, crash_record, event_by_key, replay_paths, replay_table
from src.data import (
    CATEGORIES,
    DataError,
    FundHistory,
    filter_schemes,
    find_codes_by_name,
    find_default_benchmark,
    get_category_funds,
    get_nav_history,
    get_scheme_list,
    live_navs,
)
from src.groww import get_facts
from src.holdings import (
    DERIVATIVES,
    asset_mix,
    get_holdings,
    group_weights,
    has_derivatives,
    holdings_in_group,
    only_in,
    overlap,
    overlap_level,
    overlap_matrix,
    securities_count,
    stock_weights,
    top_holdings,
    with_groups,
)
from src.moves import load_moves, sector_moves, stock_moves, stock_trades
from src.sip import run_sip
from src.stocks import category_breakdown, holders_of, load_snapshot, stock_summary
from src.ui import (
    PAGE_CSS,
    brief_names,
    category_label,
    category_split_html,
    common_stocks_html,
    crash_box_html,
    crash_record_html,
    crash_sentence,
    day_text,
    deep_dive_sentence,
    duration,
    facts_html,
    holdings_table_html,
    nifty_sentence,
    only_stocks_html,
    overlap_box_html,
    overlap_matrix_html,
    overlap_sentence,
    portfolio_box_html,
    trailing_table_html,
    entity_table_html,
    fund_list_html,
    fund_ratings,
    headline_html,
    inr,
    key_data_html,
    leader,
    leaderboard_html,
    leaders_sentence,
    metrics_table_html,
    money_plan_html,
    month_pair,
    moves_box_html,
    moves_price_html,
    moves_sentence,
    num,
    pct,
    plan_notes_html,
    plan_sentence,
    profile_box_html,
    rating_box_html,
    rating_summary_html,
    research_heading_html,
    short_name,
    sip_box_html,
    sleeve_html,
    stock_box_html,
    stock_heading_html,
    fund_check_html,
    stock_holders_html,
    thesis_html,
    trades_html,
    volatility_peak_note,
    year_table_html,
)

DEFAULT_FUNDS = [
    "Parag Parikh Flexi Cap Fund - Direct Plan - Growth",
    "HDFC Flexi Cap Fund - Direct Plan - Growth Option",
]
MAX_FUNDS = 4
SEARCH_SHOWN = 8
PERIODS = {**{f"{n}Y": "1 year" if n == 1 else f"{n} years" for n in range(1, 11)},
           "Since inception": "Since inception", "Custom": "Custom dates"}
DEFAULT_PERIOD = "5Y"
CHART = dict(config={"displayModeBar": False}, theme=None)  # our own chart styling, not Streamlit's

st.set_page_config(page_title="MF Analyser Research", page_icon=":material/query_stats:", layout="wide",
                   initial_sidebar_state="collapsed")
st.html(PAGE_CSS)


def footer() -> None:
    """Disclaimer shown at the bottom of every page."""
    st.divider()
    st.caption(FOOTER)


def add_fund(code: int) -> None:
    """Button callback: add a fund to the comparison and clear the search box."""
    if code not in st.session_state.funds and len(st.session_state.funds) < MAX_FUNDS:
        st.session_state.funds = st.session_state.funds + [code]
    st.session_state.fund_query = ""


# ---------------------------------------------------------------------------
# Scheme list (needed for search and defaults)
# ---------------------------------------------------------------------------
try:
    schemes = get_scheme_list()
except DataError as err:
    st.html('<div class="mfa-brand">MF Analyser <span>Research</span></div>')
    st.error(f"{err}")
    footer()
    st.stop()

names = dict(zip(schemes["scheme_code"], schemes["scheme_name"]))
default_bench_code, _ = find_default_benchmark(schemes)
if "funds" not in st.session_state:
    st.session_state.funds = find_codes_by_name(schemes, DEFAULT_FUNDS)

# ---------------------------------------------------------------------------
# Header bar: brand, funds, add fund, period, benchmark settings
# ---------------------------------------------------------------------------
header = st.container(key="mfa-header")
brand, funds_col, add_col, period_col, settings_col = header.columns([2.1, 3.9, 1.2, 1.3, 1.4],
                                                                     vertical_alignment="bottom")
brand.html('<div class="mfa-brand">MF Analyser <span>Research</span></div>')
funds_col.multiselect("Funds", st.session_state.funds, key="funds", label_visibility="collapsed",
                      format_func=lambda c: short_name(names.get(c, str(c)), 44),
                      placeholder="No funds yet. Use Add fund.")
with add_col.popover("Add fund", icon=":material/add:", width="stretch"):
    st.text_input("Search all 38,000+ schemes", key="fund_query", placeholder="e.g. axis small cap")
    direct_only = st.toggle("Direct plan, Growth option only", value=True, key="direct_only",
                            help="Direct plans have no distributor commission; Growth reinvests gains.")
    query = st.session_state.fund_query.strip()
    if query:
        matches = filter_schemes(schemes, query, direct_only, limit=500)
        full = len(st.session_state.funds) >= MAX_FUNDS
        if matches.empty:
            st.caption("No matching schemes. Try fewer words, or turn off the Direct + Growth filter.")
        else:
            count = len(matches)
            more = f" Showing the first {SEARCH_SHOWN}." if count > SEARCH_SHOWN else ""
            st.caption(f"{count} match{'es' if count != 1 else ''}.{more}")
            for code, name in matches.head(SEARCH_SHOWN).itertuples(index=False):
                label = short_name(name, 80) if direct_only else name
                if code in st.session_state.funds:
                    st.button(label, key=f"add_{code}", icon=":material/check:", disabled=True, width="stretch")
                else:
                    st.button(label, key=f"add_{code}", icon=":material/add:", on_click=add_fund, args=(int(code),),
                              disabled=full, width="stretch")
            if full:
                st.caption(f"You're comparing {MAX_FUNDS} funds, the maximum. Remove one to add another.")
period = period_col.selectbox("Period", list(PERIODS), index=list(PERIODS).index(DEFAULT_PERIOD),
                              format_func=PERIODS.get,
                              label_visibility="collapsed")
with settings_col.popover("Benchmark", icon=":material/tune:", width="stretch"):
    bench_query = st.text_input("Find another benchmark", placeholder="e.g. nifty 100 index")
    bench_results = (filter_schemes(schemes, bench_query, st.session_state.get("direct_only", True))
                     if bench_query.strip() else schemes.iloc[0:0])
    bench_options = list(dict.fromkeys([default_bench_code] + bench_results["scheme_code"].tolist()))
    bench_code = st.selectbox("Index fund used as the benchmark", bench_options,
                              format_func=lambda c: short_name(names.get(c, str(c)), 60),
                              help="The free data has no index values, so an index fund's NAV stands in for the index.")
    rf_pct = st.number_input("Risk-free rate (%)", min_value=0.0, max_value=20.0, value=6.5, step=0.25,
                             help="An editable assumption, roughly the Indian T-bill yield. Used in Sharpe, Sortino, alpha.")
rf = rf_pct / 100

custom_start = custom_end = None
if period == "Custom":
    c1, c2, _ = st.columns([1, 1, 3])
    today = pd.Timestamp.today().normalize()
    custom_start = c1.date_input("From", value=(today - pd.DateOffset(years=3)).date(), format="DD/MM/YYYY")
    custom_end = c2.date_input("To", value=today.date(), format="DD/MM/YYYY")

# ---------------------------------------------------------------------------
# Load data
# ---------------------------------------------------------------------------
if not st.session_state.funds:
    st.info("Use Add fund in the header to pick up to 4 funds to compare.")
    footer()
    st.stop()

funds: dict[str, FundHistory] = {}
for code in st.session_state.funds:
    try:
        f = get_nav_history(int(code))
        funds[f.scheme_name] = f
    except DataError as err:
        st.warning(f"Skipped {names.get(code, code)}: {err}")
try:
    bench = get_nav_history(int(bench_code))
except DataError as err:
    st.error(f"Could not load the benchmark. {err}")
    footer()
    st.stop()
if not funds:
    st.error("None of the selected funds could be loaded. Please try again or pick other funds.")
    footer()
    st.stop()

bench_name = bench.scheme_name
fund_names = list(funds)
if bench_name in funds:  # same scheme picked as fund and benchmark
    bench_name = bench_name + " "
colors = charts.color_map(fund_names)
shorts = {n: short_name(n) for n in fund_names + [bench_name]}
briefs = {**brief_names(fund_names), bench_name: "Benchmark"}  # for tight spots: spotlight, chart line ends

# Common end date = the latest date every series has a NAV for, so all are compared to the same day.
end = min([f.latest_date for f in funds.values()] + [bench.latest_date])
if period == "Custom":
    start = pd.Timestamp(custom_start)
    end = min(end, pd.Timestamp(custom_end))
    if start >= end:
        st.error("The 'From' date must be before the 'To' date and before the latest NAV date.")
        footer()
        st.stop()
else:
    start = m.period_start(end, period)

sliced = {n: m.slice_nav(f.nav, start, end) for n, f in funds.items()}
bench_sliced = m.slice_nav(bench.nav, start, end)
full_nav = {n: f.nav.loc[:end] for n, f in funds.items()}
full_bench = bench.nav.loc[:end]
too_short = [n for n, s in sliced.items() if s is None]
table = m.metrics_table(sliced, bench_name, bench_sliced, rf)

period_word = PERIODS[period] if period in m.PERIOD_YEARS else "period"
if period == "Since inception":
    meta = f"Since each fund's first NAV, to {end:%d %b %Y} · Rf {rf_pct:.2f}%"
elif period == "Custom":
    meta = f"{start:%d %b %Y} to {end:%d %b %Y} · Rf {rf_pct:.2f}%"
else:
    meta = f"{PERIODS[period]} to {end:%d %b %Y} · Rf {rf_pct:.2f}%"
category = category_label([f.scheme_category for f in funds.values()])
st.html(headline_html(table, fund_names, shorts, category, meta))
if too_short:
    st.info("Not enough history for this period, so these show n/a: "
            + "; ".join(f"{shorts[n]} (NAV since {funds[n].inception_date:%b %Y})" for n in too_short)
            + ". Try a shorter period.")

# Spotlight: pick one fund to highlight in every chart and table; the others fade back.
focus = None
if len(fund_names) > 1:
    spot_options = ["all"] + fund_names
    if st.session_state.get("spotlight") not in spot_options:
        st.session_state.spotlight = "all"
    pick = st.segmented_control("Spotlight", spot_options, key="spotlight", label_visibility="collapsed",
                                format_func=lambda n: "All funds" if n == "all" else briefs[n],
                                help="Highlight one fund across every chart and table.")
    focus = None if pick in (None, "all") else pick

(tab_sum, tab_deep, tab_overlap, tab_stocks, tab_fit, tab_top, tab_risk, tab_crash, tab_roll, tab_cal, tab_sip,
 tab_learn) = st.tabs(
    ["Summary", "Fund research", "Overlap", "Nifty 50 stocks", "Client fit", "Top funds", "Risk", "Crash replay",
     "Consistency", "Calendar years", "SIP backtest", "Glossary"]
)

# ---------------------------------------------------------------------------
# Summary: rating box + key data | why it leads + rating summary | relative performance
# ---------------------------------------------------------------------------
with tab_sum:
    lead_fund = leader(table, fund_names)
    top = focus or lead_fund
    usable = {n: s for n, s in sliced.items() if s is not None}
    if bench_sliced is not None:
        usable[bench_name] = bench_sliced
    rebased = m.growth_of_investment(pd.concat(usable, axis=1), amount=100) if usable else pd.DataFrame()

    left, centre, right = st.columns([3.2, 5, 4.6], gap="large")
    with left:
        if top is not None:
            verdict = fund_ratings(table, fund_names, bench_name)[top]
            st.html(rating_box_html(top, verdict, shorts[bench_name], shorts))
            st.html(key_data_html(table, top, funds[top].inception_date, period_word))
    with centre:
        st.html(f'<h2 class="mfa-h">{"Why it leads" if top == lead_fund else "The case for this fund"}</h2>')
        if top is not None:
            final = rebased[top].iloc[-1] * 100 if not rebased.empty and top in rebased else None
            st.html(thesis_html(table, top, bench_name, shorts, final))
        st.html(rating_summary_html(table, fund_names, bench_name, colors, shorts, focus))
        st.html('<p class="mfa-note">Ratings are computed: OUTPERFORM when CAGR beats the benchmark and alpha is '
                'positive, UNDERPERFORM when both are worse, IN-LINE otherwise.</p>')
    with right:
        with st.container(border=True):
            st.html('<h2 class="mfa-h">Relative performance</h2>')
            if rebased.empty or len(rebased) < 2:
                st.info("Not enough overlapping history to draw this chart.")
            else:
                st.html(f'<p class="mfa-sub">Rebased to 100 on {rebased.index[0]:%d %b %Y}</p>')
                st.plotly_chart(charts.rebased_chart(rebased, colors, bench_name, focus, briefs), **CHART)
                st.caption("Rs 10,000 became " + ", ".join(
                    f"{inr(rebased[c].iloc[-1] * 100)} ({shorts[c]})" for c in rebased.columns) + ".")

    st.header("Full metrics", anchor=False)
    best = m.best_columns(table, fund_names)
    st.html(metrics_table_html(table, best, colors, bench_name, shorts, focus))
    st.caption("Starred figures are the best among your funds; the benchmark is not ranked. "
               "Hover a metric name for its meaning. CAGR, Sharpe, Sortino and alpha need at least a year.")
    c1, c2 = st.columns([3, 1])
    with c1.expander("What do these metrics mean?"):
        for group, rows in METRIC_GROUPS:
            st.markdown(f"**{group}**\n\n" + "\n".join(f"- **{r}**: {METRIC_TIPS[r]}" for r in rows))
    c2.download_button("Download metrics (CSV)", table.to_csv(index_label="Metric").encode("utf-8"),
                       file_name=f"fund_metrics_{period.replace(' ', '_').lower()}_{end:%Y%m%d}.csv",
                       mime="text/csv", icon=":material/download:", width="stretch")
    st.header("Funds covered", anchor=False)
    st.html(fund_list_html(
        [(n, f.fund_house, f.scheme_category, f.inception_date) for n, f in funds.items()]
        + [(bench_name, bench.fund_house, bench.scheme_category, bench.inception_date)],
        colors, bench_name, shorts, focus))

# ---------------------------------------------------------------------------
# Fund research: any fund, everything about it (performance, risk, falls, consistency, SIP, facts, holdings)
# ---------------------------------------------------------------------------
with tab_deep:
    st.caption("Everything about one fund: performance, risk, past market falls, consistency, a SIP, costs, managers "
               "and what it owns. Search any of the 38,000+ schemes, or pick one of the funds you're comparing.")
    search_col, pick_col, years_col = st.columns([2, 2.6, 1.6], gap="medium", vertical_alignment="bottom")
    research_query = search_col.text_input("Search any fund", key="research_query",
                                           placeholder="e.g. axis small cap")
    if research_query.strip():
        found = filter_schemes(schemes, research_query, st.session_state.get("direct_only", True), limit=60)
        research_options = found["scheme_code"].astype(int).tolist()
    else:
        research_options = [int(funds[n].scheme_code) for n in fund_names]
    if not research_options:
        pick_col.caption("No matching schemes. Try fewer words, or turn off Direct + Growth in Add fund.")
        research_options = [int(funds[n].scheme_code) for n in fund_names]
    if st.session_state.get("research_code") not in research_options:
        st.session_state.research_code = (int(funds[focus].scheme_code) if focus and not research_query.strip()
                                          else research_options[0])
    research_code = pick_col.selectbox(
        "Fund", research_options, key="research_code",
        format_func=lambda c: short_name(names.get(c, str(c)), 70) if not research_query.strip()
        or st.session_state.get("direct_only", True) else names.get(c, str(c)),
        help="With a search typed, these are its matches (up to 60); otherwise the funds you're comparing.")
    try:
        researched = get_nav_history(research_code)
    except DataError as err:
        st.warning(f"Could not load {names.get(research_code, research_code)}, so this shows "
                   f"{short_name(fund_names[0])} instead. {err}")
        researched = funds[fund_names[0]]
        research_code = int(researched.scheme_code)
    dd_fund = researched.scheme_name if researched.scheme_name != bench_name else researched.scheme_name + " (fund)"
    dd_colors = {**colors, dd_fund: colors.get(dd_fund, charts.FUND_COLORS[0])}
    dd_shorts = {**shorts, dd_fund: short_name(dd_fund)}
    dd_briefs = {**briefs, dd_fund: briefs.get(dd_fund, short_name(dd_fund, 28))}
    dd_end = min(researched.latest_date, bench.latest_date)
    dd_nav = researched.nav.loc[:dd_end]
    dd_bench = bench.nav.loc[:dd_end]

    st.html(research_heading_html(researched.scheme_name, researched.fund_house, researched.scheme_category,
                                  researched.inception_date, float(researched.nav.iloc[-1]), researched.latest_date))
    if research_code not in st.session_state.funds:
        st.button("Add to comparison", icon=":material/add:", on_click=add_fund, args=(research_code,),
                  key="research_add", disabled=len(st.session_state.funds) >= MAX_FUNDS)
    tolerance = pd.Timedelta(days=m.START_TOLERANCE_DAYS)
    dd_max = max([k for k in range(1, 11) if dd_nav.index[0] <= dd_end - pd.DateOffset(years=k) + tolerance],
                 default=0)

    if dd_max == 0:
        st.info(f"{dd_shorts[dd_fund]} has less than a year of NAV history (since {researched.inception_date:%b %Y}), "
                "so there is no yearly performance to show yet.")
    else:
        if dd_max == 1:
            dd_years = 1
            years_col.caption("Only 1 year of history is available.")
        else:
            dd_years = years_col.slider("Years", 1, dd_max, min(5, dd_max),
                                        help=f"Look back 1 to {dd_max} years from the latest NAV.")
        dd_start = dd_end - pd.DateOffset(years=dd_years)
        f_slice, b_slice = m.slice_nav(dd_nav, dd_start, dd_end), m.slice_nav(dd_bench, dd_start, dd_end)
        dd_table = m.metrics_table({dd_fund: f_slice}, bench_name, b_slice, rf)
        f_years, b_years = m.trailing_years(dd_nav, dd_end, dd_years), m.trailing_years(dd_bench, dd_end, dd_years)
        b_cagr = b_years["CAGR"].iloc[-1] if len(b_years) == dd_years else None
        final = 10_000 * (1 + m.absolute_return(f_slice)) if f_slice is not None else None
        st.html(deep_dive_sentence(dd_shorts[dd_fund], dd_years, f_years["CAGR"].iloc[-1], b_cagr, final))

        word = "1 year" if dd_years == 1 else f"{dd_years} years"
        left, right = st.columns([3.2, 9.6], gap="large")
        with left:
            verdict = fund_ratings(dd_table, [dd_fund], bench_name)[dd_fund]
            st.html(rating_box_html(dd_fund, verdict, dd_shorts[bench_name], dd_shorts))
            st.html(key_data_html(dd_table, dd_fund, researched.inception_date, word))
        with right:
            with st.container(border=True):
                st.html('<h2 class="mfa-h">Growth of Rs 100</h2>')
                pair = {dd_fund: f_slice, **({bench_name: b_slice} if b_slice is not None else {})}
                dd_rebased = m.growth_of_investment(pd.concat(pair, axis=1), amount=100)
                st.html(f'<p class="mfa-sub">Invested on {dd_rebased.index[0]:%d %b %Y}</p>')
                st.plotly_chart(charts.rebased_chart(dd_rebased, dd_colors, bench_name, None, dd_briefs), **CHART)
        st.header("Year by year", anchor=False)
        st.html(trailing_table_html(f_years, b_years, dd_colors[dd_fund]))
        st.caption("Each row is a 12-month period counted back from the latest NAV, so Year 1 is the last 12 months. "
                   "'CAGR from then to today' is the yearly return from the start of that row to now: the Year "
                   f"{dd_years} row matches the {word} CAGR in Key data.")

        st.header("Risk: falls from its peak", anchor=False)
        dd_pair = {dd_fund: f_slice, **({bench_name: b_slice} if b_slice is not None else {})}
        st.plotly_chart(charts.drawdown_chart(pd.concat({n: m.drawdown_series(s) for n, s in dd_pair.items()}, axis=1),
                                              dd_colors, bench_name), **CHART)
        st.caption(f"How far below its last high the fund was on each day of the last {word}. 0% is a new high.")

        sip_col, gap_col = st.columns([3.2, 9.6], gap="large")
        with sip_col:
            dd_sip = run_sip(dd_nav, 5_000, dd_start.date(), 5, 0.0, dd_end)
            if dd_sip is not None:
                st.html(sip_box_html(dd_sip, 5_000))
                st.caption(f"Rs 5,000 on the 5th of every month for the last {word}. Change the amount and dates in "
                           "the SIP backtest tab.")
        with gap_col:
            st.html('<h2 class="mfa-h" style="margin-top:18px">In past market falls</h2>')
            st.html(crash_record_html(crash_record(dd_nav, dd_bench)))
            st.caption("Each listed fall from the Crash replay tab, measured from the market high to the low. Of "
                       "benchmark's fall: 80% means the fund fell 0.8 times as much as the benchmark. Falls before the "
                       "fund's first NAV are left out.")

    roll_years = 3 if len(dd_nav) and dd_nav.index[0] <= dd_end - pd.DateOffset(years=4) else 1
    dd_roll, b_roll = m.rolling_cagr(dd_nav, roll_years), m.rolling_cagr(dd_bench, roll_years)
    if not dd_roll.empty:
        st.header(f"Consistency: every {roll_years}-year holding period", anchor=False)
        roll_summary = m.rolling_summary({dd_fund: dd_roll, bench_name: b_roll}, b_roll)
        roll_summary.loc[bench_name, "Beat benchmark (%)"] = None
        roll_summary = roll_summary[["Median (%)", "Beat benchmark (%)", "Positive (%)", "Minimum (%)",
                                     "Maximum (%)", "Periods"]].rename(
            columns={"Minimum (%)": "Worst (%)", "Maximum (%)": "Best (%)", "Periods": "Windows"})
        st.html(entity_table_html(roll_summary, dd_colors, bench_name, dd_shorts,
                                  formats={"Beat benchmark (%)": lambda v: num(v, 1),
                                           "Positive (%)": lambda v: num(v, 1), "Windows": lambda v: num(v, 0)},
                                  best_rules={}, caption=f"{roll_years}-year rolling returns"))
        st.caption(f"Every start date in the fund's history, held for {roll_years} year"
                   f"{'s' if roll_years > 1 else ''}: the median, worst and best yearly return, the share of those "
                   "periods it beat the benchmark and the share that made money.")

    dd_cal = pd.concat({dd_fund: m.calendar_year_returns(dd_nav), bench_name: m.calendar_year_returns(dd_bench)},
                       axis=1).sort_index().dropna(how="all").dropna(subset=[dd_fund])
    if not dd_cal.empty:
        st.header("Return in each calendar year", anchor=False)
        st.html(year_table_html(dd_cal, dd_colors, bench_name, dd_shorts,
                                dd_end.year if (dd_end.month < 12 or dd_end.day < 24) else None))

    st.header("Fund facts", anchor=False)
    facts, facts_error = get_facts(int(research_code), researched.scheme_name)
    if facts is None:
        st.info(f"{facts_error} The scheme's factsheet on the fund house's website has these details.")
    else:
        for col, block in zip(st.columns(3, gap="large"), facts_html(facts)):
            col.html(block)
        st.html(f"<p class=\"mfa-note\">From <a href=\"{facts.source_url}\" target=\"_blank\">Groww's page for this "
                "fund</a> (unofficial). The scheme's factsheet is the official record.</p>")

    st.header("Portfolio holdings", anchor=False)
    holdings, holdings_error = get_holdings(int(research_code), researched.scheme_name)
    if holdings is None:
        st.info(f"{holdings_error} The fund house publishes the official portfolio every month on its website.")
    else:
        grouped = with_groups(holdings)
        groups = group_weights(grouped)
        group_word = "sector" if holdings.by_sector else "instrument type"
        top10 = top_holdings(holdings)
        left, right = st.columns([3.2, 9.6], gap="large")
        with left:
            st.html(portfolio_box_html(holdings.aum_cr, holdings.portfolio_date, securities_count(holdings),
                                       float(top10["Weight (%)"].sum()), asset_mix(holdings),
                                       (str(groups["Group"].iloc[0]), float(groups["Weight (%)"].iloc[0])),
                                       group_word))
            st.html('<h2 class="mfa-h" style="margin-top:22px">Top 10 holdings</h2>')
            st.html(holdings_table_html(top10, "Top 10 holdings by weight"))
        with right:
            st.html(f'<h2 class="mfa-h">{"Sector allocation" if holdings.by_sector else "Allocation by instrument"}</h2>')
            st.plotly_chart(charts.allocation_chart(groups, dd_colors[dd_fund]), **CHART)
            st.html(f'<h2 class="mfa-h">Inside each {group_word}</h2>')
            for i, g in groups.iterrows():
                label = f'{g["Group"]} · {g["Weight (%)"]:.2f}% of the fund · {int(g["Holdings"])} holding' \
                        + ("s" if g["Holdings"] != 1 else "")
                with st.expander(label, expanded=i == 0):
                    st.html(holdings_table_html(holdings_in_group(grouped, g["Group"]), f'Holdings in {g["Group"]}',
                                                "Share of group (%)", f"% of {group_word}"))
        st.caption(
            f"Source: [Groww's public page for {holdings.fund_name}]({holdings.source_url}), which shows the fund house's "
            "monthly portfolio disclosure. It is an unofficial feed and may lag or change; the AMC's own monthly file is "
            "the official record. Weights are % of the fund's net assets. Direct and Regular plans hold the same "
            "portfolio. "
            + ("Stocks are grouped by sector; bonds, deposits, cash and REITs are listed separately so they don't "
               "inflate a stock sector." if holdings.by_sector else
               "This is mainly a debt fund, so holdings are grouped by instrument type instead of sector.")
            + (f" {DERIVATIVES}: futures the fund has sold against stocks it holds, shown with negative weights. "
               "Sector weights are the stocks held before these hedges." if has_derivatives(holdings) else "")
            + " Cash can be slightly negative when the fund owes more than it is owed on that day.")

# ---------------------------------------------------------------------------
# Overlap: how much of the funds' money sits in the same stocks
# ---------------------------------------------------------------------------
with tab_overlap:
    st.caption("How much of your funds' money sits in the same stocks, from each fund's latest disclosed portfolio.")
    if len(fund_names) < 2:
        st.info("Add a second fund with Add fund to see how much the portfolios overlap.")
    else:
        portfolios, missing = {}, []
        for n in fund_names:
            h, err = get_holdings(int(funds[n].scheme_code), n)
            if h is None:
                missing.append(f"{shorts[n]} ({err})")
            else:
                portfolios[n] = h
        if len(portfolios) < 2:
            st.info("Holdings could not be loaded for enough funds to compare. " + " ".join(missing))
        else:
            matrix = overlap_matrix(portfolios)
            pairs = list(combinations(portfolios, 2))
            if st.session_state.get("ov_pair") not in pairs:
                st.session_state.ov_pair = max(pairs, key=lambda p: matrix.loc[p[0], p[1]])
            if len(pairs) > 1:
                pair_col, _ = st.columns([2.2, 3.8])
                pair_col.selectbox("Pair of funds", pairs, key="ov_pair",
                                   format_func=lambda p: f"{briefs[p[0]]} and {briefs[p[1]]}",
                                   help="Starts on the pair with the most overlap.")
            a, b = st.session_state.ov_pair
            ov_pct, common = overlap(portfolios[a], portfolios[b])
            level = overlap_level(ov_pct)
            st.html(overlap_sentence(shorts[a], shorts[b], ov_pct, len(common), level))
            left, right = st.columns([3.2, 9.6], gap="large")
            with left:
                st.html(overlap_box_html(ov_pct, level, len(common),
                                         {briefs[n]: len(stock_weights(portfolios[n])) for n in (a, b)},
                                         {briefs[n]: portfolios[n].portfolio_date for n in (a, b)}))
                if len(portfolios) > 2:
                    st.html('<h2 class="mfa-h" style="margin-top:22px">Every pair</h2>')
                    st.html(overlap_matrix_html(matrix, colors, briefs))
            with right:
                st.html('<h2 class="mfa-h">Stocks both funds hold</h2>')
                if common.empty:
                    st.caption("These two funds hold no stocks in common.")
                else:
                    st.html(common_stocks_html(common, briefs[a], briefs[b], colors[a], colors[b]))
            only_a, only_b = only_in(portfolios[a], portfolios[b])
            st.html('<div style="height:14px"></div>')
            for col, rows, n in zip(st.columns(2, gap="large"), (only_a, only_b), (a, b)):
                col.html(only_stocks_html(rows, briefs[n], colors[n]))
            if missing:
                st.caption("Left out because their holdings could not be loaded: " + "; ".join(missing))
            st.caption(
                "Overlap adds up, for every stock both funds hold, the smaller of its two weights: the share of the money "
                "that sits in the same stocks in both funds. A common rule of thumb: under 30% is low, 30% to 50% "
                "moderate, above 50% high. Only shares are compared (Indian and foreign); bonds, cash and derivatives are "
                "left out. Portfolios are the latest monthly disclosures, so they are a few weeks old.")

# ---------------------------------------------------------------------------
# Nifty 50 stocks: click a stock to see which equity funds hold it
# ---------------------------------------------------------------------------
with tab_stocks:
    snap, snap_error = load_snapshot()
    if snap is None:
        st.info(snap_error)
    else:
        n_funds = len(snap.funds)
        summary = stock_summary(snap)
        compared = {int(c) for c in st.session_state.funds}
        moves, moves_note = load_moves(summary[["Symbol", "Stock", "Sector"]])
        views = {"holders": "Who holds each stock",
                 "moves": f"Bought and sold in {moves.after:%B}" if moves is not None else "Bought and sold"}
        view_col, _ = st.columns([2.6, 3.4])
        nifty_view = view_col.segmented_control("View", list(views), default="holders", format_func=views.get,
                                                key="nifty_view", label_visibility="collapsed")
    if snap is not None and nifty_view == "moves":
        if moves is None:
            st.info(moves_note)
        else:
            moved = stock_moves(moves)
            st.caption(f"What {moves.n_funds} equity funds did in each Nifty 50 stock between their "
                       f"{month_pair(moves.before, moves.after)} portfolios. Click a stock to see which funds bought "
                       "and sold it.")
            st.html(moves_sentence(moved, moves.n_funds, moves.before, moves.after))
            pick_col, detail_col = st.columns([5.4, 6.6], gap="large")
            with pick_col:
                event = st.dataframe(
                    moved[["Stock", "Net (cr)", "Buying", "Selling"]],
                    key="moves_pick", on_select="rerun", selection_mode="single-row", hide_index=True,
                    height=760, width="stretch",
                    column_config={
                        "Stock": st.column_config.TextColumn("Stock", width=190),
                        "Net (cr)": st.column_config.NumberColumn(
                            "Net (Rs cr)", format="%+.0f", width=96,
                            help="Rs crore bought minus Rs crore sold by these funds. Negative = net sold."),
                        "Buying": st.column_config.NumberColumn("Buying", format="%d", width=64,
                                                                help="Funds that bought, including new holders"),
                        "Selling": st.column_config.NumberColumn("Selling", format="%d", width=64,
                                                                 help="Funds that sold, including those that sold out"),
                    })
            picked = event.selection.rows if event is not None else []
            row = moved.iloc[picked[0] if picked else 0]
            buyers, sellers = stock_trades(moves, row["Symbol"])
            with detail_col:
                st.html(stock_heading_html(row))
                if not picked:
                    st.caption("Showing the most bought stock. Click any stock in the list to switch.")
                box_col, price_col = st.columns(2, gap="large")
                box_col.html(moves_box_html(row, moves.after))
                price_col.html(moves_price_html(row, moves.splits.get(row["Symbol"])))
                buy_col, sell_col = st.columns(2, gap="large")
                buy_col.html(trades_html(buyers, "Bought", row["Stock"], compared))
                sell_col.html(trades_html(sellers, "Sold", row["Stock"], compared))
            st.header("Net buying by sector", anchor=False)
            st.plotly_chart(charts.net_buying_chart(sector_moves(moved)), **CHART)
            st.caption(
                "Bought = value now - value last month x the stock's price change: what a fund holds beyond what "
                "last month's holding would be worth had it done nothing. Negative means sold. Values are weight x "
                "fund size from each fund's monthly portfolio; prices are NSE closing prices on the two month-ends, "
                "adjusted for splits and bonus issues. Changes within the rounding of the published weights (or under "
                "1% of the shares) count as holding steady. Only funds with both months' portfolios are counted; fund "
                "houses publish within 10 days of the month-end, so a new month fills in over about two weeks.")
    elif snap is not None:
        as_of = snap.portfolio_date
        st.caption(f"Which of {n_funds} actively managed equity funds own each Nifty 50 stock: Direct plan, Growth "
                   "option, in the six equity categories of Top funds. "
                   + (f"Portfolios as of {as_of:%d %b %Y}. " if as_of is not None else "")
                   + "Click a stock to see the funds that hold it.")
        st.html(nifty_sentence(summary, n_funds))
        pick_col, detail_col = st.columns([5.4, 6.6], gap="large")
        with pick_col:
            event = st.dataframe(
                summary[["Stock", "Funds", "Share (%)", "Avg weight (%)"]],
                key="nifty_pick", on_select="rerun", selection_mode="single-row", hide_index=True,
                height=760, width="stretch",
                column_config={
                    "Stock": st.column_config.TextColumn("Stock", width=200),
                    "Funds": st.column_config.NumberColumn("Funds", format="%d", width=58,
                                                           help=f"How many of the {n_funds} funds hold it"),
                    "Share (%)": st.column_config.ProgressColumn("Share of funds", format="%.0f%%", width=130,
                                                                 min_value=0, max_value=100),
                    "Avg weight (%)": st.column_config.NumberColumn(
                        "Avg weight", format="%.2f%%", width=86,
                        help="Average % of the fund, among the funds that hold it"),
                })
        picked = event.selection.rows if event is not None else []
        stock = summary.iloc[picked[0] if picked else 0]
        holders = holders_of(snap, stock["Symbol"])
        in_scan = compared & set(snap.funds["scheme_code"].astype(int))
        yours = (len(in_scan & set(holders["scheme_code"].astype(int))), len(in_scan))
        with detail_col:
            st.html(stock_heading_html(stock))
            if not picked:
                st.caption("Showing the most widely held stock. Click any stock in the list to switch.")
            box_col, split_col = st.columns([1, 1], gap="large")
            box_col.html(stock_box_html(stock, holders, n_funds, yours))
            split_col.html(category_split_html(category_breakdown(snap, stock["Symbol"])))
            fund_codes = dict(zip(snap.funds["fund"], snap.funds["scheme_code"].astype(int)))
            searched = st.selectbox(
                "Does a fund hold it?", sorted(fund_codes), index=None, key="nifty_fund_check",
                placeholder="Type a fund's name", accept_new_options=True,
                help="Pick any of the scanned funds, or type a name. Stays picked when you switch stocks.")
            if searched:
                st.html(fund_check_html(searched, fund_codes.get(searched), holders, stock["Stock"], n_funds))
            st.html(stock_holders_html(holders, stock["Stock"], compared))
        st.caption(
            "Holdings are a monthly snapshot of each fund's disclosed portfolio, read from Groww's fund pages "
            "(unofficial); the Nifty 50 list is NSE's. Index funds and ETFs hold every Nifty 50 stock by design, so "
            "they are left out. Weights are % of the fund's net assets. Funds that closed or merged are dropped. The "
            "snapshot is refreshed monthly, when funds publish their new portfolios.")

# ---------------------------------------------------------------------------
# Client fit: risk appetite + goal + horizon -> allocation -> categories -> best-fitting funds
# ---------------------------------------------------------------------------
with tab_fit:
    st.caption("For a client meeting: enter the client's risk appetite, goal and time horizon. The app builds an "
               "allocation and shortlists the best-fitting funds from past NAV data.")
    with st.form("client_fit", border=False):
        c1, c2, c3 = st.columns([1.4, 1.2, 1.6], gap="medium")
        fit_risk = c1.segmented_control(
            "Risk appetite", RISK_LEVELS, default="Moderate",
            help="How big a fall the client can live with: Conservative (avoid losses), Moderate (some swings), "
                 "Aggressive (big swings for more growth).")
        fit_goal = c2.selectbox("Goal", list(GOALS))
        fit_years = c3.slider("Time horizon (years)", 1, 30, 10)
        a1, a2, _ = st.columns([1.4, 1.2, 1.6], gap="medium")
        fit_monthly = a1.number_input("Monthly SIP (Rs)", min_value=0, max_value=1_00_00_000, value=10_000, step=1_000,
                                      help="Amount the client will invest every month. Use 0 for none.")
        fit_lump = a2.number_input("Lump sum (Rs)", min_value=0, max_value=100_00_00_000, value=0, step=10_000,
                                   help="One-time amount to invest now. Use 0 for none.")
        if st.form_submit_button("Find the best funds", type="primary", icon=":material/search:"):
            st.session_state.fit_profile = (fit_risk or "Moderate", fit_goal, int(fit_years),
                                            float(fit_monthly), float(fit_lump))

    if "fit_profile" not in st.session_state:
        st.info("Enter the client's profile and press **Find the best funds**.")
    else:
        fit_risk_v, fit_goal_v, fit_years_v, *amounts = st.session_state.fit_profile
        monthly, lumpsum = (amounts + [0.0, 0.0])[:2]  # older sessions stored no amounts
        plan = build_plan(fit_risk_v, fit_goal_v, fit_years_v)
        results, fit_codes = [], {}
        for sleeve in plan.sleeves:
            lookback = lookback_years(sleeve, plan.years)
            ranked, qualified = pd.DataFrame(), 0
            cat_funds = get_category_funds(sleeve.category)
            if cat_funds:
                live, latest, codes = live_navs(cat_funds)
                fit_codes.update(codes)
                ranked, qualified = score_funds(live, lookback, latest, rf, plan.risk)
                if qualified == 0 and lookback > 3:  # young category: judge on 3 years instead
                    lookback = 3
                    ranked, qualified = score_funds(live, lookback, latest, rf, plan.risk)
            results.append((sleeve, ranked, qualified, lookback))
        picks = [(s.category, r["Fund"].iloc[0] if not r.empty else "") for s, r, _, _ in results]

        st.html(plan_sentence(plan, picks))
        left, right = st.columns([3.2, 9.6], gap="large")
        left.html(profile_box_html(plan))
        left.html(plan_notes_html(plan, FIT_WEIGHTS[plan.risk]))
        with right:
            if monthly > 0 or lumpsum > 0:
                weights = [s.weight for s in plan.sleeves]
                sip_parts, lump_parts = split_amount(monthly, weights), split_amount(lumpsum, weights)
                money_rows = [(s.category, fund, s.weight, sp, lp)
                              for s, (_, fund), sp, lp in zip(plan.sleeves, picks, sip_parts, lump_parts)]
                st.html(money_plan_html(money_rows, monthly, lumpsum,
                                        investment_notes(plan, sip_parts, lump_parts, lumpsum)))
            else:
                st.caption("Enter a monthly SIP or a lump sum to see how much goes into each fund.")
            for sleeve, ranked, qualified, lookback in results:
                st.html(sleeve_html(sleeve.category, sleeve.weight, sleeve.why, ranked, qualified, lookback, set(funds)))

        candidates = [f for _, f in picks if f and fit_codes.get(f) not in st.session_state.funds]
        if candidates:
            add_pick, add_btn, _ = st.columns([2.2, 1, 2.8], vertical_alignment="bottom")
            chosen = add_pick.selectbox("Open a top pick in the full analysis", candidates,
                                        format_func=lambda n: short_name(n, 70), key="fit_add_pick")
            add_btn.button("Add to comparison", icon=":material/add:", on_click=add_fund, key="fit_add_btn",
                           args=(int(fit_codes[chosen]),), disabled=len(st.session_state.funds) >= MAX_FUNDS,
                           width="stretch")
        st.caption("A shortlist from simple rules and past returns, to discuss with the client, not a recommendation "
                   "on its own. Before advising, check each scheme's expense ratio, fund size, fund manager, exit load "
                   "and riskometer, and the client's whole financial situation. In India only SEBI-registered "
                   "investment advisers may charge for personalised advice.")

# ---------------------------------------------------------------------------
# Top funds: best 5 in a category over 3, 5 and 10 years
# ---------------------------------------------------------------------------
with tab_top:
    cats = list(CATEGORIES)
    default_cat = next((c for c in cats if c.lower().startswith(category.lower())), "Flexi cap")
    pick_col, _ = st.columns([1, 2])
    cat = pick_col.selectbox("Category", cats, index=cats.index(default_cat), key="top_category")
    cat_funds = get_category_funds(cat)
    if not cat_funds:
        st.warning("Could not load the funds in this category right now. Please try again in a minute.")
    else:
        live, latest, code_of = live_navs(cat_funds)  # funds that stopped publishing NAVs are left out
        st.caption(f"{len(live)} actively managed {cat.lower()} funds (Direct plan, Growth option), ranked by trailing "
                   f"CAGR to {latest:%d %b %Y}. Sharpe uses the {rf_pct:.2f}% risk-free rate from Benchmark settings.")
        boards = {yrs: m.leaderboard(live, yrs, latest, rf) for yrs in (3, 5, 10)}
        st.html(leaders_sentence(cat, {y: (t["Fund"].iloc[0] if not t.empty else "") for y, (t, _) in boards.items()}))
        shown: list[str] = []
        for col, (yrs, (top5, qualified)) in zip(st.columns(3, gap="large"), boards.items()):
            col.html(leaderboard_html(top5, f"Best over {yrs} years", qualified, yrs, set(funds)))
            shown += list(top5["Fund"])
        candidates = [n for n in dict.fromkeys(shown) if code_of[n] not in st.session_state.funds]
        if candidates:
            add_pick, add_btn, _ = st.columns([2.2, 1, 2.8], vertical_alignment="bottom")
            chosen = add_pick.selectbox("Add a ranked fund to your comparison", candidates,
                                        format_func=lambda n: short_name(n, 70), key="top_add_pick")
            add_btn.button("Add to comparison", icon=":material/add:", on_click=add_fund,
                           args=(int(code_of[chosen]),), disabled=len(st.session_state.funds) >= MAX_FUNDS,
                           width="stretch")
            if len(st.session_state.funds) >= MAX_FUNDS:
                st.caption(f"You're comparing {MAX_FUNDS} funds, the maximum. Remove one in the header to add another.")
        st.caption("Rankings use past returns only and change with the end date. Funds that closed or merged are not "
                   "in the data, so the lists flatter the category (survivorship bias). Index funds, ETFs, "
                   "fund-of-funds and international funds are excluded; categories are matched by scheme name. "
                   "A top rank is a starting point for research, not a recommendation.")

# ---------------------------------------------------------------------------
# Risk
# ---------------------------------------------------------------------------
with tab_risk:
    st.caption("Uses the period in the header.")
    st.header("Drawdown: how far below its last peak", anchor=False)
    dds = {n: m.drawdown_series(s) for n, s in usable.items()}
    if dds:
        st.plotly_chart(charts.drawdown_chart(pd.concat(dds, axis=1), colors, bench_name, focus), **CHART)
        st.caption("0% means the fund is at a new high. The lowest point is the maximum drawdown in the Summary.")
    else:
        st.info("No fund has enough history for this period.")

    st.header("Rolling 1-year volatility", anchor=False)
    vols = {}
    for n, s in {**full_nav, bench_name: full_bench}.items():
        v = m.rolling_volatility(s)
        if start is not None:
            v = v.loc[start:end]
        if not v.empty:
            vols[n] = v
    if vols:
        st.plotly_chart(charts.rolling_vol_chart(pd.concat(vols, axis=1), colors, bench_name, focus), **CHART)
        st.caption("Each point is the annualised volatility of the previous ~252 trading days. "
                   + volatility_peak_note(vols, shorts))
    else:
        st.info("Rolling volatility needs more than one year of NAV history.")

# ---------------------------------------------------------------------------
# Crash replay: how each fund went through a past market fall
# ---------------------------------------------------------------------------
with tab_crash:
    st.caption("How your funds and the benchmark went through past market falls, and how long they took to get back. "
               "Uses each fund's full history, not the header period.")
    worst = m.max_drawdown(bench_sliced) if bench_sliced is not None else None
    has_worst = worst is not None and worst.max_drawdown < 0
    crash_labels = {**{e.key: e.name for e in EVENTS}, "worst": "Worst fall in your period", "custom": "Custom dates"}
    crash_options = [e.key for e in EVENTS] + (["worst"] if has_worst else []) + ["custom"]
    if st.session_state.get("crash_event") not in crash_options:
        st.session_state.crash_event = DEFAULT_EVENT
    choice = st.pills("Market fall", crash_options, key="crash_event", format_func=crash_labels.get,
                      label_visibility="collapsed") or DEFAULT_EVENT
    crash_event = event_by_key(choice)
    if crash_event is not None:
        fall_start, fall_end, phrase, story = crash_event.start, crash_event.end, crash_event.phrase, crash_event.story
    elif choice == "worst":
        fall_start, fall_end = worst.peak_date, worst.trough_date
        phrase = "In the benchmark's worst fall of your period"
        story = (f"The benchmark's biggest fall within the header period, found from its NAV: from its high on "
                 f"{fall_start:%d %b %Y} to its low on {fall_end:%d %b %Y}.")
    else:
        c1, c2, _ = st.columns([1, 1, 3])
        guess = (worst.peak_date, worst.trough_date) if has_worst else (end - pd.DateOffset(years=1), end)
        fall_start = pd.Timestamp(c1.date_input("Market high on", value=guess[0].date(), max_value=end.date(),
                                                format="DD/MM/YYYY", key="crash_from"))
        fall_end = pd.Timestamp(c2.date_input("Market low on", value=guess[1].date(), max_value=end.date(),
                                              format="DD/MM/YYYY", key="crash_to"))
        phrase, story = "Between the dates you picked", ""

    crash_navs = {**full_nav, bench_name: full_bench}
    if fall_start >= fall_end:
        st.error("The market high must come before the market low.")
    else:
        crash, launched_later = replay_table(crash_navs, bench_name, fall_start, fall_end)
        if crash.empty:
            st.info("Neither your funds nor the benchmark have NAVs from the start of this fall. Pick a more recent one.")
        else:
            st.html(crash_sentence(phrase, crash, bench_name, shorts))
            if story:
                st.caption(story)
            left, right = st.columns([3.2, 9.6], gap="large")
            left.html(crash_box_html(crash, bench_name))
            with right:
                with st.container(border=True):
                    st.html('<h2 class="mfa-h">Rs 100 invested at the market high</h2>')
                    st.html(f'<p class="mfa-sub">From {crash["From"].min():%d %b %Y}, through the fall and the '
                            'recovery. Dots mark each line\'s lowest point.</p>')
                    paths = replay_paths(crash_navs, crash, fall_start, fall_end)
                    st.plotly_chart(charts.crash_chart(paths, colors, bench_name, fall_start, fall_end, focus), **CHART)
            shown = crash.drop(columns="From").rename(columns={"Days to recover": "Time to recover"})
            st.html(entity_table_html(
                shown, colors, bench_name, shorts,
                formats={"Fall": lambda v: pct(v, 1), "Lowest on": day_text,
                         "Of benchmark's fall": lambda v: pct(v, 0),
                         "Back on": lambda v: day_text(v, missing="Not yet"), "Time to recover": duration},
                best_rules={"Fall": "max", "Of benchmark's fall": "min", "Time to recover": "min"},
                caption="How each fund went through the fall", focus=focus))
            if launched_later:
                first_nav = {n: (funds[n] if n in funds else bench).inception_date for n in launched_later}
                st.caption("Not in this replay because they had no NAV yet when the fall began: "
                           + "; ".join(f"{shorts[n]} (NAV since {d:%b %Y})" for n, d in first_nav.items()) + ".")
            st.caption("Fall: from the NAV at the market high to the lowest NAV during the fall. Of benchmark's fall: the "
                       "fund's fall as a share of the benchmark's (80% = it fell 0.8 times as much; lower is better in "
                       "a crash). Back on: the first day the NAV was back at its level at the market high; the time to "
                       "recover counts from the high. Starred figures are the best among your funds. The dates of the "
                       "listed falls were read off the Nifty 50 index fund's NAV.")

# ---------------------------------------------------------------------------
# Consistency (rolling returns)
# ---------------------------------------------------------------------------
with tab_roll:
    st.caption(f"Uses each fund's full history up to {end:%d %b %Y}, not the header period. "
               "Rolling returns show consistency. Trailing returns depend on today's date.")
    window = st.radio("Holding period", ["1Y", "3Y", "5Y"], index=1, horizontal=True,
                      format_func=lambda w: PERIODS[w])
    years = m.PERIOD_YEARS[window]
    rolling = {n: m.rolling_cagr(s, years) for n, s in full_nav.items()}
    bench_roll = m.rolling_cagr(full_bench, years)
    plot = {n: r for n, r in rolling.items() if not r.empty}
    if not bench_roll.empty:
        plot[bench_name] = bench_roll
    if not plot:
        st.info(f"None of the funds has more than {years} years of history. Try a shorter holding period.")
    else:
        st.plotly_chart(charts.rolling_returns_chart(pd.concat(plot, axis=1), colors, bench_name, years, focus),
                        **CHART)
        st.caption(f"Each point is the CAGR you'd have earned by investing on that date and holding for {years} years. "
                   "In the table, Median, Worst and Best are rolling CAGRs; Beat benchmark and Positive are the share "
                   "of windows; Windows is how many start dates were tested.")
        summary = m.rolling_summary({**rolling, bench_name: bench_roll}, bench_roll)
        summary.loc[bench_name, "Beat benchmark (%)"] = None
        cols = ["Median (%)", "Beat benchmark (%)", "Positive (%)", "Minimum (%)", "Maximum (%)", "Periods"]
        summary = summary[cols].rename(columns={"Minimum (%)": "Worst (%)", "Maximum (%)": "Best (%)",
                                                "Periods": "Windows"})
        st.html(entity_table_html(
            summary, colors, bench_name, shorts,
            formats={"Beat benchmark (%)": lambda v: num(v, 1), "Positive (%)": lambda v: num(v, 1),
                     "Windows": lambda v: num(v, 0)},
            best_rules={"Median (%)": "max", "Beat benchmark (%)": "max", "Positive (%)": "max",
                        "Worst (%)": "max", "Best (%)": "max"},
            caption=f"{years}-year rolling return summary", focus=focus))

# ---------------------------------------------------------------------------
# Calendar years
# ---------------------------------------------------------------------------
with tab_cal:
    st.caption(f"Uses each fund's full history up to {end:%d %b %Y}, not the header period.")
    cal = pd.concat({**{n: m.calendar_year_returns(s) for n, s in full_nav.items()},
                     bench_name: m.calendar_year_returns(full_bench)}, axis=1).sort_index().dropna(how="all")
    if cal.empty:
        st.info("Calendar-year returns need NAVs from at least the end of one year to the end of the next.")
    else:
        ytd_year = end.year if (end.month < 12 or end.day < 24) else None
        st.header("Return in each calendar year", anchor=False)
        st.plotly_chart(charts.calendar_chart(cal.tail(10), colors, bench_name, focus), **CHART)
        st.caption("Chart shows the last 10 years. Each year runs from the last NAV of the previous year to the last NAV "
                   "of that year." + (f" {end.year} is year-to-date." if ytd_year else ""))
        st.html(year_table_html(cal, colors, bench_name, shorts, ytd_year, focus))

# ---------------------------------------------------------------------------
# SIP backtest
# ---------------------------------------------------------------------------
with tab_sip:
    st.caption("Uses its own start date below, not the header period.")
    st.header("SIP backtest", anchor=False)
    c1, c2, c3, c4 = st.columns(4)
    amount = c1.number_input("Monthly amount (Rs)", min_value=100, max_value=10_00_000, value=5_000, step=500)
    sip_start = c2.date_input("Start date", value=(end - pd.DateOffset(years=5)).date(),
                              max_value=end.date(), min_value=pd.Timestamp("1995-01-01").date(),
                              format="DD/MM/YYYY")
    sip_day = c3.number_input("SIP day of month (1 to 28)", min_value=1, max_value=28, value=5)
    step_up = c4.number_input("Yearly step-up (%)", min_value=0.0, max_value=50.0, value=0.0, step=5.0,
                              help="Raise the SIP amount by this % every 12 instalments.")

    sip_results = {n: run_sip(s, amount, sip_start, int(sip_day), step_up, end)
                   for n, s in {**full_nav, bench_name: full_bench}.items()}
    sip_results = {n: r for n, r in sip_results.items() if r is not None}
    if not sip_results:
        st.info("No SIP instalment falls inside the available NAV history. Try an earlier start date.")
    else:
        sip_table = pd.DataFrame({
            n: {"XIRR": r.xirr, "Current value": r.current_value, "Profit": r.profit, "Invested": r.total_invested}
            for n, r in sip_results.items()}).T
        st.html(entity_table_html(
            sip_table, colors, bench_name, shorts,
            formats={"XIRR": pct, "Current value": inr, "Profit": inr, "Invested": inr},
            best_rules={"XIRR": "max"}, caption="SIP backtest result per fund", focus=focus))
        starts = {r.transactions["NAV date"].iloc[0] for r in sip_results.values()}
        counts = {len(r.transactions) for r in sip_results.values()}
        if len(starts) == 1 and len(counts) == 1:
            st.caption(f"{counts.pop()} monthly instalments, the first on {starts.pop():%d %b %Y}.")
        late = [shorts.get(n, n) for n, r in sip_results.items()
                if r.transactions["NAV date"].iloc[0] > pd.Timestamp(sip_start) + pd.Timedelta(days=35)]
        if late:
            st.caption("Started later because the fund didn't exist yet: " + ", ".join(late)
                       + ". Their totals are not directly comparable.")
        st.plotly_chart(charts.sip_chart({n: r.timeline for n, r in sip_results.items()}, colors, bench_name, focus),
                        **CHART)
        st.caption(f"Valued at the NAV of {end:%d %b %Y}. Units are bought on the SIP date, or the next NAV date if "
                   "the market was closed. Ignores stamp duty, exit load and tax.")

# ---------------------------------------------------------------------------
# Glossary
# ---------------------------------------------------------------------------
with tab_learn:
    st.header("Glossary in plain English", anchor=False)
    for term, meaning, example in GLOSSARY:
        with st.expander(term):
            st.markdown(f"{meaning}\n\n*Example:* {example}")

footer()
