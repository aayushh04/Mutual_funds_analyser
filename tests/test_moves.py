"""Bought and sold: the portfolio history, NSE prices adjusted for splits and bonuses, and who traded what."""

import io
import zipfile

import pandas as pd
import pytest

import src.moves as mv
from src.charts import net_buying_chart
from src.data import DataError
from src.moves import (
    History,
    add_portfolios,
    classify,
    day_prices,
    month_moves,
    month_prices,
    parse_bhavcopy,
    pick_months,
    price_changes,
    read_history,
    record_history,
    sector_moves,
    split_ratio,
    stock_moves,
    stock_trades,
)

OCT, NOV, DEC = pd.Timestamp("2026-10-31"), pd.Timestamp("2026-11-30"), pd.Timestamp("2026-12-31")
STOCKS = pd.DataFrame({"Symbol": ["AAA", "BBB", "CCC"], "Stock": ["Aaa", "Bbb", "Ccc"],
                       "Sector": ["Banks", "IT", "Banks"]})
NIFTY = pd.DataFrame({"Symbol": ["AAA", "BBB", "CCC"], "ISIN": ["IN1", "IN2", "IN3"]})


def _zip(rows: list[str]) -> bytes:
    text = "TckrSymb,SctySrs,ISIN,ClsPric,PrvsClsgPric,FinInstrmTp\n" + "\n".join(rows)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("BhavCopy.csv", text)
    return buf.getvalue()


def test_parse_bhavcopy_keeps_ordinary_shares():
    out = parse_bhavcopy(_zip(["AAA,EQ,IN1,110,100,STK", "AAA,BL,IN1,111,100,STK", "ZZZ,SM,IN9,5,5,STK"]))
    assert out.to_dict("records") == [{"symbol": "AAA", "isin": "IN1", "close": 110.0, "prev_close": 100.0}]
    with pytest.raises(DataError):
        parse_bhavcopy(b"not a zip")


@pytest.mark.parametrize("close, prev, expected", [
    (950.5, 1813.9, 2.0),   # Tech Mahindra's 1:1 bonus, 30 Nov 2026
    (938.0, 9331.0, 10.0),  # Bajaj Finance's split and bonus, 16 Jun 2025
    (99.0, 100.0, None),    # an ordinary day
    (73.0, 100.0, None),    # a 27% crash is not read as a 1:2 bonus
    (65.0, 100.0, 1.5),     # but a drop to about two thirds is
])
def test_split_ratio(close, prev, expected):
    assert split_ratio(close, prev) == expected


def test_day_prices_finds_stocks_by_symbol_then_isin():
    day = pd.DataFrame({"symbol": ["AAA", "OLDNAME"], "isin": ["IN1", "IN2"], "close": [10.0, 20.0],
                        "prev_close": [9.0, 21.0]})
    out = day_prices(day, NIFTY)
    assert out["symbol"].tolist() == ["AAA", "BBB"]  # BBB traded under its old symbol that day
    assert out["close"].tolist() == [10.0, 20.0]


def test_month_prices_chain_and_adjust_for_a_bonus():
    first, _ = month_prices({OCT: pd.DataFrame({"symbol": ["AAA"], "close": [100.0], "prev_close": [50.0]})}, OCT, None)
    assert first["factor"].tolist() == [1.0]  # the first month never adjusts
    days = {pd.Timestamp("2026-11-02"): pd.DataFrame({"symbol": ["AAA"], "close": [104.0], "prev_close": [100.0]}),
            pd.Timestamp("2026-11-30"): pd.DataFrame({"symbol": ["AAA"], "close": [53.0], "prev_close": [106.0]})}
    nov, notes = month_prices(days, NOV, first)
    assert nov["close"].tolist() == [53.0] and nov["factor"].tolist() == [2.0]
    assert notes == ["AAA: split or bonus on 30 Nov 2026, 2 shares for 1"]
    ratio, split = price_changes(pd.concat([first, nov]), OCT, NOV)
    assert ratio["AAA"] == pytest.approx(1.06) and split["AAA"] == 2.0


def _funds(month, rows):
    return pd.DataFrame([{"scheme_code": c, "fund": f"F{c}", "category": "Large cap", "portfolio_date": month,
                          "aum_cr": aum} for c, aum in rows])


def _holdings(rows):
    return pd.DataFrame(rows, columns=["symbol", "scheme_code", "weight"])


