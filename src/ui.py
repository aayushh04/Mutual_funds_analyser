"""Presentation helpers for the "Research Desk" design: page CSS, the research-note blocks
(headline, rating box, key data, thesis, rating summary), HTML tables and number formats.

Everything here returns strings. app.py decides where they go.
"""

from __future__ import annotations

import html
import re
from typing import Callable, Optional, Sequence

import pandas as pd

from src.content import METRIC_GROUPS, METRIC_TIPS
from src.metrics import rating

# Research Desk tokens (dark, warm). Contrast measured against GROUND / SHEET.
GROUND = "#111315"    # page (matches theme backgroundColor)
SHEET = "#1a1d21"     # raised panels and table headers
LINE = "#2a2d31"      # hairline rules
INK = "#e9e4da"       # body text, warm ivory (14:1)
MUTED = "#a39d92"     # secondary text (6.9:1)
GOLD = "#d6b25e"      # house colour as text (8:1); fills use the theme primary
SERIF = "'Source Serif 4', Georgia, serif"
BENCH_SWATCH = "#8e939a"  # must match charts.BENCH_COLOR
RATING_STYLE = {      # (text colour, tint) per rating; always shown as words too
    "OUTPERFORM": ("#6fd3a0", "rgba(47,163,107,.13)"),
    "IN-LINE": ("#c9ccd1", "rgba(142,147,154,.14)"),
    "UNDERPERFORM": ("#f08a96", "rgba(208,80,94,.14)"),
    "NOT RATED": ("#a39d92", "rgba(142,147,154,.10)"),
    "BENCHMARK": ("#c9ccd1", "rgba(142,147,154,.14)"),
}

STAR_MASK = ("url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16'%3E%3Cpath "
             "d='M8 1.2l2 4.3 4.7.6-3.4 3.2.9 4.7L8 11.7 3.8 14l.9-4.7L1.3 6.1 6 5.5z'/%3E%3C/svg%3E\") center / contain no-repeat")

