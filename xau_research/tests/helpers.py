"""Синтетика ТОЛЬКО для проверки механики кода."""
import numpy as np
import pandas as pd


def bars(n=60 * 24 * 60, seed=3, start="2026-01-05", vol=0.0004, volume=50.0):
    rng = np.random.default_rng(seed)
    idx = pd.date_range(start, periods=n, freq="1min", tz="UTC")
    c = 4000 * np.exp(np.cumsum(rng.normal(0, vol, n)))
    o = np.r_[4000, c[:-1]]
    w = np.abs(rng.normal(0, vol / 2, n)) * c
    return pd.DataFrame({"open": o, "high": np.maximum(o, c) + w, "low": np.minimum(o, c) - w, "close": c,
                         "volume": volume}, index=idx)


def flat_bars(rows, start="2026-01-05 14:00"):
    idx = pd.date_range(start, periods=len(rows), freq="1min", tz="UTC")
    df = pd.DataFrame(rows, columns=["open", "high", "low", "close", "volume"], index=idx, dtype=float)
    return df