def test_add_portfolios_files_by_month_and_replaces_rescans():
    f, h = add_portfolios(mv._empty("funds"), mv._empty("holdings"),
                          _funds(pd.Timestamp("2026-10-30"), [(1, 100.0)]), _holdings([("AAA", 1, 5.0)]))
    assert f["month"].tolist() == [OCT]  # filed under the month-end
    f, h = add_portfolios(f, h, _funds(OCT, [(1, 200.0), (2, 50.0)]), _holdings([("AAA", 1, 6.0), ("BBB", 2, 1.0)]))
    assert len(f) == 2 and f.set_index("scheme_code").loc[1, "aum_cr"] == 200.0  # the rescan replaced the old row
    assert h.set_index("scheme_code").loc[1, "weight"] == 6.0 and len(h) == 2
    many = _funds(pd.Timestamp("2025-01-31"), [(9, 1.0)])
    for i in range(14):
        many["portfolio_date"] = pd.Timestamp("2025-01-31") + pd.offsets.MonthEnd(i)
        f, h = add_portfolios(f, h, many, _holdings([]))
    assert f["month"].nunique() == mv.KEEP_MONTHS


def test_pick_months_waits_for_half_the_funds():
    funds = pd.DataFrame({"month": [OCT] * 4 + [NOV] * 4 + [DEC], "scheme_code": [1, 2, 3, 4, 1, 2, 3, 4, 1]})
    assert pick_months(funds) == (OCT, NOV)  # only 1 of 4 funds has December yet
    funds = pd.DataFrame({"month": [OCT, NOV, NOV], "scheme_code": [1, 2, 3]})
    assert pick_months(funds) is None
    funds = pd.DataFrame({"month": [OCT, OCT, OCT, NOV], "scheme_code": [1, 2, 3, 1]})
    assert pick_months(funds) == (OCT, NOV)  # no pair has half: the latest pair with any fund in both


def test_classify_actions_and_amounts():
    t = pd.DataFrame({
        "weight before": [0.0, 2.0, 2.0, 2.0, 2.0, 0.10],
        "weight after": [1.0, 0.0, 3.0, 1.0, 2.0, 0.11],
        "Before (cr)": [0.0, 20.0, 20.0, 20.0, 20.0, 1.0],
        "After (cr)": [10.0, 0.0, 33.0, 11.0, 22.1, 1.12],
        "Price change": [1.1] * 6,
    })
    out = classify(t)
    assert out["Action"].tolist() == ["New", "Sold out", "Added", "Trimmed", "Held", "Held"]
    assert out["Bought (cr)"].tolist() == pytest.approx([10.0, -22.0, 11.0, -11.0, 0.0, 0.0])
    assert out.loc[2, "Shares change"] == pytest.approx(0.5) and out.loc[1, "Shares change"] == -1.0
    # Last row: +1.8% in shares, but 0.10% and 0.11% weights are only good to +-0.005, so it is rounding.


def _history():
    f, h = add_portfolios(mv._empty("funds"), mv._empty("holdings"),
                          _funds(OCT, [(1, 1000.0), (2, 500.0), (3, 100.0)]),
                          _holdings([("AAA", 1, 5.0), ("BBB", 1, 2.0), ("AAA", 2, 4.0), ("CCC", 3, 1.0)]))
    f, h = add_portfolios(f, h, _funds(NOV, [(1, 1100.0), (2, 500.0)]),  # fund 3 has not published November
                          _holdings([("AAA", 1, 6.0), ("AAA", 2, 2.0), ("BBB", 2, 1.0)]))
    prices = pd.DataFrame({"month": [OCT, OCT, OCT, NOV, NOV], "symbol": ["AAA", "BBB", "CCC", "AAA", "BBB"],
                           "close": [100.0, 50.0, 10.0, 110.0, 25.0], "factor": [1.0, 1.0, 1.0, 1.0, 2.0]})
    return History(f, h, prices)


