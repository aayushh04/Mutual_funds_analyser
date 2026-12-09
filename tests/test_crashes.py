"""Crash replay: the listed falls, a fund's fall and recovery, and the replay table and chart data."""

import pandas as pd
import pytest

from src.charts import crash_chart
from src.crashes import DEFAULT_EVENT, EVENTS, event_by_key, fall_and_recovery, replay_paths, replay_table


def _nav(values, start="2020-01-01"):
    return pd.Series(values, index=pd.bdate_range(start, periods=len(values)), dtype=float)


def test_events_are_well_formed():
    keys = [e.key for e in EVENTS]
    assert len(keys) == len(set(keys)) and DEFAULT_EVENT in keys
    for e in EVENTS:
        assert e.start < e.end and e.story and e.phrase
    starts = [e.start for e in EVENTS]
    assert starts == sorted(starts, reverse=True)  # newest first in the picker
    assert event_by_key("covid-2020").start == pd.Timestamp("2020-01-14")
    assert event_by_key("nope") is None


def test_fall_and_recovery():
    nav = _nav([100, 90, 70, 80, 95, 101, 99])
    f = fall_and_recovery(nav, nav.index[0], nav.index[3])
    assert f.start_date == nav.index[0]
    assert f.fall == pytest.approx(-0.30) and f.low_date == nav.index[2]
    assert f.recovery_date == nav.index[5]  # first NAV back at 100 or above, after the low


def test_fall_not_recovered_and_never_fell():
    nav = _nav([100, 80, 85, 90])
    assert fall_and_recovery(nav, nav.index[0], nav.index[2]).recovery_date is None
    rising = _nav([100, 101, 102, 103])
    f = fall_and_recovery(rising, rising.index[0], rising.index[2])
    assert f.fall == 0.0 and f.recovery_date == rising.index[0]


def test_fall_needs_a_nav_at_the_start():
    nav = _nav([100, 90, 95], start="2020-03-02")
    assert fall_and_recovery(nav, pd.Timestamp("2020-01-14"), pd.Timestamp("2020-03-23")) is None  # launched later
    # A start on a holiday uses the last NAV before it.
    f = fall_and_recovery(nav, pd.Timestamp("2020-03-03 12:00"), pd.Timestamp("2020-03-04"))
    assert f.start_date == pd.Timestamp("2020-03-03")


def test_replay_table_and_paths():
    bench = _nav([100, 80, 60, 70, 90, 100, 104, 106])
    fund = _nav([100, 90, 75, 85, 101, 103, 105, 107])
    young = _nav([10, 11], start="2020-01-08")
    navs = {"Fund": fund, "Young": young, "Bench": bench}
    start, end = bench.index[0], bench.index[2]
    table, missing = replay_table(navs, "Bench", start, end)
    assert missing == ["Young"] and list(table.index) == ["Fund", "Bench"]
    assert table.loc["Fund", "Fall"] == pytest.approx(-0.25)
    assert table.loc["Fund", "Of benchmark's fall"] == pytest.approx(0.25 / 0.40)
    assert pd.isna(table.loc["Bench", "Of benchmark's fall"])
    assert table.loc["Fund", "Back on"] == fund.index[4] and table.loc["Fund", "Days to recover"] == 6
    assert table.loc["Bench", "Back on"] == bench.index[5]

    paths = replay_paths(navs, table, start, end)
    assert list(paths.columns) == ["Fund", "Bench"]
    assert paths.iloc[0].tolist() == [100.0, 100.0]
    assert paths["Bench"].min() == pytest.approx(60)
    fig = crash_chart(paths, {"Fund": "#3987e5"}, "Bench", start, end)
    assert len(fig.data) == 4  # two lines and their lowest-point dots


def test_replay_paths_run_a_year_past_the_end_when_not_recovered():
    nav = _nav([100] + [60] * 400)
    table, _ = replay_table({"Bench": nav}, "Bench", nav.index[0], nav.index[5])
    paths = replay_paths({"Bench": nav}, table, nav.index[0], nav.index[5])
    assert paths.index[-1] >= nav.index[5] + pd.DateOffset(years=1) - pd.Timedelta(days=3)


def test_crash_record_lists_each_fall_the_fund_lived_through():
    from src.crashes import CrashEvent, crash_record
    early = CrashEvent("a", "Early fall", "", pd.Timestamp("2019-06-01"), pd.Timestamp("2019-07-01"), "")
    fall = CrashEvent("b", "The fall", "", pd.Timestamp("2020-01-03"), pd.Timestamp("2020-01-07"), "")
    fund = _nav([100, 100, 100, 80, 70, 90, 101])  # starts 2020-01-01, after the early fall
    bench = _nav([100, 100, 100, 70, 60, 80, 99])
    rec = crash_record(fund, bench, (fall, early))
    assert list(rec.index) == ["The fall"]
    row = rec.loc["The fall"]
    assert row["Fall"] == pytest.approx(-0.30) and row["Benchmark fall"] == pytest.approx(-0.40)
    assert row["Of benchmark's fall"] == pytest.approx(0.75)
    assert row["Back on"] == pd.Timestamp("2020-01-09") and row["Days to recover"] == 6
    assert crash_record(fund, None, (fall,)).loc["The fall", "Of benchmark's fall"] is None
