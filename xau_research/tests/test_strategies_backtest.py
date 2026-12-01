import numpy as np
import pandas as pd
import pytest

from helpers import bars, flat_bars
from xau.backtest import MIN, Account, Costs, Intent, simulate, summarize
from xau.strategies import h2_intents

NOFEE = Costs(taker_fee=0, half_spread=0, slippage=0, participation=1.0)


def test_h2_intents_do_not_change_when_future_is_cut():
    df = bars()
    s, e = df.index[0] + pd.Timedelta(days=30), df.index[-1]
    full, _ = h2_intents(df, s, e)
    assert len(full) > 5
    for cut in (df.index[0] + pd.Timedelta(days=40), df.index[0] + pd.Timedelta(days=50, hours=15)):
        part, _ = h2_intents(df.loc[:cut], s, cut)
        known = [i for i in full if i.decision_time <= cut]
        # намерение, решённое до точки среза, не зависит от данных после неё
        assert [(i.decision_time, i.side, round(i.stop_dist, 9)) for i in part] == \
               [(i.decision_time, i.side, round(i.stop_dist, 9)) for i in known]


def test_h2_decision_uses_0930_price_and_enters_0931():
    df = bars()
    ints, _ = h2_intents(df, df.index[0] + pd.Timedelta(days=30), df.index[-1], use_filter=False)
    d = ints[0].decision_time.tz_convert("America/New_York")
    assert (d.hour, d.minute) == (9, 30)
    tr = simulate(ints[:1], df, df, pd.Series(dtype=float), NOFEE)
    assert tr.entry_time.iloc[0] == ints[0].decision_time + MIN


def test_partial_fill_and_unfilled():
    df = flat_bars([(4000, 4001, 3999, 4000, 0.5)] * 30)
    it = Intent(df.index[0], 1, df.index[20], 10.0)
    tr = simulate([it], df, df, pd.Series(dtype=float), Costs(taker_fee=0, participation=0.1))
    assert tr.status.iloc[0] == "ok" and tr.qty.iloc[0] == pytest.approx(0.05)
    assert "частичный вход" in tr["notes"].iloc[0] and "выход растянут" not in tr["notes"].iloc[0]
    zero = flat_bars([(4000, 4001, 3999, 4000, 0.0)] * 30)
    tr = simulate([it], zero, zero, pd.Series(dtype=float), Costs())
    assert tr.status.iloc[0].startswith("не исполнено")


def test_stop_triggers_on_mark_fills_at_worse_last():
    last = flat_bars([(4000, 4001, 3999, 4000, 1e6)] * 5 + [(4000, 4000, 3950, 3960, 1e6)] + [(3960, 3961, 3959, 3960, 1e6)] * 5)
    mark = last.copy()
    it = Intent(last.index[0], 1, last.index[10], 20.0)       # стоп 3980
    tr = simulate([it], last, mark, pd.Series(dtype=float), NOFEE)
    assert tr.reason.iloc[0] == "stop" and tr.exit_price.iloc[0] == pytest.approx(3960)  # хуже стопа
    mark2 = mark.copy()
    mark2["low"] = 3999                                        # mark не дошёл до стопа → нет срабатывания
    tr = simulate([it], last, mark2, pd.Series(dtype=float), NOFEE)
    assert tr.reason.iloc[0] == "time"
    tr = simulate([it], last, mark, pd.Series(dtype=float), Costs(taker_fee=0, half_spread=0, slippage=0,
                                                                    participation=1.0, stop_fill="extreme"))
    assert tr.exit_price.iloc[0] == pytest.approx(3950)


def test_funding_sign_and_window():
    df = flat_bars([(4000, 4000, 4000, 4000, 1e6)] * 30, start="2026-01-05 07:50")
    f = pd.Series([0.001, 0.002], index=pd.DatetimeIndex(["2026-01-05 08:00", "2026-01-05 09:00"], tz="UTC"))
    it = Intent(df.index[0], 1, df.index[25], 100.0)
    t = simulate([it], df, df, f, NOFEE).iloc[0]
    assert t.funding == pytest.approx(t.qty * 4000 * 0.001)     # 09:00 вне окна
    t = simulate([Intent(df.index[0], -1, df.index[25], 100.0)], df, df, f, NOFEE).iloc[0]
    assert t.funding == pytest.approx(-t.qty * 4000 * 0.001) and t.pnl > 0


def test_fees_and_spread_hand_calc():
    df = flat_bars([(4000, 4000, 4000, 4000, 1e6)] * 10 + [(4010, 4010, 4010, 4010, 1e6)] * 10)
    c = Costs(taker_fee=0.0005, half_spread=0.0001, slippage=0.0001, participation=1.0)
    t = simulate([Intent(df.index[0], 1, df.index[15], 40.0)], df, df, pd.Series(dtype=float), c,
                 Account(qty_step=0.001)).iloc[0]
    q = np.floor(min(50 / 40, 30000 / (4000 * 1.0002)) / 0.001) * 0.001
    pin, pout = 4000 * 1.0002, 4010 * 0.9998
    assert t.qty == pytest.approx(q)
    assert t.pnl == pytest.approx(q * (pout - pin) - 0.0005 * q * (pin + pout))


def test_summary_robustness_fields():
    df = flat_bars([(4000, 4000, 4000, 4000, 1e6)] * 10 + [(4010, 4010, 4010, 4010, 1e6)] * 10)
    tr = simulate([Intent(df.index[0], 1, df.index[15], 40.0), Intent(df.index[0], -1, df.index[15], 40.0)],
                  df, df, pd.Series(dtype=float), NOFEE)
    s = summarize(tr)
    assert s["trades"] == 2 and s["net_pnl"] == pytest.approx(0, abs=1e-6)
