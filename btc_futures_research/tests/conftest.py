"""Синтетические ряды используются ТОЛЬКО для проверки механики кода, а не для выводов о рынке."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def make_bars(n=3000, seed=1, start="2021-01-01", vol=0.006, drift=0.0):
    rng = np.random.default_rng(seed)
    idx = pd.date_range(start, periods=n, freq="1h", tz="UTC")
    r = rng.normal(drift, vol, n)
    close = 30000 * np.exp(np.cumsum(r))
    open_ = np.r_[30000, close[:-1]]
    spread = np.abs(rng.normal(0, vol / 2, n)) * close
    high = np.maximum(open_, close) + spread
    low = np.minimum(open_, close) - spread
    df = pd.DataFrame({"open_time": idx, "open": open_, "high": high, "low": low, "close": close,
                       "volume": 100.0, "close_time": idx + pd.Timedelta(hours=1) - pd.Timedelta(milliseconds=1)},
                      index=idx)
    return df


def bars_from(rows, start="2022-01-01 00:00"):
    """rows: список (open, high, low, close)."""
    idx = pd.date_range(start, periods=len(rows), freq="1h", tz="UTC")
    df = pd.DataFrame(rows, columns=["open", "high", "low", "close"], index=idx, dtype=float)
    df["open_time"] = idx
    df["close_time"] = idx + pd.Timedelta(hours=1) - pd.Timedelta(milliseconds=1)
    df["volume"] = 1.0
    return df


@pytest.fixture
def bars():
    return make_bars()