PAGE_CSS = f"""
<style>
::selection {{ background: rgba(214,178,94,.35); color: #fff; }}
:focus-visible {{ outline: 2px solid {GOLD}; outline-offset: 2px; }}
html {{ scrollbar-color: #33373c {GROUND}; }}
[data-testid="stMainBlockContainer"] {{ padding-top: 1.6rem; max-width: 1480px; }}
/* Streamlit's top bar is see-through and lets clicks pass, except on its own menu. */
[data-testid="stHeader"], [data-testid="stHeader"] * {{ background: transparent; pointer-events: none; }}
[data-testid="stHeader"] button, [data-testid="stHeader"] button * {{ pointer-events: auto; }}
.st-key-mfa-header {{ border-bottom: 1px solid {LINE}; padding-bottom: 14px; margin-bottom: 4px; }}
/* Selected funds: neutral chips, full short names. Gold goes to the primary action, Add fund. */
.st-key-mfa-header [data-baseweb="tag"] {{ background: {SHEET} !important; border: 1px solid #3a3e44; max-width: none !important; }}
.st-key-mfa-header [data-baseweb="tag"] span {{ color: {INK} !important; max-width: none !important; }}
.st-key-mfa-header [data-testid="stColumn"]:nth-child(3) [data-testid="stPopover"] button {{
  background: #8a6a22; border-color: #8a6a22; color: #fff; }}
.st-key-mfa-header [data-testid="stColumn"]:nth-child(3) [data-testid="stPopover"] button:hover {{ background: #9b7828; border-color: #9b7828; }}
.st-key-mfa-header [data-testid="stColumn"]:nth-child(3) [data-testid="stPopover"] button * {{ color: #fff !important; }}
/* Rating summary: the tag sits under the fund name so Fund, CAGR, Alpha, Sharpe fit the centre column. */
.mfa-rin {{ display: block; margin-top: 4px; }}
.mfa-rs .mfa-table th[scope="row"], .mfa-rs .mfa-table thead th {{ min-width: 0; }}
.mfa-profile {{ border: 1px solid #3a3e44; background: {SHEET}; border-radius: 6px; padding: 18px 20px;
  animation: mfa-settle .55s cubic-bezier(.16,1,.3,1) both; }}
.mfa-profile .r {{ font: 700 clamp(1.6rem, 2.1vw, 2.2rem)/1 {SERIF}; color: {INK}; letter-spacing: -.01em; margin: 2px 0 8px; }}
.mfa-profile .f {{ font: 600 1.1rem/1.3 {SERIF}; color: {INK}; }}
.mfa-profile .b {{ color: {MUTED}; font-size: .86rem; margin-top: 4px; }}
.mfa-alloc {{ display: flex; gap: 2px; height: 10px; margin: 16px 0 10px; border-radius: 3px; overflow: hidden; }}
.mfa-alloc .g, .mfa-alloc-key i.g {{ background: #d9d3c7; }}
.mfa-alloc .s, .mfa-alloc-key i.s {{ background: #5a5f66; }}
.mfa-alloc-key {{ display: grid; gap: 4px; font-size: .9rem; color: {MUTED}; font-variant-numeric: tabular-nums; }}
.mfa-alloc-key b {{ color: {INK}; font-weight: 600; }}
.mfa-alloc-key i {{ display: inline-block; width: 9px; height: 9px; border-radius: 2px; margin-right: 7px; }}
.mfa-notes {{ margin: 14px 0 0 !important; padding-left: 18px !important; color: {MUTED}; font-size: .86rem; line-height: 1.5; }}
.mfa-notes li {{ margin-bottom: 6px; }}
.mfa-w {{ font: 400 .9rem {SERIF}; color: {MUTED}; margin-left: 6px; }}
.mfa-sleeve {{ margin-bottom: 22px; }}
.mfa-money .mfa-table th[scope="row"] {{ position: static; padding-left: 0; width: 50%; }}
.mfa-cat {{ display: block; color: {MUTED}; font-size: .82rem; margin-top: 2px; }}
.mfa-table tr.mfa-total th, .mfa-table tr.mfa-total td {{ border-bottom: none; border-top: 1px solid #3a3e44; }}
.mfa-lead {{ font: 600 1.22rem/1.4 {SERIF}; color: {INK}; margin: 6px 0 2px; max-width: 70ch; text-wrap-style: pretty; }}
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p {{ color: {MUTED} !important; opacity: 1 !important; }}
[data-testid="stCaptionContainer"] {{ max-width: 80ch; }}
[data-testid="stMarkdownContainer"] p, .mfa-thesis p, .mfa-head {{ text-wrap-style: pretty; }}
input::placeholder, textarea::placeholder {{ color: #8f897f !important; opacity: 1; }}
button[role="tab"][aria-selected="true"] p,
[data-testid="stBaseButton-segmented_controlActive"] p {{ color: {GOLD} !important; }}
button[role="tab"] p {{ font-weight: 600; }}
[data-testid="stPopoverBody"] [data-testid="stButton"] button,
[data-testid="stPopoverBody"] [data-testid="stButton"] button > div,
[data-testid="stPopoverBody"] [data-testid="stButton"] button > div > span {{ justify-content: flex-start; text-align: left; width: 100%; }}

.mfa-brand {{ font: 700 1.3rem/1.2 {SERIF}; color: {INK}; white-space: nowrap; padding-top: .35rem; }}
.mfa-brand span {{ color: {GOLD}; }}
.mfa-mast {{ display: flex; align-items: baseline; justify-content: space-between; gap: 24px; flex-wrap: wrap;
  border-bottom: 1px solid {LINE}; padding: 4px 0 14px; }}
.mfa-head {{ font: 600 1.85rem/1.2 {SERIF}; color: {INK}; margin: 0; max-width: 42ch; letter-spacing: -.005em; }}
.mfa-meta {{ color: {MUTED}; font-size: .92rem; font-variant-numeric: tabular-nums; }}
.mfa-h {{ font: 600 1.3rem/1.25 {SERIF}; color: {INK}; margin: 0 0 10px; }}
.mfa-sub {{ color: {MUTED}; font-size: .85rem; margin: -6px 0 6px; }}

@keyframes mfa-settle {{ from {{ opacity: 0; transform: translateY(6px); }} to {{ opacity: 1; transform: none; }} }}
.mfa-rating {{ border: 1px solid var(--rc); background: var(--rt); border-radius: 6px; padding: 18px 20px;
  animation: mfa-settle .55s cubic-bezier(.16,1,.3,1) both; }}
.mfa-rating .r {{ font: 700 clamp(1.7rem, 2.3vw, 2.5rem)/1 {SERIF}; color: var(--rc); margin: 2px 0 8px; letter-spacing: -.01em; }}
.mfa-rating .f {{ font: 600 1.2rem/1.25 {SERIF}; color: {INK}; }}
.mfa-rating .b {{ color: {MUTED}; font-size: .88rem; margin-top: 3px; }}

.mfa-kd {{ width: 100%; border-collapse: collapse; margin-top: 18px; font-variant-numeric: tabular-nums; color: {INK}; }}
.mfa-kd caption {{ text-align: left; font: 600 1.02rem {SERIF}; padding-bottom: 4px; color: {INK}; }}
.mfa-kd td {{ padding: 8px 0; border-bottom: 1px solid {LINE}; font-size: .95rem; }}
.mfa-kd td:last-child {{ text-align: right; font-weight: 600; }}

.mfa-thesis p {{ margin: 0 0 13px; font-size: 1.02rem; line-height: 1.55; color: #d9d3c7; max-width: 62ch; }}
.mfa-thesis b {{ color: #fff; font-weight: 600; }}

.mfa-check {{ border-left: 3px solid var(--rc); background: {SHEET}; border-radius: 0 4px 4px 0; padding: 10px 14px;
  margin: 0 0 18px; font-size: .93rem; line-height: 1.5; color: {MUTED}; }}
.mfa-check b {{ color: {INK}; font-weight: 600; }}
.mfa-check .v {{ display: block; color: var(--rc); font-weight: 700; font-size: .76rem; letter-spacing: .06em; }}

.mfa-tag {{ display: inline-block; padding: 2px 8px; border-radius: 3px; font-size: .74rem; font-weight: 700;
  letter-spacing: .05em; color: var(--rc); background: var(--rt); }}

.mfa-funds {{ list-style: none; margin: 0 !important; padding: 0 !important; display: grid; gap: 6px; }}
.mfa-funds li {{ font-size: .9rem; color: {MUTED}; line-height: 1.4; margin: 0 !important; padding: 0 !important; transition: opacity .25s ease; }}
.mfa-funds li b {{ color: {INK}; font-weight: 600; }}

.mfa-wrap {{ overflow-x: auto; -webkit-overflow-scrolling: touch;
  background: linear-gradient(to right, {GROUND} 30%, rgba(17,19,21,0)) left center / 24px 100% no-repeat local,
              linear-gradient(to left, {GROUND} 30%, rgba(17,19,21,0)) right center / 24px 100% no-repeat local,
              radial-gradient(farthest-side at 0 50%, rgba(0,0,0,.6), rgba(0,0,0,0)) left center / 12px 100% no-repeat scroll,
              radial-gradient(farthest-side at 100% 50%, rgba(0,0,0,.6), rgba(0,0,0,0)) right center / 12px 100% no-repeat scroll,
              {GROUND}; }}
.mfa-table {{ border-collapse: collapse; width: 100%; font-size: .93rem; font-variant-numeric: tabular-nums; color: {INK}; }}
.mfa-table caption {{ position: absolute; left: -9999px; }}
.mfa-table th, .mfa-table td {{ padding: 9px 12px; border-bottom: 1px solid {LINE}; text-align: right; white-space: nowrap;
  transition: background-color .15s ease, opacity .25s ease; }}
.mfa-table th:first-child, .mfa-table td:first-child {{ padding-left: 0; }}
.mfa-table thead th {{ color: {MUTED}; font-size: .82rem; font-weight: 600; vertical-align: bottom; white-space: normal; min-width: 72px;
  border-bottom: 1px solid #3a3e44; }}
.mfa-table th[scope="row"] {{ text-align: left; font-weight: 400; position: sticky; left: 0; background: {GROUND}; z-index: 2;
  white-space: normal; min-width: 140px; }}
.mfa-table thead th:first-child {{ text-align: left; position: sticky; left: 0; background: {GROUND}; z-index: 3; }}
.mfa-table tr.mfa-group th {{ text-align: left; color: {INK}; font: 600 .98rem {SERIF}; padding-top: 16px; position: static;
  border-bottom: 1px solid #3a3e44; }}
.mfa-table tbody tr:not(.mfa-group):hover td, .mfa-table tbody tr:not(.mfa-group):hover th[scope="row"] {{ background-color: #1b1e22; }}
.mfa-term {{ text-decoration: underline dotted #6b665e; text-underline-offset: 3px; cursor: help; }}
.mfa-swatch {{ display: inline-block; width: 9px; height: 9px; border-radius: 2px; margin-right: 7px; vertical-align: 1px; }}
.mfa-best {{ color: #6fd3a0; font-weight: 700; }}
.mfa-best::before {{ content: ""; display: inline-block; width: 10px; height: 10px; margin-right: 5px; vertical-align: -1px;
  background: currentColor; -webkit-mask: {STAR_MASK}; mask: {STAR_MASK}; }}
.mfa-na {{ color: {MUTED}; }}
.mfa-table .mfa-dim, .mfa-funds li.mfa-dim {{ opacity: .38; }}
.mfa-table thead th.mfa-lit {{ color: {GOLD}; box-shadow: inset 0 -2px 0 {GOLD}; }}
.mfa-sr {{ position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }}
.mfa-note {{ color: {MUTED}; font-size: .8rem; margin-top: 8px; }}
.mfa-rank {{ font: 600 1.05rem {SERIF}; color: {GOLD}; text-align: left !important; width: 28px; }}
.mfa-lb .mfa-table thead th {{ min-width: 0; white-space: nowrap; }}
.mfa-lb .mfa-table thead th:nth-child(-n+2) {{ text-align: left; }}
.mfa-lb .mfa-table th[scope="row"] {{ min-width: 0; position: static; padding-left: 4px; }}
.mfa-lb .mfa-table td.mfa-rank, .mfa-lb .mfa-table thead th:first-child {{ width: 26px; padding-right: 4px; }}
/* Fund deep-dive: two-row header on the year-by-year table; holdings tables keep long names readable. */
.mfa-yy .mfa-table thead th.mfa-cg {{ text-align: center; color: {INK}; border-bottom: 1px solid {LINE}; }}
.mfa-yy .mfa-table thead th[rowspan] {{ vertical-align: bottom; }}
.mfa-hold .mfa-table th[scope="row"] {{ position: static; min-width: 0; width: 60%; }}
.mfa-hold .mfa-table thead th:first-child {{ position: static; }}
.mfa-ov .mfa-table th[scope="row"] {{ width: auto; }}
/* Long lists scroll inside a fixed height; the column heads stay in view. */
.mfa-scroll .mfa-wrap {{ max-height: 540px; overflow-y: auto; }}
.mfa-scroll .mfa-table thead th {{ position: sticky; top: 0; background: {GROUND}; z-index: 3; }}
.mfa-lb .mfa-table td.mfa-rank {{ color: {MUTED}; }}
.mfa-split .mfa-table th[scope="row"] {{ position: static; min-width: 0; white-space: nowrap; }}
.mfa-split .mfa-table thead th:first-child {{ position: static; }}
.mfa-split .mfa-table thead th {{ min-width: 0; }}
.mfa-split .mfa-table th, .mfa-split .mfa-table td {{ padding-left: 6px; padding-right: 6px; }}
.mfa-stock {{ font: 600 1.6rem/1.2 {SERIF}; color: {INK}; margin: 0; }}
/* Key-data rows with long text (exit load): label on top, plain text below. */
.mfa-kd tr.mfa-long td {{ text-align: left; font-weight: 400; color: {MUTED}; font-size: .9rem; line-height: 1.45; }}
.mfa-kd tr.mfa-long td span {{ display: block; color: {INK}; font-size: .95rem; margin-bottom: 3px; }}

@media (prefers-reduced-motion: reduce) {{
  .mfa-rating, .mfa-profile {{ animation: none; }}
  .mfa-table th, .mfa-table td, .mfa-funds li {{ transition: none; }}
}}
[data-testid="stTabs"] button[role="tab"] p {{ white-space: nowrap; }}
@media (max-width: 640px) {{
  /* Phone: pack the header controls two per row instead of one tall stack. */
  .st-key-mfa-header [data-testid="stHorizontalBlock"] {{ flex-wrap: wrap; gap: .5rem; }}
  .st-key-mfa-header [data-testid="stColumn"] {{ min-width: calc(50% - .25rem) !important; flex: 1 1 calc(50% - .25rem) !important; }}
  .st-key-mfa-header [data-testid="stColumn"]:nth-child(-n+2) {{ min-width: 100% !important; flex-basis: 100% !important; }}
  /* Phone: the menu button sits over the content column, so its bar gets a solid ground
     and the page starts below it; nothing scrolls under the button. */
  [data-testid="stHeader"] {{ background: {GROUND}; }}
  [data-testid="stMainBlockContainer"] {{ padding-top: 4rem; }}
  .mfa-head {{ font-size: 1.45rem; }}
  .mfa-rating .r {{ font-size: 2rem; }}
  .mfa-table {{ font-size: .86rem; }}
  .mfa-table th, .mfa-table td {{ padding: 8px 9px; }}
}}
</style>
"""


# ---------------------------------------------------------------------------
# Number formats
# ---------------------------------------------------------------------------

def _missing(value: object) -> bool:
    return value is None or (isinstance(value, float) and pd.isna(value))


