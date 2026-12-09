"""Crash replay: how funds behaved in past market falls, worked out from their NAVs.

Finance background
------------------
Each fall has a start (the market's high just before it) and an end (the market's low, or just
after it). The dates were read off the NAV of the UTI Nifty 50 Index Fund, the app's default
benchmark. Every fund is measured from the same start:

    fall          = lowest NAV between the start and the end / NAV at the start - 1
    back on       = first day after that low when the NAV is back at its start level
    time to recover = days from the start to that day

A fund that fell 30% while the index fell 38% took 30 / 38 = 79% of the index's fall (this is
often called downside capture). In a crash, lower is better. A fund that falls less can also
rise less afterwards, so the recovery date matters too.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import pandas as pd

from src.metrics import START_TOLERANCE_DAYS

AFTER_RECOVERY_DAYS = 45  # the chart runs this far past the last recovery
CHART_MAX_YEARS = 4  # but never longer than this after the start


@dataclass(frozen=True)
class CrashEvent:
    """One past market fall."""

    key: str
    name: str  # short label for the picker
    phrase: str  # for sentences: "In the COVID crash of 2020, ..."
    start: pd.Timestamp  # the market's high just before the fall
    end: pd.Timestamp  # the end of the fall (the market's low, or just after it)
    story: str  # what happened, in plain words


EVENTS: tuple[CrashEvent, ...] = (
    CrashEvent(
        "correction-2024", "2024–25 correction", "In the 2024–25 correction",
        pd.Timestamp("2024-09-26"), pd.Timestamp("2025-04-07"),
        "From its record in September 2024 the Nifty fell about 15% by March 2025, as foreign investors sold "
        "heavily and company profits slowed. Mid and small caps fell much more. US tariffs brought one more sharp "
        "drop in early April 2025."),
    CrashEvent(
        "election-2024", "Election day 2024", "On election result day in 2024",
        pd.Timestamp("2024-06-03"), pd.Timestamp("2024-06-04"),
        "On 4 June 2024 the general election results showed the ruling party short of a majority on its own. "
        "The Nifty fell about 6% in one day, a day after closing at a record high on the exit polls."),
    CrashEvent(
        "rates-2022", "2022 rate hikes", "In the 2022 rate-hike fall",
        pd.Timestamp("2021-10-18"), pd.Timestamp("2022-06-17"),
        "High inflation, interest rate rises around the world and the Russia–Ukraine war pulled the Nifty down "
        "about 17% over eight months."),
    CrashEvent(
        "covid-2020", "COVID crash 2020", "In the COVID crash of 2020",
        pd.Timestamp("2020-01-14"), pd.Timestamp("2020-03-23"),
        "As COVID-19 spread and India went into lockdown, the Nifty fell close to 40% in about ten weeks."),
    CrashEvent(
        "ilfs-2018", "IL&FS 2018", "In the IL&FS fall of 2018",
        pd.Timestamp("2018-08-28"), pd.Timestamp("2018-10-26"),
        "IL&FS, a large infrastructure lender, defaulted on its debt. Shares of lenders and housing finance "
        "companies crashed, and the Nifty fell about 14%."),
    CrashEvent(
        "selloff-2015", "2015–16 sell-off", "In the 2015–16 sell-off",
        pd.Timestamp("2015-03-03"), pd.Timestamp("2016-02-25"),
        "China's slowdown and currency devaluation, falling commodity prices and rising bad loans at Indian banks "
        "pulled the Nifty down about 22% over a year."),
)
DEFAULT_EVENT = "covid-2020"


@dataclass(frozen=True)
class Fall:
    """How one NAV series went through a fall."""

    start_date: pd.Timestamp  # the NAV date used as the start (the last one on or before the event's start)
    fall: float  # lowest NAV in the fall / start NAV - 1, e.g. -0.30; 0 if it never went below the start
    low_date: pd.Timestamp
    recovery_date: Optional[pd.Timestamp]  # first date back at the start NAV after the low; None if not yet


def fall_and_recovery(nav: pd.Series, start: pd.Timestamp, end: pd.Timestamp) -> Optional[Fall]:
    """How far a NAV fell from its level at `start` to its lowest point up to `end`, and when it got back.

    None if the fund has no NAV within START_TOLERANCE_DAYS before `start` (it did not exist yet),
    or no NAV during the fall.
    """
    before = nav.loc[:start]
    if before.empty or (start - before.index[-1]).days > START_TOLERANCE_DAYS:
        return None
    start_date, base = before.index[-1], float(before.iloc[-1])
    window = nav.loc[start_date:end]
    if len(window) < 2:
        return None
    low_date = window.idxmin()
    fall = min(float(window.loc[low_date]) / base - 1, 0.0)
    after = nav.loc[low_date:]
    back = after[after >= base]
    recovery = back.index[0] if not back.empty else None
    return Fall(start_date, fall, low_date, recovery)


def replay_table(navs: dict[str, pd.Series], bench_name: str, start: pd.Timestamp,
                 end: pd.Timestamp) -> tuple[pd.DataFrame, list[str]]:
    """One row per series that existed at `start`, in the order given.

    Columns: From (the start NAV's date), Fall (decimal), Lowest on, Of benchmark's fall
    (decimal; empty for the benchmark), Back on (date or None), Days to recover (from the start;
    None if not back yet). Also returns the names that had no NAV yet at `start`.
    """
    falls = {name: fall_and_recovery(nav, start, end) for name, nav in navs.items()}
    bench = falls.get(bench_name)
    rows, missing = {}, []
    for name, f in falls.items():
        if f is None:
            missing.append(name)
            continue
        share = f.fall / bench.fall if name != bench_name and bench is not None and bench.fall < 0 else None
        days = (f.recovery_date - f.start_date).days if f.recovery_date is not None else None
        rows[name] = {"From": f.start_date, "Fall": f.fall, "Lowest on": f.low_date, "Of benchmark's fall": share,
                      "Back on": f.recovery_date, "Days to recover": days}
    columns = ["From", "Fall", "Lowest on", "Of benchmark's fall", "Back on", "Days to recover"]
    return pd.DataFrame.from_dict(rows, orient="index", columns=columns), missing


def crash_record(nav: pd.Series, bench: Optional[pd.Series],
                 events: tuple[CrashEvent, ...] = EVENTS) -> pd.DataFrame:
    """One fund through every listed fall, newest first; falls before its first NAV are left out.

    Index: the event's name. Columns: Fall, Benchmark fall (decimals), Of benchmark's fall
    (decimal; None when the benchmark has no NAV from then), Back on, Days to recover.
    """
    rows = {}
    for e in events:
        f = fall_and_recovery(nav, e.start, e.end)
        if f is None:
            continue
        b = fall_and_recovery(bench, e.start, e.end) if bench is not None else None
        rows[e.name] = {
            "Fall": f.fall, "Benchmark fall": b.fall if b is not None else None,
            "Of benchmark's fall": f.fall / b.fall if b is not None and b.fall < 0 else None,
            "Back on": f.recovery_date,
            "Days to recover": (f.recovery_date - f.start_date).days if f.recovery_date is not None else None}
    columns = ["Fall", "Benchmark fall", "Of benchmark's fall", "Back on", "Days to recover"]
    return pd.DataFrame.from_dict(rows, orient="index", columns=columns)


def replay_paths(navs: dict[str, pd.Series], table: pd.DataFrame, start: pd.Timestamp,
                 end: pd.Timestamp) -> pd.DataFrame:
    """Each series in `table` rebased to 100 at the start, for the chart.

    The chart runs from the start to AFTER_RECOVERY_DAYS past the last recovery (at least a
    year past the end when a series is not back yet), and never more than CHART_MAX_YEARS.
    """
    backs = [d for d in table["Back on"] if pd.notna(d)]
    stop = max(backs + [end]) + pd.Timedelta(days=AFTER_RECOVERY_DAYS)
    if table["Back on"].isna().any():
        stop = max(stop, end + pd.DateOffset(years=1))
    stop = min(stop, start + pd.DateOffset(years=CHART_MAX_YEARS))
    paths = {}
    for name in table.index:
        nav = navs[name]
        base_date = nav.loc[:start].index[-1]
        paths[name] = nav.loc[base_date:stop] / nav.loc[base_date] * 100
    return pd.concat(paths, axis=1)


def event_by_key(key: str) -> Optional[CrashEvent]:
    """The listed event with this key, or None."""
    return next((e for e in EVENTS if e.key == key), None)
