"""Индикаторы. Значение в строке t использует только бары с индексом <= t (закрытые к моменту close_time[t])."""
from __future__ import annotations

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    prev_close = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - prev_close).abs(),
                    (df["low"] - prev_close).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def efficiency_ratio(close: pd.Series, m: int = 48) -> pd.Series:
    """Kaufman ER: |изменение за m баров| / сумма |изменений бар к бару|. 1 = чистый тренд, 0 = шум."""
    change = (close - close.shift(m)).abs()
    noise = close.diff().abs().rolling(m).sum()
    return change / noise.replace(0, np.nan)


def donchian(df: pd.DataFrame, n: int) -> tuple[pd.Series, pd.Series]:
    """Канал по n ПРЕДЫДУЩИМ барам (текущий бар не входит), чтобы пробой текущим закрытием был определён."""
    return df["high"].shift(1).rolling(n).max(), df["low"].shift(1).rolling(n).min()


def confirmed_pivots(df: pd.DataFrame, left: int, right: int, bar: pd.Timedelta) -> pd.DataFrame:
    """Экстремумы High/Low с двумя временами.

    Pivot high на баре i: high[i] строго больше каждого из `left` предыдущих максимумов
    и не меньше каждого из `right` следующих. Знать это можно только после ЗАКРЫТИЯ бара i+right.

    Возвращаемые колонки:
      pivot_time    — open_time бара экстремума (когда цена была на максимуме/минимуме);
      confirm_time  — момент закрытия бара i+right, когда метка становится известна;
      tradable_time — открытие бара i+right+1, самое раннее возможное исполнение.
    Метка никогда не меняется после появления: она зависит только от баров i-left..i+right.
    """
    h = df["high"].to_numpy()
    lo = df["low"].to_numpy()
    n = len(df)
    out = []
    if n < left + right + 1:
        return pd.DataFrame(columns=["kind", "pivot_idx", "pivot_time", "price", "confirm_idx",
                                     "confirm_time", "tradable_time"])
    wl_h = sliding_window_view(h, left)[:-1]      # окна [i-left, i)
    wl_l = sliding_window_view(lo, left)[:-1]
    wr_h = sliding_window_view(h, right)[1:]      # окна (i, i+right]
    wr_l = sliding_window_view(lo, right)[1:]
    idx = np.arange(left, n - right)
    left_max = wl_h.max(axis=1)[idx - left]
    left_min = wl_l.min(axis=1)[idx - left]
    right_max = wr_h.max(axis=1)[idx]
    right_min = wr_l.min(axis=1)[idx]
    is_ph = (h[idx] > left_max) & (h[idx] >= right_max)
    is_pl = (lo[idx] < left_min) & (lo[idx] <= right_min)
    times = df.index
    for kind, mask, arr in (("high", is_ph, h), ("low", is_pl, lo)):
        for i in idx[mask]:
            c = i + right
            out.append((kind, i, times[i], arr[i], c, times[c] + bar,
                        times[c + 1] if c + 1 < n else times[c] + bar))
    res = pd.DataFrame(out, columns=["kind", "pivot_idx", "pivot_time", "price", "confirm_idx",
                                     "confirm_time", "tradable_time"])
    return res.sort_values(["confirm_idx", "kind"]).reset_index(drop=True)


def repainting_zigzag(df: pd.DataFrame, pct: float) -> pd.DataFrame:
    """НЕДОПУСТИМЫЙ для торговли пример: процентный ZigZag, как во многих индикаторах TradingView.
    Вершина рисуется на баре экстремума (pivot_idx), но узнать о ней можно только на баре разворота
    на pct (known_idx), а последняя «текущая» вершина вообще перерисовывается с каждым новым баром.
    Используется только для демонстрации разницы в отчёте и тестах."""
    c = df["close"].to_numpy()
    piv = []
    up, ext = True, 0
    for i in range(1, len(c)):
        if up:
            if c[i] > c[ext]:
                ext = i
            elif c[i] <= c[ext] * (1 - pct):
                piv.append(("high", ext, i))
                up, ext = False, i
        else:
            if c[i] < c[ext]:
                ext = i
            elif c[i] >= c[ext] * (1 + pct):
                piv.append(("low", ext, i))
                up, ext = True, i
    piv.append(("high" if up else "low", ext, -1))  # не подтверждена: перерисовывается
    return pd.DataFrame([(k, i, df.index[i], j) for k, i, j in piv],
                        columns=["kind", "pivot_idx", "pivot_time", "known_idx"])
