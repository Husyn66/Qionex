import numpy as np
import pandas as pd
import pytest

from bfr.backtest import metrics, run
from bfr.config import Costs, Risk, Rules
from bfr.data import validate_klines
from bfr.strategies import _empty
from conftest import bars_from

ZERO = Costs(taker_fee=0, maker_fee=0, half_spread=0, slippage=0)
RISK = Risk(initial_equity=10_000, risk_per_trade=0.01, max_leverage=3)


def intents(df, **cols):
    it = _empty(df)
    for k, v in cols.items():
        it[k] = v
    return it


def test_entry_next_open_and_hand_calc():
    df = bars_from([(100, 101, 99, 100), (102, 103, 101, 102), (104, 106, 103, 105), (110, 111, 109, 110)])
    it = intents(df, entry=[1, 0, 0, 0], stop_dist=[2.0] * 4, exit=[0, 1, 0, 0])
    c = Costs(taker_fee=0.0005, maker_fee=0.0002, half_spread=0.0, slippage=0.001)
    r = run(df, it, None, c, Rules(min_notional=1, step_size=0.001), RISK)
    t = r.trades.iloc[0]
    fill = 102 * 1.001
    assert t.entry_time == df.index[1] and t.entry_price == pytest.approx(fill)
    qty = np.floor(min(100 / 2.0, 3 * 10_000 / fill) / 0.001) * 0.001
    assert t.qty == pytest.approx(qty)
    exit_px = 104 * (1 - 0.001)   # решение на баре 1 -> исполнение на открытии бара 2
    assert t.exit_price == pytest.approx(exit_px)
    exp = qty * (exit_px - fill) - 0.0005 * qty * (fill + exit_px)
    assert t.pnl_net == pytest.approx(exp)
    assert r.equity.iloc[-1] == pytest.approx(10_000 + exp)


def test_extra_delay_shifts_execution():
    df = bars_from([(100, 101, 99, 100)] + [(100 + i, 101 + i, 99 + i, 100 + i) for i in range(1, 6)])
    it = intents(df, entry=[1, 0, 0, 0, 0, 0], stop_dist=[5.0] * 6)
    r = run(df, it, None, Costs(taker_fee=0, maker_fee=0, half_spread=0, slippage=0, extra_delay_bars=1),
            Rules(min_notional=1), RISK)
    assert r.trades.iloc[0].entry_time == df.index[2]


def test_stop_gap_fills_at_open_not_stop():
    df = bars_from([(100, 100, 100, 100), (100, 100.5, 99.5, 100), (90, 91, 89, 90)])
    it = intents(df, entry=[1, 0, 0], stop_dist=[2.0] * 3)
    r = run(df, it, None, ZERO, Rules(min_notional=1), RISK)
    t = r.trades.iloc[0]
    assert t.reason == "stop" and t.exit_price == pytest.approx(90.0)   # гэп: хуже стопа 98


def test_target_touch_is_not_fill():
    df = bars_from([(100, 100, 100, 100), (100, 100.5, 99.5, 100), (100, 105.0, 99.9, 104), (104, 105.2, 103, 104)])
    it = intents(df, entry=[1, 0, 0, 0], stop_dist=[5.0] * 4, target=[105.0, np.nan, np.nan, np.nan])
    r = run(df, it, None, ZERO, Rules(min_notional=1, tick_size=0.1), RISK)
    t = r.trades.iloc[0]
    assert t.exit_time == df.index[3] and t.reason == "target"   # бар 2 только коснулся 105.0


def test_stop_before_target_same_bar():
    df = bars_from([(100, 100, 100, 100), (100, 100.5, 99.5, 100), (100, 110, 90, 100)])
    it = intents(df, entry=[1, 0, 0], stop_dist=[5.0] * 3, target=[105.0, np.nan, np.nan])
    r = run(df, it, None, ZERO, Rules(min_notional=1), RISK)
    assert r.trades.iloc[0].reason == "stop"


def test_funding_sign_long_pays_positive_rate():
    df = bars_from([(100, 100, 100, 100)] * 10, start="2022-01-01 06:00")
    it = intents(df, entry=[1] + [0] * 9, stop_dist=[30.0] * 10)
    f = pd.Series([0.001], index=[pd.Timestamp("2022-01-01 08:00", tz="UTC")])
    r = run(df, it, f, ZERO, Rules(min_notional=1), RISK)
    t = r.trades.iloc[0]
    assert t.funding == pytest.approx(t.qty * 100 * 0.001)
    it2 = intents(df, entry=[-1] + [0] * 9, stop_dist=[30.0] * 10)
    t2 = run(df, it2, f, ZERO, Rules(min_notional=1), RISK).trades.iloc[0]
    assert t2.funding == pytest.approx(-t2.qty * 100 * 0.001)


def test_min_notional_and_leverage_cap():
    df = bars_from([(100, 100, 100, 100)] * 3)
    r = run(df, intents(df, entry=[1, 0, 0], stop_dist=[1.0] * 3), None, ZERO,
            Rules(min_notional=1e9), RISK)
    assert len(r.trades) == 0 and "min_notional" in r.rejected[0][1]
    r = run(df, intents(df, entry=[1, 0, 0], stop_dist=[0.01] * 3), None, ZERO, Rules(min_notional=1), RISK)
    assert r.trades.iloc[0].qty * 100 <= 3 * 10_000 + 1e-6


def test_liquidation_on_gap():
    df = bars_from([(100, 100, 100, 100), (100, 100, 99, 100), (10, 10, 9, 9)])
    r = run(df, intents(df, entry=[1, 0, 0], stop_dist=[30.0] * 3), None, ZERO, Rules(min_notional=1),
            Risk(initial_equity=10_000, risk_per_trade=0.05, max_leverage=3))
    assert r.trades.iloc[0].reason == "liquidation"


def test_validator_finds_dups_gaps_bad():
    df = bars_from([(100, 101, 99, 100)] * 10)
    raw = pd.concat([df.iloc[:3], df.iloc[2:3], df.iloc[5:]])   # дубликат и пропуск 2 баров
    raw.iloc[-2, raw.columns.get_loc("high")] = 50              # high < close (бар в середине)
    clean, rep = validate_klines(raw, pd.Timedelta(hours=1))
    assert rep["duplicates"] == 1 and rep["missing_bars"] == 3  # 2 пропущенных + 1 удалённый and rep["bad_ohlc"] == 1


def test_metrics_drawdown():
    df = bars_from([(100, 100, 100, 100)] * 3)
    r = run(df, intents(df), None)
    m = metrics(r, 10_000)
    assert m["trades"] == 0 and m["net_pnl"] == 0 and m["max_dd_pct"] == 0