def inr(value: Optional[float]) -> str:
    """Rupees with Indian digit grouping: 452508 -> 'Rs 4,52,508' (lakh/crore style)."""
    if _missing(value):
        return "—"
    digits = str(int(round(abs(float(value)))))
    if len(digits) > 3:
        head, tail = digits[:-3], digits[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        digits = ",".join(groups) + "," + tail
    return ("-" if float(value) < 0 else "") + "Rs " + digits


def pct(value: Optional[float], decimals: int = 2) -> str:
    """Decimal -> '12.34%'; missing -> '—'."""
    return "—" if _missing(value) else f"{float(value) * 100:.{decimals}f}%"


def num(value: object, decimals: int = 2) -> str:
    """Plain number with fixed decimals; text passes through; missing -> '—'."""
    if _missing(value):
        return "—"
    if isinstance(value, (int, float)):
        return f"{value:,.{decimals}f}"
    return str(value)


_PLAN_SUFFIX = re.compile(r"\s*[-–(]+\s*(?:direct|growth|regular|dir\b)", re.IGNORECASE)
_SMALL_WORDS = {"of", "and", "the", "&"}


def display_case(name: str) -> str:
    """Even out fund-house casing: 'BANK OF INDIA FLEXI CAP FUND' -> 'Bank of India Flexi Cap Fund',
    'ICICI Prudential Flexi Cap fund' -> '... Fund'. Short all-caps words (SBI, UTI, ITI) stay as they are."""
    shouting = name.isupper()
    out = []
    for i, w in enumerate(name.split()):
        lw = w.lower()
        if shouting and not (len(w) <= 3 and lw not in _SMALL_WORDS | {"cap"}):
            w = lw if (lw in _SMALL_WORDS and i) else w.capitalize()
        elif w.islower() and lw not in _SMALL_WORDS:
            w = w[:1].upper() + w[1:]
        out.append(w)
    return " ".join(out)


def short_name(name: str, limit: int = 40) -> str:
    """Drop the plan/option suffix ("- Direct Plan - Growth", "- GROWTH", "(Direct)") from a scheme name.

    Fund houses write these suffixes inconsistently, so everything from the first
    dash or bracket that starts a plan/option word is cut, in any letter case.
    """
    name = display_case(_PLAN_SUFFIX.split(name, maxsplit=1)[0].strip())
    return name if len(name) <= limit else name[: limit - 1] + "…"


def brief_names(fund_names: Sequence[str]) -> dict[str, str]:
    """Shortest readable labels for tight spaces (spotlight buttons, chart line ends).

    Drops a trailing 'Fund' and any words every fund shares at the end (e.g. 'Flexi Cap'),
    so 'Parag Parikh Flexi Cap Fund' and 'HDFC Flexi Cap Fund' become 'Parag Parikh' and 'HDFC'.
    """
    words = {n: short_name(n, 200).split() for n in fund_names}
    for w in words.values():
        if len(w) > 1 and w[-1].lower() == "fund":
            w.pop()
    if len(words) > 1:
        while all(len(w) > 1 for w in words.values()) and len({w[-1].lower() for w in words.values()}) == 1:
            for w in words.values():
                w.pop()
    return {n: " ".join(w) for n, w in words.items()}


def _value(table: pd.DataFrame, row: str, col: str) -> Optional[float]:
    """A numeric cell of the metrics table, or None."""
    v = pd.to_numeric(pd.Series([table.loc[row, col]]), errors="coerce").iloc[0]
    return None if pd.isna(v) else float(v)


# ---------------------------------------------------------------------------
# Research-note blocks
# ---------------------------------------------------------------------------

def fund_ratings(table: pd.DataFrame, fund_names: list[str], bench_name: str) -> dict[str, str]:
    """Computed rating for every fund (see metrics.rating)."""
    bench = _value(table, "CAGR (%)", bench_name)
    return {f: rating(_value(table, "CAGR (%)", f), bench, _value(table, "Alpha (%)", f)) for f in fund_names}


def leader(table: pd.DataFrame, fund_names: list[str]) -> Optional[str]:
    """The fund with the highest CAGR (or absolute return when the period is under a year)."""
    row = "CAGR (%)" if any(_value(table, "CAGR (%)", f) is not None for f in fund_names) else "Absolute return (%)"
    scores = {f: _value(table, row, f) for f in fund_names}
    scores = {f: v for f, v in scores.items() if v is not None}
    return max(scores, key=scores.get) if scores else None


def category_label(categories: Sequence[str]) -> str:
    """'Equity Scheme - Flexi Cap Fund' for every fund -> 'Flexi cap'; mixed -> 'Fund'."""
    cleaned = {c.split(" - ")[-1].replace(" Fund", "").strip() for c in categories}
    if len(cleaned) == 1:
        label = cleaned.pop()
        return label[:1].upper() + label[1:].lower() if label and label != "Unknown" else "Fund"
    return "Fund"


def headline_html(table: pd.DataFrame, fund_names: list[str], short_names: dict[str, str], category: str,
                  meta: str) -> str:
    """Masthead: a serif sentence naming the leader, with the period on the right."""
    top = leader(table, fund_names)
    if top is None:
        text = f"{category} comparison: not enough history for this period"
    else:
        text = f"{category} comparison: {short_names.get(top, top)} leads on return"
        sharpe = {f: _value(table, "Sharpe ratio", f) for f in fund_names}
        sharpe = {f: v for f, v in sharpe.items() if v is not None}
        if len(fund_names) > 1 and sharpe and max(sharpe, key=sharpe.get) == top:
            text += " and risk-adjusted return"
    return (f'<div class="mfa-mast"><h1 class="mfa-head">{html.escape(text)}</h1>'
            f'<div class="mfa-meta">{html.escape(meta)}</div></div>')


def rating_box_html(fund: str, verdict: str, bench_short: str, short_names: dict[str, str]) -> str:
    """The large rating stamp for one fund."""
    color, tint = RATING_STYLE.get(verdict, RATING_STYLE["NOT RATED"])
    return (f'<div class="mfa-rating" style="--rc:{color};--rt:{tint}">'
            f'<div class="r">{verdict}</div>'
            f'<div class="f">{html.escape(short_names.get(fund, fund))}</div>'
            f'<div class="b">against {html.escape(bench_short)} (index fund NAV as proxy)</div></div>')


def key_data_html(table: pd.DataFrame, fund: str, inception: pd.Timestamp, period_word: str) -> str:
    """Key data box for one fund, like the sidebar of a research note."""
    rows = [
        (f"CAGR, {period_word}", num(_value(table, "CAGR (%)", fund)) + "%" if _value(table, "CAGR (%)", fund) is not None else "n/a"),
        ("Jensen's alpha", f"{_value(table, 'Alpha (%)', fund):+.2f}%" if _value(table, "Alpha (%)", fund) is not None else "n/a"),
        ("Beta", num(_value(table, "Beta", fund))),
        ("Sharpe ratio", num(_value(table, "Sharpe ratio", fund))),
        ("Worst fall", num(_value(table, "Max drawdown (%)", fund)) + "%" if _value(table, "Max drawdown (%)", fund) is not None else "n/a"),
        ("Recovered by", str(table.loc["Recovered on", fund]) if not _missing(table.loc["Recovered on", fund]) else "n/a"),
        ("NAV history since", f"{inception:%b %Y}"),
    ]
    body = "".join(f"<tr><td>{html.escape(k)}</td><td>{html.escape(v)}</td></tr>" for k, v in rows)
    return f'<table class="mfa-kd"><caption>Key data</caption>{body}</table>'


def thesis_html(table: pd.DataFrame, fund: str, bench_name: str, short_names: dict[str, str],
                final_value: Optional[float]) -> str:
    """Three plain-English reasons (return, risk, skill), written from the numbers."""
    bench = html.escape(short_names.get(bench_name, bench_name))
    c, bc = _value(table, "CAGR (%)", fund), _value(table, "CAGR (%)", bench_name)
    points = []
    if c is not None and bc is not None:
        grew = f", turning Rs 10,000 into {inr(final_value)}" if final_value else ""
        points.append(f"<b>Return:</b> compounded {c:.2f}% a year against {bc:.2f}% for {bench}{grew}.")
    else:
        a, ba = _value(table, "Absolute return (%)", fund), _value(table, "Absolute return (%)", bench_name)
        if a is not None and ba is not None:
            points.append(f"<b>Return:</b> gained {a:.2f}% over the period against {ba:.2f}% for {bench}.")
    v, bv = _value(table, "Volatility (%)", fund), _value(table, "Volatility (%)", bench_name)
    d, bd = _value(table, "Max drawdown (%)", fund), _value(table, "Max drawdown (%)", bench_name)
    if v is not None and bv is not None and d is not None and bd is not None:
        ride = "less bumpy than" if v < bv else ("bumpier than" if v > bv else "as bumpy as")
        fall = "shallower" if d > bd else ("deeper" if d < bd else "the same")
        points.append(f"<b>Risk:</b> it was {ride} the index ({v:.2f}% volatility vs {bv:.2f}%) and its worst fall was "
                      f"{fall}, {d:.2f}% vs {bd:.2f}%.")
    b, al = _value(table, "Beta", fund), _value(table, "Alpha (%)", fund)
    if b is not None and al is not None:
        risk = "slightly less" if 0.8 <= b < 0.97 else ("much less" if b < 0.8 else ("more" if b > 1.03 else "about the same"))
        if al >= 0:
            points.append(f"<b>Skill:</b> with a beta of {b:.2f} it took {risk} market risk than the index, yet earned "
                          f"{al:.2f}% a year above what that risk explains.")
        else:
            points.append(f"<b>Skill:</b> with a beta of {b:.2f} it took {risk} market risk than the index, but earned "
                          f"{abs(al):.2f}% a year less than that risk explains.")
    if not points:
        return '<div class="mfa-thesis"><p>Not enough history for this period. Try a longer period or another fund.</p></div>'
    return '<div class="mfa-thesis">' + "".join(f"<p>{p}</p>" for p in points) + "</div>"


RATING_ORDER = {"OUTPERFORM": 0, "IN-LINE": 1, "UNDERPERFORM": 2, "NOT RATED": 3}


def rating_order(table: pd.DataFrame, fund_names: list[str], bench_name: str) -> list[str]:
    """Funds best-first: by rating, then by CAGR (highest first). The benchmark is not included."""
    ratings = fund_ratings(table, fund_names, bench_name)

    def key(f: str) -> tuple[int, float]:
        c = _value(table, "CAGR (%)", f)
        return RATING_ORDER.get(ratings[f], 9), -(c if c is not None else float("-inf"))
    return sorted(fund_names, key=key)


def rating_summary_html(table: pd.DataFrame, fund_names: list[str], bench_name: str, colors: dict[str, str],
                        short_names: dict[str, str], focus: Optional[str] = None) -> str:
    """Every fund with its computed rating, CAGR, alpha and Sharpe; leader first, benchmark last.

    The rating tag sits under the fund name, so the table fits a narrow column or a phone
    without scrolling sideways.
    """
    ratings = fund_ratings(table, fund_names, bench_name)
    head = ['<th scope="col">Fund</th>', '<th scope="col">CAGR</th>', '<th scope="col">Alpha</th>',
            '<th scope="col">Sharpe</th>']
    body = []
    for name in rating_order(table, fund_names, bench_name) + [bench_name]:
        verdict = "BENCHMARK" if name == bench_name else ratings[name]
        color, tint = RATING_STYLE[verdict]
        tag = f'<span class="mfa-tag" style="--rc:{color};--rt:{tint}">{verdict}</span>'
        cagr, alpha, sharpe = (_value(table, r, name) for r in ("CAGR (%)", "Alpha (%)", "Sharpe ratio"))
        dim = ' class="mfa-dim"' if _dimmed(name, focus, bench_name) else ""
        body.append(
            f"<tr{dim}><th scope=\"row\">{_swatch(name, colors, bench_name)}{html.escape(short_names.get(name, name))}"
            f'<span class="mfa-rin">{tag}</span></th>'
            f"<td>{'n/a' if cagr is None else f'{cagr:.2f}%'}</td>"
            f"<td>{'n/a' if alpha is None else f'{alpha:+.2f}%'}</td>"
            f"<td>{'n/a' if sharpe is None else f'{sharpe:.2f}'}</td></tr>")
    return '<div class="mfa-rs">' + _table("Rating summary", head, body) + "</div>"


# ---------------------------------------------------------------------------
# Building blocks for tables
# ---------------------------------------------------------------------------

def _swatch(name: str, colors: dict[str, str], bench_name: str) -> str:
    color = BENCH_SWATCH if name == bench_name else colors.get(name, BENCH_SWATCH)
    return f'<span class="mfa-swatch" style="background:{color}" aria-hidden="true"></span>'


def _header_label(name: str, bench_name: str, short_names: dict[str, str]) -> str:
    label = html.escape(short_names.get(name, name))
    return label + (' <span class="mfa-na">(benchmark)</span>' if name == bench_name else "")


def _cell(text: str, best: bool, dim: bool = False) -> str:
    classes = ["mfa-dim"] if dim else []
    content = html.escape(text)
    if best:
        classes.append("mfa-best")
        content = f'<span class="mfa-sr">Best: </span>{content}'
    if text in ("n/a", "—"):
        classes.append("mfa-na")
    cls = f' class="{" ".join(classes)}"' if classes else ""
    return f"<td{cls}>{content}</td>"


def _dimmed(name: str, focus: Optional[str], bench_name: str) -> bool:
    """With a spotlight on, every other fund steps back; the benchmark stays as the yardstick."""
    return bool(focus) and name != focus and name != bench_name


def _head_cls(name: str, focus: Optional[str], bench_name: str) -> str:
    if focus and name == focus:
        return ' class="mfa-lit"'
    return ' class="mfa-dim"' if _dimmed(name, focus, bench_name) else ""


def _best_index(values: pd.Series, rule: str) -> list:
    """Labels holding the best value (needs at least two values to compete)."""
    values = pd.to_numeric(values, errors="coerce").dropna()
    if len(values) < 2:
        return []
    target = values.max() if rule == "max" else values.min()
    return list(values[values == target].index)


def _table(caption: str, head_cells: list[str], body_rows: list[str]) -> str:
    return (
        f'<div class="mfa-wrap"><table class="mfa-table"><caption>{html.escape(caption)}</caption>'
        f'<thead><tr>{"".join(head_cells)}</tr></thead><tbody>{"".join(body_rows)}</tbody></table></div>'
    )


# ---------------------------------------------------------------------------
# Tables
# ---------------------------------------------------------------------------

def metrics_table_html(
    table: pd.DataFrame, best: dict[str, list[str]], colors: dict[str, str], bench_name: str, short_names: dict[str, str],
    focus: Optional[str] = None,
) -> str:
    """Full metrics table: grouped rows, a hover definition on each metric name, best fund value starred."""
    cols = list(table.columns)
    head = ['<th scope="col">Metric</th>'] + [
        f'<th scope="col" title="{html.escape(c)}"{_head_cls(c, focus, bench_name)}>'
        f'{_swatch(c, colors, bench_name)}{_header_label(c, bench_name, short_names)}</th>'
        for c in cols
    ]
    body = []
    for group, rows in METRIC_GROUPS:
        body.append(f'<tr class="mfa-group"><th scope="colgroup" colspan="{len(cols) + 1}">{html.escape(group)}</th></tr>')
        for row in rows:
            tip = html.escape(METRIC_TIPS.get(row, ""))
            cells = [f'<th scope="row"><span class="mfa-term" title="{tip}">{html.escape(row)}</span></th>']
            cells += [_cell(num(table.loc[row, c]) if not _missing(table.loc[row, c]) else "n/a",
                            c in best.get(row, []), _dimmed(c, focus, bench_name))
                      for c in cols]
            body.append("<tr>" + "".join(cells) + "</tr>")
    return _table("Key metrics for each fund and the benchmark", head, body)


def entity_table_html(
    df: pd.DataFrame,
    colors: dict[str, str],
    bench_name: str,
    short_names: dict[str, str],
    formats: dict[str, Callable[[object], str]],
    best_rules: dict[str, str],
    caption: str,
    first_header: str = "Fund",
    focus: Optional[str] = None,
) -> str:
    """One row per fund (index = full scheme name), one column per measure; best fund per column starred."""
    head = [f'<th scope="col">{html.escape(first_header)}</th>'] + [f'<th scope="col">{html.escape(c)}</th>' for c in df.columns]
    ranked = [i for i in df.index if i != bench_name]
    best = {c: _best_index(df.loc[ranked, c], rule) for c, rule in best_rules.items() if c in df.columns}
    body = []
    for name in df.index:
        dim = _dimmed(name, focus, bench_name)
        cls = ' class="mfa-dim"' if dim else ""
        cells = [f'<th scope="row"{cls}>{_swatch(name, colors, bench_name)}{_header_label(name, bench_name, short_names)}</th>']
        for c in df.columns:
            fmt = formats.get(c, num)
            cells.append(_cell(fmt(df.loc[name, c]), name in best.get(c, []), dim))
        body.append("<tr>" + "".join(cells) + "</tr>")
    return _table(caption, head, body)


def year_table_html(
    cal: pd.DataFrame, colors: dict[str, str], bench_name: str, short_names: dict[str, str], ytd_year: Optional[int],
    focus: Optional[str] = None,
) -> str:
    """Calendar-year returns: one row per year (newest first); each year's best fund is starred."""
    cols = list(cal.columns)
    funds = [c for c in cols if c != bench_name]
    head = ['<th scope="col">Year</th>'] + [
        f'<th scope="col"{_head_cls(c, focus, bench_name)}>{_swatch(c, colors, bench_name)}'
        f'{_header_label(c, bench_name, short_names)}</th>' for c in cols
    ]
    body = []
    for year in sorted(cal.index, reverse=True):
        best = _best_index(cal.loc[year, funds], "max")
        label = f"{year} (YTD)" if year == ytd_year else str(year)
        cells = [f'<th scope="row">{label}</th>'] + [_cell(pct(cal.loc[year, c]), c in best, _dimmed(c, focus, bench_name))
                                                     for c in cols]
        body.append("<tr>" + "".join(cells) + "</tr>")
    return _table("Calendar-year return of each fund and the benchmark", head, body)


def fund_list_html(rows: Sequence[tuple[str, str, str, pd.Timestamp]], colors: dict[str, str], bench_name: str,
                   short_names: dict[str, str], focus: Optional[str] = None) -> str:
    """Compact one-line description per fund: name · fund house · category · first NAV date."""
    items = []
    for name, house, category, inception in rows:
        role = " (benchmark)" if name == bench_name else ""
        cls = ' class="mfa-dim"' if _dimmed(name, focus, bench_name) else ""
        items.append(
            f"<li{cls}>{_swatch(name, colors, bench_name)}<b>{html.escape(short_names.get(name, name))}</b>{role}"
            f" · {html.escape(house)} · {html.escape(category)} · NAV since {inception:%b %Y}</li>"
        )
    return f'<ul class="mfa-funds">{"".join(items)}</ul>'


def volatility_peak_note(vols: dict[str, pd.Series], short_names: dict[str, str]) -> str:
    """Caption naming the highest 1-year volatility reading in the window shown."""
    best_name, best_date, best_val = None, None, -1.0
    for name, series in vols.items():
        if series.empty:
            continue
        if float(series.max()) > best_val:
            best_name, best_date, best_val = name, series.idxmax(), float(series.max())
    if best_name is None:
        return ""
    return (f"Highest reading in this window: {best_val * 100:.1f}% for "
            f"{short_names.get(best_name, best_name)} on {best_date:%d %b %Y}.")


# ---------------------------------------------------------------------------
# Client fit
# ---------------------------------------------------------------------------

GOAL_PHRASE = {  # "For a moderate investor <phrase> over 10 years"
    "Wealth creation": "building wealth", "Retirement": "saving for retirement",
    "Child's education": "saving for a child's education", "Buying a home": "saving to buy a home",
    "Tax saving (80C)": "saving tax under section 80C",
}


def _category_words(category: str) -> str:
    """'Flexi cap' -> 'flexi cap'; 'ELSS (tax saver)' -> 'ELSS'."""
    label = category.split(" (")[0]
    return label if label.isupper() else label.lower()


def _share(x: float) -> str:
    return f"{x * 100:.0f}%"


def plan_sentence(plan, picks: list[tuple[str, str]]) -> str:
    """Serif line: who the plan is for, the split, and the top pick per category.

    `plan` is an advisor.Plan; `picks` is [(category, fund name)] in plan order.
    """
    span = f"{plan.years} year{'s' if plan.years != 1 else ''}"
    who = (f"For an emergency fund kept for {span}" if plan.goal == "Emergency fund" else
           f"For a {plan.risk.lower()} investor {GOAL_PHRASE.get(plan.goal, plan.goal.lower())} over {span}")
    if plan.growth <= 0:
        split = "100% in stability (debt) funds"
    elif plan.growth >= 1:
        split = "100% in growth funds"
    else:
        split = f"{_share(plan.growth)} in growth funds, {_share(1 - plan.growth)} in stability (debt) funds"
    text = f"{html.escape(who)}: {split}."
    named = [f"{html.escape(short_name(f, 60))} ({html.escape(_category_words(c))})" for c, f in picks if f]
    if named:
        text += (" Top pick: " if len(named) == 1 else " Top picks: ") + (
            named[0] if len(named) == 1 else ", ".join(named[:-1]) + " and " + named[-1]) + "."
    return f'<p class="mfa-lead">{text}</p>'


def profile_box_html(plan) -> str:
    """The client profile and allocation, in the place the rating box takes on the Summary."""
    stated = (f'<div class="b">Stated appetite: {html.escape(plan.stated_risk.lower())}; '
              f'adjusted for the horizon and goal</div>' if plan.stated_risk != plan.risk else "")
    bar = (f'<div class="mfa-alloc" role="img" aria-label="{_share(plan.growth)} growth, {_share(1 - plan.growth)} stability">'
           f'<span class="g" style="flex:{plan.growth:.3f}"></span><span class="s" style="flex:{1 - plan.growth:.3f}"></span></div>')
    legend = (f'<div class="mfa-alloc-key"><span><i class="g"></i>Growth (equity &amp; hybrid) <b>{_share(plan.growth)}</b></span>'
              f'<span><i class="s"></i>Stability (debt) <b>{_share(1 - plan.growth)}</b></span></div>')
    return (f'<div class="mfa-profile"><div class="r">{html.escape(plan.risk.upper())}</div>'
            f'<div class="f">{html.escape(plan.goal)} · {plan.years} year{"s" if plan.years != 1 else ""}</div>'
            f'{stated}{bar}{legend}</div>')


def _rupees(v: float) -> str:
    return inr(v) if v else "—"


def money_plan_html(rows: list[tuple[str, str, float, int, int]], monthly: float, lumpsum: float,
                    notes: list[str]) -> str:
    """Where the money goes: one row per (category, fund, share, monthly SIP, lump sum), with totals.

    Columns for an amount the client didn't enter are left out.
    """
    parts = []
    if monthly > 0:
        parts.append(f"{inr(monthly)} a month")
    if lumpsum > 0:
        parts.append(f"{inr(lumpsum)} now")
    head = ['<th scope="col">Fund</th>', '<th scope="col">Share</th>']
    if monthly > 0:
        head.append('<th scope="col">Monthly SIP</th>')
    if lumpsum > 0:
        head.append('<th scope="col">Lump sum</th>')
    body = []
    for category, fund, share, sip, lump in rows:
        name = html.escape(short_name(fund, 46)) if fund else '<span class="mfa-na">No fund qualified</span>'
        cells = [f'<th scope="row">{name}<span class="mfa-cat">{html.escape(category)}</span></th>',
                 f"<td>{_share(share)}</td>"]
        if monthly > 0:
            cells.append(f"<td>{_rupees(sip)}</td>")
        if lumpsum > 0:
            cells.append(f"<td>{_rupees(lump)}</td>")
        body.append("<tr>" + "".join(cells) + "</tr>")
    total = ['<th scope="row"><b>Total</b></th>', "<td><b>100%</b></td>"]
    if monthly > 0:
        total.append(f"<td><b>{inr(sum(r[3] for r in rows))}</b></td>")
    if lumpsum > 0:
        total.append(f"<td><b>{inr(sum(r[4] for r in rows))}</b></td>")
    body.append('<tr class="mfa-total">' + "".join(total) + "</tr>")
    note_html = ('<ul class="mfa-notes">' + "".join(f"<li>{html.escape(n)}</li>" for n in notes) + "</ul>"
                 if notes else "")
    return (f'<div class="mfa-lb mfa-sleeve mfa-money"><h2 class="mfa-h">Where the money goes</h2>'
            f'<p class="mfa-sub">{" and ".join(parts)}, split by the allocation into the top pick of each category. '
            f'Amounts are rounded to Rs 100.</p>'
            f'{_table("Amount to invest in each fund", head, body)}{note_html}</div>')


def plan_notes_html(plan, weights: tuple[float, float, float]) -> str:
    """Why the plan looks the way it does: caps applied and how funds are scored."""
    w_c, w_s, w_f = (f"{w * 100:.0f}%" for w in weights)
    items = list(plan.notes) + [
        f"Fit score (0 to 100) ranks each fund within its category on CAGR ({w_c}), Sharpe ({w_s}) and worst "
        f"fall ({w_f}). The weights follow the {plan.risk.lower()} profile."]
    return '<ul class="mfa-notes">' + "".join(f"<li>{html.escape(n)}</li>" for n in items) + "</ul>"


def sleeve_html(category: str, weight: float, why: str, ranked: pd.DataFrame, qualified: int, lookback: int,
                in_comparison: set[str], top: int = 3) -> str:
    """One category of the plan: its share, why it's there, and the best-fitting funds."""
    head = f'<h2 class="mfa-h">{html.escape(category)} <span class="mfa-w">{_share(weight)} of the portfolio</span></h2>'
    if ranked.empty:
        return (f'<div class="mfa-lb mfa-sleeve">{head}<p class="mfa-sub">{html.escape(why)}</p>'
                f'<p class="mfa-sub">No fund in this category has {lookback} years of NAV history to judge.</p></div>')
    cells = ['<th scope="col">#</th>', '<th scope="col">Fund</th>', '<th scope="col">Fit</th>',
             '<th scope="col">CAGR</th>', '<th scope="col">Sharpe</th>', '<th scope="col">Worst fall</th>']
    body = []
    for i, row in ranked.head(top).iterrows():
        name = row["Fund"]
        tags = ""
        if i == 0:
            tags += ' <span class="mfa-tag" style="--rc:#e9e4da;--rt:rgba(233,228,218,.12)">TOP PICK</span>'
        if name in in_comparison:
            tags += ' <span class="mfa-tag" style="--rc:#c9ccd1;--rt:rgba(142,147,154,.14)">IN COMPARISON</span>'
        body.append(
            f'<tr><td class="mfa-rank">{i + 1}</td>'
            f'<th scope="row">{html.escape(short_name(name, 46))}{tags}</th>'
            f'<td class="{"mfa-best" if i == 0 else ""}">{row["Fit"]:.0f}</td>'
            f'<td>{pct(row["CAGR"])}</td><td>{num(row["Sharpe"])}</td><td>{pct(row["Worst fall"], 1)}</td></tr>')
    table = _table(f"{category}: best-fitting funds", cells, body)
    return (f'<div class="mfa-lb mfa-sleeve">{head}<p class="mfa-sub">{html.escape(why)}</p>'
            f'<p class="mfa-sub">Top {min(top, len(ranked))} of {qualified} funds, judged on the last {lookback} years '
            f'of NAVs.</p>{table}</div>')


def leaders_sentence(category: str, leaders: dict[int, str]) -> str:
    """One serif line naming each period's top fund, longest period first."""
    parts = [(yrs, short_name(name, 60)) for yrs, name in sorted(leaders.items(), reverse=True) if name]
    if not parts:
        return ""
    first = f"{html.escape(parts[0][1])} leads {category.lower()} over {parts[0][0]} years"
    rest = [f"{html.escape(n)} over {y}" for y, n in parts[1:]]
    if len(rest) == 1:
        first += ", " + rest[0]
    elif rest:
        first += ", " + ", ".join(rest[:-1]) + " and " + rest[-1]
    return f'<p class="mfa-lead">{first}.</p>'


def leaderboard_html(top: pd.DataFrame, title: str, qualified: int, years: int, in_comparison: set[str]) -> str:
    """One ranked list (top N by CAGR) in research-note style; funds already being compared are marked."""
    if top.empty:
        return (f'<h2 class="mfa-h">{html.escape(title)}</h2>'
                f'<p class="mfa-sub">No fund in this category has {years} years of NAV history yet.</p>')
    head = ['<th scope="col">#</th>', '<th scope="col">Fund</th>', '<th scope="col">CAGR</th>',
            '<th scope="col">Sharpe</th>', '<th scope="col">Worst fall</th>']
    body = []
    for i, row in top.iterrows():
        name = row["Fund"]
        mark = ' <span class="mfa-tag" style="--rc:#d6b25e;--rt:rgba(214,178,94,.14)">IN COMPARISON</span>' \
            if name in in_comparison else ""
        body.append(
            f'<tr><td class="mfa-rank">{i + 1}</td>'
            f'<th scope="row">{html.escape(short_name(name, 46))}{mark}</th>'
            f'<td class="{"mfa-best" if i == 0 else ""}">{pct(row["CAGR"])}</td>'
            f'<td>{num(row["Sharpe"])}</td><td>{pct(row["Worst fall"], 1)}</td></tr>')
    table = _table(f"{title}: top funds by CAGR", head, body)
    return (f'<div class="mfa-lb"><h2 class="mfa-h">{html.escape(title)}</h2>'
            f'<p class="mfa-sub">Top {len(top)} of {qualified} funds with {years}+ years of history</p>{table}</div>')


# ---------------------------------------------------------------------------
# Fund deep-dive: year-by-year performance and portfolio holdings
# ---------------------------------------------------------------------------

def _gap(fund: Optional[float], bench: Optional[float]) -> str:
    """Fund minus benchmark in percentage points: '+2.31 pts'."""
    if _missing(fund) or _missing(bench):
        return "—"
    return f"{(float(fund) - float(bench)) * 100:+.2f} pts"


def trailing_table_html(fund_rows: pd.DataFrame, bench_rows: pd.DataFrame, color: str) -> str:
    """Year-by-year table (newest year first): each 12 months' return, fund vs benchmark, and the CAGR from
    the start of that year to today. Rows come from metrics.trailing_years."""
    swatch = f'<span class="mfa-swatch" style="background:{color}" aria-hidden="true"></span>'
    bench_sw = f'<span class="mfa-swatch" style="background:{BENCH_SWATCH}" aria-hidden="true"></span>'
    head = (
        '<tr><th scope="col" rowspan="2">12 months</th>'
        '<th scope="colgroup" colspan="3" class="mfa-cg">Return in those 12 months</th>'
        '<th scope="colgroup" colspan="2" class="mfa-cg">CAGR from then to today</th></tr>'
        f'<tr><th scope="col">{swatch}Fund</th><th scope="col">{bench_sw}Benchmark</th><th scope="col">Fund ahead by</th>'
        f'<th scope="col">{swatch}Fund</th><th scope="col">{bench_sw}Benchmark</th></tr>'
    )
    body = []
    for k, row in fund_rows.iterrows():
        b = bench_rows.loc[k] if k in bench_rows.index else None
        b_ret, b_cagr = (None, None) if b is None else (b["Return"], b["CAGR"])
        label = f'{row["From"]:%b %Y} – {row["To"]:%b %Y}'
        body.append(
            f'<tr><th scope="row">{label}<span class="mfa-cat">Year {k}</span></th>'
            + _cell(pct(row["Return"]), False) + _cell(pct(b_ret), False) + _cell(_gap(row["Return"], b_ret), False)
            + _cell(pct(row["CAGR"]), False) + _cell(pct(b_cagr), False) + "</tr>")
    return (f'<div class="mfa-wrap mfa-yy"><table class="mfa-table"><caption>Year-by-year return of the fund and the '
            f'benchmark</caption><thead>{head}</thead><tbody>{"".join(body)}</tbody></table></div>')


def portfolio_box_html(fund_size_cr: Optional[float], as_of: Optional[pd.Timestamp], count: int,
                       top10: float, mix: dict[str, float], biggest: tuple[str, float], group_word: str) -> str:
    """Key data for a fund's portfolio, in the same style as the Summary's key data box."""
    rows = [
        ("Portfolio as of", f"{as_of:%d %b %Y}" if as_of is not None else "n/a"),
        ("Fund size", inr(fund_size_cr) + " cr" if not _missing(fund_size_cr) else "n/a"),
        ("Holdings", f"{count}"),
        (f"Biggest {group_word}", f"{biggest[0]} ({biggest[1]:.1f}%)"),
        ("Top 10 holdings", f"{top10:.1f}% of the fund"),
    ] + [(f"In {k.lower()}", f"{v:.1f}%") for k, v in mix.items()]
    body = "".join(f"<tr><td>{html.escape(k)}</td><td>{html.escape(v)}</td></tr>" for k, v in rows)
    return f'<table class="mfa-kd"><caption>Portfolio</caption>{body}</table>'


def _small_pct(value: Optional[float], decimals: int) -> str:
    """A % already in percent units: 7.4912 -> '7.49%'; tiny non-zero values -> '<0.01%' (or '-<0.01%')."""
    if _missing(value):
        return "—"
    v = float(value)
    floor = 10 ** -decimals
    if v != 0 and abs(v) < floor / 2:
        return ("-" if v < 0 else "") + f"<{floor:.{decimals}f}%"
    return f"{v:.{decimals}f}%"


def holdings_table_html(rows: pd.DataFrame, caption: str, share_col: Optional[str] = None,
                        share_label: str = "") -> str:
    """Holdings with their weight in the fund (and, optionally, their share of a sector). When the rows mix
    instrument types (bills and bonds, Indian and foreign shares), the type is shown under each name that
    isn't a plain Indian share."""
    mixed = rows["Instrument"].nunique() > 1
    head = ['<th scope="col">Holding</th>', '<th scope="col">% of fund</th>']
    if share_col:
        head.append(f'<th scope="col">{html.escape(share_label)}</th>')
    body = []
    for _, r in rows.iterrows():
        show = mixed and r["Instrument"] != "Equity"
        sub = f'<span class="mfa-cat">{html.escape(r["Instrument"])}</span>' if show else ""
        cells = f'<th scope="row">{html.escape(r["Holding"])}{sub}</th>' + _cell(_small_pct(r["Weight (%)"], 2), False)
        if share_col:
            cells += _cell(_small_pct(r[share_col], 1), False)
        body.append(f"<tr>{cells}</tr>")
    return f'<div class="mfa-hold">{_table(caption, head, body)}</div>'


def deep_dive_sentence(fund_short: str, years: int, fund_cagr: Optional[float], bench_cagr: Optional[float],
                       final_value: Optional[float]) -> str:
    """One serif line: the fund's yearly return over the chosen years against the benchmark, and what
    Rs 10,000 became."""
    span = "the last year" if years == 1 else f"the last {years} years"
    rate = "returned" if years == 1 else "grew at"
    per = "" if years == 1 else " a year"
    text = f"Over {span}, {html.escape(fund_short)} {rate} {pct(fund_cagr)}{per}"
    if not _missing(bench_cagr):
        text += f" against {pct(bench_cagr)} for the benchmark"
    if not _missing(final_value):
        text += f"; Rs 10,000 became {inr(final_value)}"
    return f'<p class="mfa-lead">{text}.</p>'


# ---------------------------------------------------------------------------
# Fund facts and portfolio overlap
# ---------------------------------------------------------------------------

def _kd_rows(rows: list[tuple[str, str]], wide: Sequence[str] = ()) -> str:
    """Key-data rows. Labels in `wide` get the value on its own line (for long text such as an exit load).
    Values may contain <br> line breaks; everything else is escaped."""
    out = []
    for label, value in rows:
        text = "<br>".join(html.escape(v) for v in value.split("\n"))
        if label in wide:
            out.append(f'<tr class="mfa-long"><td colspan="2"><span>{html.escape(label)}</span>{text}</td></tr>')
        else:
            out.append(f"<tr><td>{html.escape(label)}</td><td>{text}</td></tr>")
    return "".join(out)


def facts_html(facts) -> list[str]:
    """Fund facts as three key-data tables: about the fund, who manages it, and its costs and rules."""
    about = [
        ("Fund house", facts.fund_house or "n/a"),
        ("Category", facts.category or "n/a"),
        ("Official benchmark", facts.benchmark or "n/a"),
        (f"{facts.plan} plan since", f"{facts.plan_since:%b %Y}" if facts.plan_since is not None else "n/a"),
        ("Portfolio turnover", f"{facts.turnover:.0f}% a year" if facts.turnover is not None else "n/a"),
    ]
    managers = [(name, f"since {since:%b %Y}" if since is not None else "") for name, since in facts.managers]
    costs = [
        (f"Expense ratio ({facts.plan})", f"{facts.expense_ratio:.2f}% a year" if facts.expense_ratio is not None
         else "n/a"),
        ("Exit load", facts.exit_load),
        ("Lock-in", facts.lock_in or "None"),
        ("Minimum SIP", inr(facts.min_sip) if facts.min_sip is not None else "n/a"),
        ("Minimum lump sum", inr(facts.min_lumpsum) if facts.min_lumpsum is not None else "n/a"),
    ]
    who = "Fund managers" if len(managers) > 1 else "Fund manager"
    return [
        f'<table class="mfa-kd"><caption>About the fund</caption>{_kd_rows(about)}</table>',
        f'<table class="mfa-kd"><caption>{who}</caption>{_kd_rows(managers or [("Not listed", "")])}</table>',
        f'<table class="mfa-kd"><caption>Costs and rules</caption>{_kd_rows(costs, wide=("Exit load",))}</table>',
    ]


def overlap_sentence(a: str, b: str, pct_value: float, common: int, level: str) -> str:
    """One serif line naming the pair, their overlap and how to read it."""
    reading = {"LOW": "they add real diversification to each other",
               "MODERATE": "a fair part of the money sits in the same stocks",
               "HIGH": "holding both is close to holding one fund twice"}[level]
    stocks = f"{common} stock{'s' if common != 1 else ''} in common"
    return (f'<p class="mfa-lead">{html.escape(a)} and {html.escape(b)} overlap {pct_value:.1f}% '
            f'({stocks}): {reading}.</p>')


def overlap_box_html(pct_value: float, level: str, common: int, counts: dict[str, int],
                     dates: dict[str, Optional[pd.Timestamp]]) -> str:
    """Key data for one pair: overlap %, its reading, and how many stocks each fund holds."""
    rows = [("Overlap", f"{pct_value:.1f}%"), ("Reading", level.capitalize()), ("Stocks in common", str(common))]
    rows += [(f"Stocks in {name}", str(n)) for name, n in counts.items()]
    when = {d for d in dates.values() if d is not None}
    if len(when) == 1:
        rows.append(("Portfolios as of", f"{when.pop():%d %b %Y}"))
    else:
        rows += [(f"{name} portfolio as of", f"{d:%d %b %Y}" if d is not None else "n/a") for name, d in dates.items()]
    return f'<table class="mfa-kd"><caption>Overlap</caption>{_kd_rows(rows)}</table>'


def common_stocks_html(common: pd.DataFrame, a: str, b: str, color_a: str, color_b: str) -> str:
    """Stocks both funds hold: each fund's weight and the overlapping part (the smaller of the two)."""
    sw = lambda c: f'<span class="mfa-swatch" style="background:{c}" aria-hidden="true"></span>'  # noqa: E731
    head = ['<th scope="col">Stock</th>', f'<th scope="col">{sw(color_a)}{html.escape(a)}</th>',
            f'<th scope="col">{sw(color_b)}{html.escape(b)}</th>', '<th scope="col">Common</th>']
    body = [f'<tr><th scope="row">{html.escape(r["Holding"])}</th>' + _cell(_small_pct(r["A (%)"], 2), False)
            + _cell(_small_pct(r["B (%)"], 2), False) + _cell(_small_pct(r["Common (%)"], 2), False) + "</tr>"
            for _, r in common.iterrows()]
    return f'<div class="mfa-hold mfa-ov">{_table(f"Stocks held by both {a} and {b}", head, body)}</div>'


def overlap_matrix_html(matrix: pd.DataFrame, colors: dict[str, str], short_names: dict[str, str]) -> str:
    """Overlap % of every pair of funds (rows and columns are funds)."""
    names = list(matrix.index)
    head = ['<th scope="col">Fund</th>'] + [f'<th scope="col">{_swatch(n, colors, "")}{html.escape(short_names[n])}</th>'
                                            for n in names]
    body = []
    for r in names:
        cells = "".join(_cell("—" if r == c or pd.isna(matrix.loc[r, c]) else f"{matrix.loc[r, c]:.1f}%", False)
                        for c in names)
        body.append(f'<tr><th scope="row">{_swatch(r, colors, "")}{html.escape(short_names[r])}</th>{cells}</tr>')
    return f'<div class="mfa-hold mfa-ov">{_table("Overlap of every pair of funds", head, body)}</div>'


def only_stocks_html(rows: pd.DataFrame, fund: str, color: str) -> str:
    """Stocks only this fund of the pair holds, with their weight in it."""
    sw = f'<span class="mfa-swatch" style="background:{color}" aria-hidden="true"></span>'
    head_html = f'<h2 class="mfa-h">{sw}Only in {html.escape(fund)}</h2>'
    if rows.empty:
        return head_html + '<p class="mfa-sub">Every stock it holds is also in the other fund.</p>'
    n = len(rows)
    sub = f'{n} stock{"s" if n != 1 else ""}, {rows["Weight (%)"].sum():.1f}% of the fund'
    head = ['<th scope="col">Stock</th>', '<th scope="col">% of fund</th>']
    body = [f'<tr><th scope="row">{html.escape(r["Holding"])}</th>{_cell(_small_pct(r["Weight (%)"], 2), False)}</tr>'
            for _, r in rows.iterrows()]
    return (f'<div class="mfa-hold mfa-scroll">{head_html}<p class="mfa-sub">{sub}</p>'
            f'{_table(f"Stocks only {fund} holds", head, body)}</div>')


# ---------------------------------------------------------------------------
# Nifty 50 stocks: which funds hold each one
# ---------------------------------------------------------------------------

def nifty_sentence(summary: pd.DataFrame, n_funds: int) -> str:
    """The most and least widely held Nifty 50 stocks, in one serif line."""
    if summary.empty:
        return ""
    top, low = summary.iloc[0], summary.iloc[-1]
    return (f'<p class="mfa-lead">{html.escape(top["Stock"])} is in {top["Funds"]} of {n_funds} equity funds, '
            f'the most of any Nifty 50 stock; {html.escape(low["Stock"])} is in the fewest ({low["Funds"]}).</p>')


def stock_heading_html(stock: pd.Series) -> str:
    """The picked stock's name, with its NSE symbol and sector underneath."""
    return (f'<h2 class="mfa-stock">{html.escape(stock["Stock"])}</h2>'
            f'<p class="mfa-sub" style="margin:4px 0 0">NSE: {html.escape(stock["Symbol"])} · '
            f'{html.escape(stock["Sector"])}</p>')


def stock_box_html(stock: pd.Series, holders: pd.DataFrame, n_funds: int,
                   yours: Optional[tuple[int, int]] = None) -> str:
    """Key data for one stock: how many funds hold it, its usual weight and its biggest holder.
    `yours` is (your compared funds that hold it, your compared funds in the scan)."""
    held = len(holders)
    rows = [("Funds that hold it", f"{held} of {n_funds}"), ("Share of funds", f"{held / max(n_funds, 1) * 100:.0f}%")]
    if held:
        top = holders.iloc[0]
        rows += [("Average weight where held", f"{holders['Weight (%)'].mean():.2f}%"),
                 ("Median weight where held", f"{holders['Weight (%)'].median():.2f}%"),
                 ("Biggest holder", f"{short_name(top['Fund'], 60)}, {top['Weight (%)']:.2f}% of the fund")]
    if yours is not None and yours[1]:
        rows.append(("Your funds holding it", f"{yours[0]} of {yours[1]}"))
    return f'<table class="mfa-kd"><caption>Who holds it</caption>{_kd_rows(rows, wide=("Biggest holder",))}</table>'


def category_split_html(split: pd.DataFrame) -> str:
    """For one stock: how many funds in each category hold it."""
    head = ['<th scope="col">Category</th>', '<th scope="col">Hold it</th>', '<th scope="col">Funds</th>',
            '<th scope="col">Share</th>']
    body = []
    for _, r in split.iterrows():
        share = f"{r['Share (%)']:.0f}%"
        body.append(f'<tr><th scope="row">{html.escape(r["Category"])}</th>{_cell(str(r["Hold it"]), False)}'
                    f'{_cell(str(r["Funds"]), False)}{_cell(share, False)}</tr>')
    return (f'<div class="mfa-split"><h2 class="mfa-h" style="font-size:1.02rem;margin:18px 0 0">By category</h2>'
            f'{_table("Funds holding this stock, by category", head, body)}</div>')


def fund_check_html(fund: str, scheme_code: Optional[int], holders: pd.DataFrame, stock: str, n_funds: int) -> str:
    """Whether one searched fund holds the picked stock, and how much.

    `scheme_code` is None when the typed name isn't one of the scanned funds.
    """
    name, what = html.escape(short_name(fund, 70)), html.escape(stock)
    if scheme_code is None:
        return (f'<div class="mfa-check" style="--rc:{MUTED}"><span class="v">NOT IN THE SCAN</span>'
                f'<b>{name}</b> isn\'t one of the {n_funds} funds scanned. The scan covers actively managed equity '
                'funds (Direct plan, Growth option) in the six equity categories; index funds, ETFs, debt and hybrid '
                'funds are left out. Check the spelling, or pick a name from the list.</div>')
    match = holders.index[holders["scheme_code"].astype(int) == int(scheme_code)]
    if len(match) == 0:
        return (f'<div class="mfa-check" style="--rc:#e5737f"><span class="v">DOESN\'T HOLD IT</span>'
                f'<b>{name}</b> has no {what} in its latest portfolio.</div>')
    rank = int(match[0])
    weight = holders.loc[rank, "Weight (%)"]
    return (f'<div class="mfa-check" style="--rc:#5fc394"><span class="v">HOLDS IT</span>'
            f'<b>{name}</b> has <b>{weight:.2f}%</b> of the fund in {what}: number {rank + 1} of {len(holders)} '
            'holders by weight.</div>')


def stock_holders_html(holders: pd.DataFrame, stock: str, in_comparison: set[int]) -> str:
    """Every fund holding one stock, biggest weight first; funds being compared are marked."""
    if holders.empty:
        return f'<p class="mfa-sub">None of the scanned funds holds {html.escape(stock)}.</p>'
    head = ['<th scope="col">#</th>', '<th scope="col">Fund</th>', '<th scope="col">% of fund</th>']
    body = []
    for i, r in holders.iterrows():
        mark = (' <span class="mfa-tag" style="--rc:#d6b25e;--rt:rgba(214,178,94,.14)">IN COMPARISON</span>'
                if int(r["scheme_code"]) in in_comparison else "")
        body.append(f'<tr><td class="mfa-rank">{i + 1}</td>'
                    f'<th scope="row">{html.escape(short_name(r["Fund"], 56))}{mark}'
                    f'<span class="mfa-cat">{html.escape(r["Category"])}</span></th>'
                    f'{_cell(_small_pct(r["Weight (%)"], 2), False)}</tr>')
    return (f'<div class="mfa-lb mfa-scroll"><h2 class="mfa-h">Funds that hold it</h2>'
            f'<p class="mfa-sub">Biggest weight first</p>{_table(f"Funds holding {stock}", head, body)}</div>')


# ---------------------------------------------------------------------------
# Nifty 50 stocks: what funds bought and sold last month
# ---------------------------------------------------------------------------

def signed_cr(value: Optional[float]) -> str:
    """Rs crore with a sign: 1240.4 -> '+Rs 1,240 cr', -3.46 -> '-Rs 3.5 cr'; missing -> '—'."""
    if _missing(value):
        return "—"
    v = float(value)
    sign = "+" if v > 0 else "-" if v < 0 else ""
    body = f"Rs {abs(v):.1f}" if abs(v) < 10 else inr(abs(v))
    return f"{sign}{body} cr"


def month_pair(before: pd.Timestamp, after: pd.Timestamp) -> str:
    """'October and November 2026', or 'December 2026 and January 2027' across a year end."""
    first = f"{before:%B}" if before.year == after.year else f"{before:%B %Y}"
    return f"{first} and {after:%B %Y}"


def moves_sentence(table: pd.DataFrame, n_funds: int, before: pd.Timestamp, after: pd.Timestamp) -> str:
    """One serif line: the net money funds put into Nifty 50 stocks, and the most bought and most sold stock."""
    priced = table.dropna(subset=["Net (cr)"])
    if priced.empty:
        return ""
    net = float(priced["Net (cr)"].sum())
    way = "put a net" if net >= 0 else "took a net"
    into = "into" if net >= 0 else "out of"
    text = (f"Between their {month_pair(before, after)} portfolios, {n_funds} equity funds {way} "
            f"{signed_cr(abs(net))[1:] if net else 'Rs 0 cr'} {into} Nifty 50 stocks.")
    top, low = priced.iloc[0], priced.iloc[-1]
    parts = []
    if top["Net (cr)"] > 0:
        parts.append(f"bought {html.escape(top['Stock'])} the most ({signed_cr(top['Net (cr)'])}, "
                     f"{top['Buying']} funds buying)")
    if low["Net (cr)"] < 0:
        parts.append(f"sold {html.escape(low['Stock'])} the most ({signed_cr(low['Net (cr)'])}, "
                     f"{low['Selling']} funds selling)")
    if parts:
        text += " They " + " and ".join(parts) + "."
    return f'<p class="mfa-lead">{text}</p>'


def moves_box_html(row: pd.Series, after: pd.Timestamp) -> str:
    """Key data for one stock's month: net money in or out, and how many funds bought, sold or held."""
    new, out = int(row["New"]), int(row["Sold out"])
    rows = [("Net bought by funds", signed_cr(row["Net (cr)"])),
            ("Funds buying", f"{row['Buying']}" + (f" ({new} new)" if new else "")),
            ("Funds selling", f"{row['Selling']}" + (f" ({out} sold out)" if out else "")),
            ("Funds holding steady", f"{row['Held']}")]
    return f'<table class="mfa-kd"><caption>{after:%B} moves</caption>{_kd_rows(rows)}</table>'


def moves_price_html(row: pd.Series, split: Optional[float]) -> str:
    """Key data for one stock's month: its price change, any split or bonus, and the funds' total shares."""
    def signed_pct(v: Optional[float]) -> str:
        return "—" if _missing(v) else f"{float(v) * 100:+.1f}%"
    rows = [("Price change", signed_pct(row["Price change"]))]
    if split:
        rows.append(("Split or bonus", f"{split:g} shares for 1, price adjusted"))
    rows += [("Shares these funds hold", signed_pct(row["Shares change"])),
             ("Funds holding it", f"{row['Holders before']} to {row['Holders after']}")]
    return f'<table class="mfa-kd"><caption>Price and shares</caption>{_kd_rows(rows)}</table>'


def trades_html(rows: pd.DataFrame, title: str, stock: str, in_comparison: set[int]) -> str:
    """Funds that bought (or sold) one stock: how their shares changed and the amount, biggest first."""
    if rows.empty:
        return f'<h2 class="mfa-h">{html.escape(title)}</h2><p class="mfa-sub">No fund.</p>'
    head = ['<th scope="col">Fund</th>', '<th scope="col">Shares</th>', '<th scope="col">Amount</th>']
    body = []
    for _, r in rows.iterrows():
        mark = (' <span class="mfa-tag" style="--rc:#d6b25e;--rt:rgba(214,178,94,.14)">IN COMPARISON</span>'
                if int(r["scheme_code"]) in in_comparison else "")
        shares = {"New": "New", "Sold out": "Sold all"}.get(r["Action"]) or f"{r['Shares change'] * 100:+.0f}%"
        body.append(f'<tr><th scope="row">{html.escape(short_name(r["Fund"], 48))}{mark}'
                    f'<span class="mfa-cat">{html.escape(r["Category"])}</span></th>'
                    f'{_cell(shares, False)}{_cell(signed_cr(r["Bought (cr)"]), False)}</tr>')
    n = len(rows)
    return (f'<div class="mfa-hold mfa-scroll"><h2 class="mfa-h">{html.escape(title)}</h2>'
            f'<p class="mfa-sub">{n} fund{"s" if n != 1 else ""}, biggest amount first</p>'
            f'{_table(f"{title}: {stock}", head, body)}</div>')


# ---------------------------------------------------------------------------
# Crash replay
# ---------------------------------------------------------------------------

def _no_date(value: object) -> bool:
    return value is None or (not isinstance(value, str) and bool(pd.isna(value)))


def day_text(value: object, missing: str = "—") -> str:
    """A date as '23 Mar 2020'; a missing date shows `missing`."""
    return missing if _no_date(value) else f"{pd.Timestamp(value):%d %b %Y}"


def duration(days: object) -> str:
    """Days -> '3 days', '7 months' or '2.4 years'; missing -> 'Not yet'."""
    if _missing(days) or days is None:
        return "Not yet"
    d = int(days)
    if d < 60:
        return f"{d} day{'s' if d != 1 else ''}"
    if d < 730:
        return f"{round(d / 30.44)} months"
    return f"{d / 365.25:.1f} years"


def _span(a: pd.Timestamp, b: pd.Timestamp) -> str:
    """'14 Jan and 23 Mar 2020' (same year) or '18 Oct 2021 and 17 Jun 2022'."""
    return f"{a:%d %b} and {b:%d %b %Y}" if a.year == b.year else f"{a:%d %b %Y} and {b:%d %b %Y}"


def crash_sentence(phrase: str, table: pd.DataFrame, bench_name: str, short_names: dict[str, str]) -> str:
    """One serif line: how far the benchmark fell and when it was back, then which of your funds fell
    the least and which was back first."""
    if bench_name in table.index:
        b = table.loc[bench_name]
        text = f"{phrase}, the benchmark fell {abs(b['Fall']) * 100:.1f}% between {_span(b['From'], b['Lowest on'])}"
        text += (f" and was back at its starting level on {day_text(b['Back on'])}." if not _no_date(b["Back on"])
                 else " and is not back at its starting level yet.")
    else:
        text = f"{phrase}: the benchmark has no NAV from then."
    funds = table.drop(index=bench_name, errors="ignore")
    name = lambda n: html.escape(short_names.get(n, n))  # noqa: E731
    if len(funds) == 1:
        n, r = funds.index[0], funds.iloc[0]
        back = f"was back on {day_text(r['Back on'])}" if not _no_date(r["Back on"]) else "is not back yet"
        text += f" {name(n)} fell {abs(r['Fall']) * 100:.1f}% and {back}."
    elif len(funds) > 1:
        least = funds["Fall"].astype(float).idxmax()
        text += f" Of your funds, {name(least)} fell the least, {abs(funds.loc[least, 'Fall']) * 100:.1f}%"
        days = pd.to_numeric(funds["Days to recover"], errors="coerce").dropna()
        if days.empty:
            text += "; none is back at its starting level yet."
        else:
            first = days.idxmin()
            when = day_text(funds.loc[first, "Back on"])
            text += (f", and was also back first, on {when}." if first == least
                     else f"; {name(first)} was back first, on {when}.")
    return f'<p class="mfa-lead">{text}</p>'


def crash_box_html(table: pd.DataFrame, bench_name: str) -> str:
    """Key data for the fall, measured on the benchmark."""
    if bench_name not in table.index:
        rows = [("Benchmark", "No NAV from then")]
    else:
        b = table.loc[bench_name]
        rows = [("Market high", day_text(b["From"])), ("Market low", day_text(b["Lowest on"])),
                ("Benchmark fell", f"{abs(b['Fall']) * 100:.1f}%"),
                ("Benchmark back on", "Not yet" if _no_date(b["Back on"]) else day_text(b["Back on"])),
                ("Time to recover", duration(b["Days to recover"]))]
    return f'<table class="mfa-kd"><caption>The fall</caption>{_kd_rows(rows)}</table>'


# ---------------------------------------------------------------------------
# Fund research: any fund, everything about it
# ---------------------------------------------------------------------------

def research_heading_html(name: str, house: str, category: str, inception: pd.Timestamp,
                          latest_nav: float, latest_date: pd.Timestamp) -> str:
    """The researched fund's name, with its fund house, category, first NAV and latest NAV underneath."""
    meta = " · ".join(html.escape(x) for x in (house, category) if x and x != "Unknown")
    return (f'<h2 class="mfa-stock">{html.escape(short_name(name, 90))}</h2>'
            f'<p class="mfa-sub" style="margin:4px 0 0">{meta} · NAV since {inception:%b %Y} · '
            f'Latest NAV Rs {latest_nav:,.2f} on {latest_date:%d %b %Y}</p>')


def crash_record_html(record: pd.DataFrame) -> str:
    """One fund through every listed market fall: its fall, the benchmark's, and when it got back."""
    if record.empty:
        return '<p class="mfa-sub">The fund started after every listed market fall.</p>'
    cols = ["Fund fell", "Benchmark fell", "Of benchmark's fall", "Back on", "Time to recover"]
    head = ['<th scope="col">Market fall</th>'] + [f'<th scope="col">{c}</th>' for c in cols]
    body = []
    for event, r in record.iterrows():
        values = [pct(r["Fall"], 1), pct(r["Benchmark fall"], 1), pct(r["Of benchmark's fall"], 0),
                  day_text(r["Back on"], missing="Not yet"), duration(r["Days to recover"])]
        body.append(f'<tr><th scope="row">{html.escape(str(event))}</th>'
                    + "".join(_cell(v, False) for v in values) + "</tr>")
    return _table("How the fund went through past market falls", head, body)


def sip_box_html(result, amount: float) -> str:
    """A monthly SIP in one fund: what went in, what it is worth and its yearly return (XIRR)."""
    first = result.transactions["NAV date"].iloc[0]
    rows = [("Monthly SIP", inr(amount)), ("First instalment", day_text(first)),
            ("Instalments", str(len(result.transactions))), ("Invested", inr(result.total_invested)),
            ("Worth now", inr(result.current_value)), ("Profit", inr(result.profit)),
            ("Yearly return (XIRR)", pct(result.xirr))]
    return f'<table class="mfa-kd"><caption>A monthly SIP</caption>{_kd_rows(rows)}</table>'

