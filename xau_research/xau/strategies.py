"""Гипотезы H1 и H2 из PREREGISTRATION.md. Каждое намерение использует только данные до decision_time.

Соглашение о времени: бар 1m с open_time m закрывается в m+1мин. Цена «в момент T» = close бара T-1мин.
"""
from __future__ import annotations

from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from .backtest import MIN, Intent
from .data import closures

NY = ZoneInfo("America/New_York")


def stop_distance(last: pd.DataFrame, at: pd.Timestamp, mult: float = 3.0) -> float:
    """3 × std часовых лог-доходностей за 20 дней до `at` (только закрытые бары) × цена."""
    hist = last["close"].loc[at - pd.Timedelta(days=20):at - MIN]
    h = hist.resample("1h").last().dropna()
    r = np.log(h).diff().dropna()
    if len(r) < 100:
        return np.nan
    return float(mult * r.std() * hist.iloc[-1])


def price_at(last: pd.DataFrame, t: pd.Timestamp) -> float:
    """Цена в момент t = close последнего бара, закрытого не позже t."""
    s = last["close"].loc[:t - MIN]
    return float(s.iloc[-1]) if len(s) else np.nan


def h1_intents(last, index, start, end, hold=pd.Timedelta(hours=4), min_closure_h=12, lead_min=5,
               contrarian=True) -> tuple[list[Intent], pd.DataFrame]:
    """H1: перед открытием базового рынка — против отклонения last от индекса на начало закрытия."""
    cl = closures(index.loc[:end], 60)
    cl = cl[(cl.minutes >= min_closure_h * 60) & (cl.reopen >= start) & (cl.reopen <= end)]
    out, ev = [], []
    for c in cl.itertuples():
        dec = c.reopen - MIN * lead_min
        p = price_at(last, dec)
        dev = np.log(p / c.index_at_close)
        sd = stop_distance(last, dec)
        fwd = np.log(price_at(last, c.reopen + hold) / last["open"].get(c.reopen, np.nan))
        ev.append({"reopen": c.reopen, "closure_h": c.minutes / 60, "dev_bps": dev * 1e4, "fwd_bps": fwd * 1e4})
        if np.isnan(sd) or dev == 0:
            continue
        side = -int(np.sign(dev)) if contrarian else int(np.sign(dev))
        out.append(Intent(dec, side, c.reopen + hold, sd, "H1"))
    return out, pd.DataFrame(ev)


def ny_sessions(start, end):
    days = pd.date_range(start.tz_convert(NY).normalize(), end.tz_convert(NY).normalize(), freq="D", tz=NY)
    return [d for d in days if d.dayofweek < 5]


def h2_intents(last, start, end, use_filter=True, sig=("08:20", "09:30"), trade=("09:31", "13:25"),
               lookback=20, side_mode="momentum") -> tuple[list[Intent], pd.DataFrame]:
    """H2: импульс от 08:20–09:30 NY к 09:31–13:25 NY. Фильтр: |сигнал| > медианы 20 предыдущих сессий.
    side_mode: momentum | long (базовая линия: всегда лонг) — окно и стоп те же."""
    def at(d, hm):
        h, m = map(int, hm.split(":"))
        return d.replace(hour=h, minute=m).tz_convert("UTC")

    out, ev, hist = [], [], []
    for d in ny_sessions(start - pd.Timedelta(days=40), end):
        t0, t1 = at(d, sig[0]), at(d, sig[1])
        if t0 not in last.index or t1 not in last.index:
            continue
        r = np.log(price_at(last, t1) / last["open"][t0])
        thr = np.median(np.abs(hist[-lookback:])) if len(hist) >= lookback else np.nan
        hist.append(r)
        e_in, e_out = at(d, trade[0]), at(d, trade[1])
        if not (start <= t1 <= end):
            continue
        fwd = np.log(price_at(last, e_out) / last["open"].get(e_in, np.nan)) if e_in in last.index else np.nan
        ev.append({"day": d.date(), "sig_bps": r * 1e4, "thr_bps": thr * 1e4, "fwd_bps": fwd * 1e4})
        if np.isnan(thr) or r == 0:
            continue
        if use_filter and abs(r) <= thr:
            continue
        sd = stop_distance(last, t1)
        if np.isnan(sd):
            continue
        side = int(np.sign(r)) if side_mode == "momentum" else 1
        # решение в 09:30, вход на минуте 09:31 (decision+1)
        out.append(Intent(e_in - MIN, side, e_out, sd, "H2" if side_mode == "momentum" else "long"))
    return out, pd.DataFrame(ev)


def random_sides(intents: list[Intent], seed: int) -> list[Intent]:
    rng = np.random.default_rng(seed)
    return [Intent(i.decision_time, int(rng.choice([-1, 1])), i.exit_time, i.stop_dist, "random") for i in intents]
