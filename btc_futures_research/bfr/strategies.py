"""Стратегии из PREREGISTRATION.md. Каждая функция возвращает намерения, которые в строке t
используют только данные баров <= t. Это проверяется тестом на усечение истории (tests/test_no_lookahead.py)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .config import BAR
from .indicators import atr, confirmed_pivots, donchian, efficiency_ratio

ER_WINDOW = 48


def _empty(df: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame({"entry": 0, "stop_abs": np.nan, "stop_dist": np.nan, "target": np.nan,
                         "exit": 0, "regime": ""}, index=df.index)


def regime(df: pd.DataFrame, thr: float) -> pd.Series:
    er = efficiency_ratio(df["close"], ER_WINDOW)
    return pd.Series(np.where(er >= thr, "trend", np.where(er.notna(), "range", "n/a")), index=df.index)


def h1_trend(df: pd.DataFrame, n: int, k: float, er_thr: float | None = None) -> pd.DataFrame:
    """H1: пробой Дончиана. er_thr=None — простая версия, иначе адаптивная (вход только в режиме trend)."""
    out = _empty(df)
    up, dn = donchian(df, n)
    ex_up, ex_dn = donchian(df, max(2, n // 2))
    a = atr(df, 14)
    long_e = df["close"] > up
    short_e = df["close"] < dn
    if er_thr is not None:
        reg = regime(df, er_thr)
        out["regime"] = reg
        allowed = reg == "trend"
        long_e &= allowed
        short_e &= allowed
    out.loc[long_e & a.notna(), "entry"] = 1
    out.loc[short_e & a.notna(), "entry"] = -1
    out["stop_dist"] = k * a
    out.loc[df["close"] < ex_dn, "exit"] = 1     # закрыть лонг
    out.loc[df["close"] > ex_up, "exit"] = -1    # закрыть шорт
    return out


def h2_pivot_reversion(df: pd.DataFrame, left: int, right: int, er_thr: float | None = None,
                       stop_atr: float = 0.5) -> pd.DataFrame:
    """H2: вход после ПОДТВЕРЖДЕНИЯ pivot low/high. Решение принимается на закрытии бара confirm_idx."""
    out = _empty(df)
    a = atr(df, 14).to_numpy()
    close = df["close"].to_numpy()
    piv = confirmed_pivots(df, left, right, BAR)
    reg = regime(df, er_thr) if er_thr is not None else None
    if reg is not None:
        out["regime"] = reg
    entry = np.zeros(len(df), dtype=int)
    stop = np.full(len(df), np.nan)
    tgt = np.full(len(df), np.nan)
    last_high = last_low = np.nan
    for row in piv.itertuples():
        t = row.confirm_idx
        if row.kind == "high":
            opp, last_high = last_low, row.price
        else:
            opp, last_low = last_high, row.price
        if np.isnan(a[t]) or np.isnan(opp):
            continue
        if reg is not None and reg.iat[t] != "range":
            continue
        if row.kind == "low" and opp > close[t]:
            entry[t], stop[t], tgt[t] = 1, row.price - stop_atr * a[t], opp
        elif row.kind == "high" and opp < close[t]:
            entry[t], stop[t], tgt[t] = -1, row.price + stop_atr * a[t], opp
    out["entry"], out["stop_abs"], out["target"] = entry, stop, tgt
    return out


def random_entries(df: pd.DataFrame, prob: float, seed: int, k: float = 2.0, tgt_atr: float = 3.0) -> pd.DataFrame:
    """Базовая линия: случайный вход и сторона, стоп k·ATR, цель tgt_atr·ATR."""
    rng = np.random.default_rng(seed)
    out = _empty(df)
    a = atr(df, 14)
    draw = rng.random(len(df)) < prob
    sides = rng.choice([-1, 1], len(df))
    e = np.where(draw & a.notna().to_numpy(), sides, 0)
    out["entry"] = e
    out["stop_dist"] = k * a
    out["target"] = df["close"] + e * tgt_atr * a
    return out


def buy_and_hold(df: pd.DataFrame) -> pd.DataFrame:
    """Лонг на первом баре без стопа (стоп на 1 % от цены — фактически отсутствует)."""
    out = _empty(df)
    out.iloc[0, out.columns.get_loc("entry")] = 1
    out["stop_dist"] = df["close"] * 0.99
    return out


def flat(df: pd.DataFrame) -> pd.DataFrame:
    return _empty(df)
