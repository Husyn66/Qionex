import numpy as np
import pandas as pd
import pytest

from bfr.config import BAR
from bfr.indicators import confirmed_pivots, repainting_zigzag
from bfr.strategies import h1_trend, h2_pivot_reversion


@pytest.mark.parametrize("left,right", [(5, 2), (10, 3), (10, 5)])
def test_pivot_two_times(bars, left, right):
    p = confirmed_pivots(bars, left, right, BAR)
    assert len(p) > 50
    assert (p.confirm_idx == p.pivot_idx + right).all()
    assert (p.confirm_time == p.pivot_time + (right + 1) * BAR).all()
    assert (p.tradable_time > p.confirm_time - pd.Timedelta(milliseconds=1)).all()
    # экстремум действительно максимум/минимум окна
    for r in p.sample(20, random_state=0).itertuples():
        w = bars.iloc[r.pivot_idx - left:r.pivot_idx + right + 1]
        col = "high" if r.kind == "high" else "low"
        assert r.price == (w[col].max() if col == "high" else w[col].min())


@pytest.mark.parametrize("left,right", [(5, 2), (10, 5)])
def test_pivots_never_repaint(bars, left, right):
    full = confirmed_pivots(bars, left, right, BAR)
    for k in range(200, len(bars), 137):
        part = confirmed_pivots(bars.iloc[:k], left, right, BAR)
        known = full[full.confirm_idx < k].reset_index(drop=True)
        pd.testing.assert_frame_equal(part[["kind", "pivot_idx", "price", "confirm_idx"]],
                                      known[["kind", "pivot_idx", "price", "confirm_idx"]])


def test_zigzag_does_repaint(bars):
    """Контрольный пример: процентный ZigZag меняет последнюю вершину при поступлении новых баров."""
    changed = 0
    for k in range(300, 2000, 50):
        a = repainting_zigzag(bars.iloc[:k], 0.03).iloc[-1]
        b = repainting_zigzag(bars.iloc[:k + 50], 0.03)
        b = b[b.pivot_idx <= a.pivot_idx + 1000]
        if not ((b.pivot_idx == a.pivot_idx) & (b.kind == a.kind)).any():
            changed += 1
    assert changed > 0
    z = repainting_zigzag(bars, 0.03).iloc[:-1]
    assert (z.known_idx > z.pivot_idx).all()   # вершина нарисована раньше, чем стала известна


@pytest.mark.parametrize("fn,kw", [(h1_trend, dict(n=48, k=2)), (h1_trend, dict(n=24, k=3, er_thr=0.3)),
                                   (h2_pivot_reversion, dict(left=5, right=2)),
                                   (h2_pivot_reversion, dict(left=10, right=3, er_thr=0.3))])
def test_strategy_intents_use_only_past(bars, fn, kw):
    full = fn(bars, **kw)
    for k in (400, 1111, 2500):
        part = fn(bars.iloc[:k], **kw)
        cols = ["entry", "exit", "stop_abs", "stop_dist", "target"]
        pd.testing.assert_frame_equal(part[cols], full.iloc[:k][cols], check_dtype=False)