def test_month_moves_and_summaries():
    moves = month_moves(_history(), STOCKS)
    assert (moves.before, moves.after, moves.n_funds) == (OCT, NOV, 2)
    assert moves.splits.to_dict() == {"BBB": 2.0}
    table = stock_moves(moves).set_index("Symbol")
    # AAA: fund 1 had Rs 50 cr, worth Rs 55 cr after the 10% rise; holds Rs 66 cr -> bought Rs 11 cr.
    #      fund 2 had Rs 20 cr, worth Rs 22 cr; holds Rs 10 cr -> sold Rs 12 cr.
    assert table.loc["AAA", "Net (cr)"] == pytest.approx(-1.0)
    assert (table.loc["AAA", "Buying"], table.loc["AAA", "Selling"]) == (1, 1)
    assert table.loc["AAA", "Price change"] == pytest.approx(0.10)
    # BBB: 1:1 bonus, price adjusted to flat. Fund 1 sold out (Rs 20 cr), fund 2 is new (Rs 5 cr).
    assert table.loc["BBB", "Price change"] == pytest.approx(0.0)
    assert table.loc["BBB", "Net (cr)"] == pytest.approx(-15.0)
    assert (table.loc["BBB", "New"], table.loc["BBB", "Sold out"]) == (1, 1)
    assert (table.loc["BBB", "Holders before"], table.loc["BBB", "Holders after"]) == (1, 1)
    # CCC: only fund 3 held it, and fund 3 has no November portfolio, so nothing is known.
    assert pd.isna(table.loc["CCC", "Net (cr)"]) and table.loc["CCC", "Buying"] == 0
    assert stock_moves(moves)["Symbol"].tolist() == ["AAA", "BBB", "CCC"]  # most bought first, unpriced last

    buyers, sellers = stock_trades(moves, "AAA")
    assert buyers["Fund"].tolist() == ["F1"] and sellers["Fund"].tolist() == ["F2"]
    assert sellers["Bought (cr)"].tolist() == pytest.approx([-12.0])

    sectors = sector_moves(stock_moves(moves))
    assert sectors.to_dict("records") == [{"Sector": "Banks", "Net (cr)": pytest.approx(-1.0), "Stocks": 1},
                                          {"Sector": "IT", "Net (cr)": pytest.approx(-15.0), "Stocks": 1}]
    assert len(net_buying_chart(sectors).data) == 1


def test_month_moves_needs_two_months(tmp_path):
    f, h = add_portfolios(mv._empty("funds"), mv._empty("holdings"), _funds(OCT, [(1, 10.0), (2, 5.0)]),
                          _holdings([("AAA", 1, 5.0)]))
    f, h = add_portfolios(f, h, _funds(NOV, [(3, 10.0)]), _holdings([]))  # a different fund in November
    history = History(f, h, mv._empty("prices"))
    assert month_moves(history, STOCKS) is None
    mv.write_history(tmp_path, history)
    note = mv.load_moves(STOCKS, tmp_path)[1]
    assert "October 2026 portfolios for 2 funds and November 2026 portfolios for 1 fund" in note


def test_record_history_end_to_end(tmp_path, monkeypatch):
    files = {pd.Timestamp("2026-10-30"): ["AAA,EQ,IN1,100,98,STK"],
             pd.Timestamp("2026-11-02"): ["AAA,EQ,IN1,104,100,STK"],
             pd.Timestamp("2026-11-30"): ["AAA,EQ,IN1,110,104,STK"]}
    monkeypatch.setattr(mv, "download_day", lambda d: parse_bhavcopy(_zip(files[d])) if d in files else None)
    oct_snap = (_funds(OCT, [(1, 100.0)]), _holdings([("AAA", 1, 5.0)]))
    nov_snap = (_funds(NOV, [(1, 100.0)]), _holdings([("AAA", 1, 6.0)]))
    record_history(tmp_path, [oct_snap, nov_snap], NIFTY, log=lambda *_: None)

    history = read_history(tmp_path)
    assert history.prices[["month", "close"]].values.tolist() == [[OCT, 100.0], [NOV, 110.0]]
    moves = mv.load_moves(STOCKS, tmp_path)[0]
    assert moves is not None
    assert stock_moves(moves).set_index("Symbol").loc["AAA", "Net (cr)"] == pytest.approx(6.0 - 5.0 * 1.1)


def test_record_history_survives_a_failed_download(tmp_path, monkeypatch):
    def broken(day):
        raise DataError("NSE is down.")
    monkeypatch.setattr(mv, "download_day", broken)
    notes = []
    record_history(tmp_path, [(_funds(OCT, [(1, 100.0)]), _holdings([("AAA", 1, 5.0)]))], NIFTY, log=notes.append)
    assert read_history(tmp_path).prices.empty and len(read_history(tmp_path).funds) == 1
    assert any("not added" in n for n in notes)


def test_missing_history_reads_empty(tmp_path):
    assert read_history(tmp_path).funds.empty
    moves, note = mv.load_moves(STOCKS, tmp_path)
    assert moves is None and "python -m src.stocks" in note
