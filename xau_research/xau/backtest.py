"""Бэктест сделок с заданным временным окном на 1m-данных XAUUSDT.

Стратегия передаёт список намерений Intent(decision_time, side, exit_time, stop_dist, tag), сформированных
только по данным до decision_time (проверяется тестом на усечение). Движок:
  * вход рыночной заявкой на открытии минуты decision_time + 1 мин (+ задержка в стрессе);
  * цена входа/выхода = open ± (половина спреда + проскальзывание);
  * частичное исполнение: за минуту берётся не более `participation` × объём минуты; остаток входа
    не догоняется, а остаток выхода исполняется в следующие минуты;
  * защитный стоп срабатывает по 1m mark price (как STOP_MARKET с workingType=MARK_PRICE);
    исполнение — по худшей из цены стопа и last close этой минуты (в стрессе — по last low/high);
    если mark за минуту нет, срабатывание проверяется по last price, и это помечается;
  * funding — реальные ставки, если позиция открыта в момент расчёта, со знаком позиции, по mark price;
  * комиссия taker на вход и выход.
Капитал для расчёта размера фиксирован (без реинвестирования), чтобы сделки были сопоставимы.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np
import pandas as pd

MIN = pd.Timedelta(minutes=1)


@dataclass(frozen=True)
class Intent:
    decision_time: pd.Timestamp
    side: int
    exit_time: pd.Timestamp
    stop_dist: float
    tag: str = ""


@dataclass(frozen=True)
class Costs:
    taker_fee: float = 0.0005     # ДОПУЩЕНИЕ, ставку аккаунта сверить через GET /fapi/v1/commissionRate
    half_spread: float = 0.0      # подставляется оценкой по aggTrades (dev)
    slippage: float = 0.00002     # ДОПУЩЕНИЕ: 0.2 б.п. для небольшой рыночной заявки
    delay_min: int = 0
    participation: float = 0.10
    stop_fill: str = "close"      # close | extreme

    def stressed(self) -> "Costs":
        return replace(self, half_spread=self.half_spread * 3, slippage=self.slippage * 3,
                       delay_min=self.delay_min + 1, participation=self.participation / 2, stop_fill="extreme")


@dataclass(frozen=True)
class Account:
    equity: float = 10_000.0
    risk_frac: float = 0.005
    max_leverage: float = 3.0
    qty_step: float = 0.001       # ДОПУЩЕНИЕ: сверить LOT_SIZE.stepSize в exchangeInfo
    min_notional: float = 5.0     # ДОПУЩЕНИЕ: сверить MIN_NOTIONAL.notional в exchangeInfo


def simulate(intents: list[Intent], last: pd.DataFrame, mark: pd.DataFrame, funding: pd.Series,
             costs: Costs = Costs(), acct: Account = Account()) -> pd.DataFrame:
    lo, lh, ll, lc, lv = (last[c] for c in ("open", "high", "low", "close", "volume"))
    mk_o = mark["open"]
    rows = []
    mc = costs.half_spread + costs.slippage
    for it in intents:
        t = it.decision_time + MIN * (1 + costs.delay_min)
        rec = {"tag": it.tag, "decision_time": it.decision_time, "side": it.side, "entry_time": t,
               "status": "", "flags": []}
        if t not in lo.index or it.exit_time <= t:
            rows.append({**rec, "status": "нет данных на минуте входа"})
            continue
        px = lo[t] * (1 + it.side * mc)
        want = min(acct.risk_frac * acct.equity / it.stop_dist, acct.max_leverage * acct.equity / px)
        got = min(want, costs.participation * lv[t])
        qty = np.floor(got / acct.qty_step + 1e-9) * acct.qty_step
        if qty * px < acct.min_notional or qty <= 0:
            rows.append({**rec, "status": "не исполнено: мало объёма или ниже min_notional"})
            continue
        if qty < want - acct.qty_step:
            rec["flags"].append(f"частичный вход {qty / want:.0%}")
        stop = px - it.side * it.stop_dist
        fee = qty * px * costs.taker_fee
        funding_paid = 0.0
        w = last.loc[t:it.exit_time - MIN]
        mw = mark.reindex(w.index)
        no_mark = mw["low"].isna().to_numpy()
        trig_lo = np.where(no_mark, w["low"].to_numpy(), mw["low"].to_numpy())    # без mark — по last
        trig_hi = np.where(no_mark, w["high"].to_numpy(), mw["high"].to_numpy())
        if no_mark.any():
            rec["flags"].append(f"нет mark {int(no_mark.sum())} мин")
        hits = np.flatnonzero(trig_lo <= stop if it.side == 1 else trig_hi >= stop)
        exit_px, exit_t, reason = None, None, "time"
        if len(hits):
            m = w.index[hits[0]]
            ref = (ll[m] if it.side == 1 else lh[m]) if costs.stop_fill == "extreme" else lc[m]
            raw = min(stop, ref) if it.side == 1 else max(stop, ref)
            exit_px, exit_t, reason = raw * (1 - it.side * mc), m, "stop"
        # funding в моменты расчёта, пока позиция открыта (вход < ft <= выход)
        end_t = exit_t if exit_t is not None else it.exit_time
        for ft, rate in funding.loc[t + pd.Timedelta(seconds=1):end_t].items():
            ref = mk_o.get(ft, lo.get(ft, np.nan))
            if not np.isnan(ref):
                funding_paid += it.side * qty * ref * rate
        if exit_px is None:
            # выход по времени: частичное исполнение растягивается на следующие минуты
            remaining, value, m = qty, 0.0, it.exit_time
            tries = 0
            while remaining > 1e-12 and tries < 60:
                if m in lo.index:
                    part = min(remaining, max(costs.participation * lv[m], 0.0))
                    if part > 0:
                        value += part * lo[m] * (1 - it.side * mc)
                        remaining -= part
                m += MIN
                tries += 1
            if remaining > 1e-12:
                rec["flags"].append("выход не исполнен за 60 мин — закрыт по последней цене")
                value += remaining * lc.loc[:m].iloc[-1] * (1 - it.side * mc)
            if tries > 1:
                rec["flags"].append(f"выход растянут на {tries} мин")
            exit_px, exit_t = value / qty, m - MIN
        fee += qty * exit_px * costs.taker_fee
        gross = it.side * qty * (exit_px - px)
        spread_cost = qty * (lo[t] * mc + exit_px * mc)
        rows.append({**rec, "status": "ok", "qty": qty, "entry_price": px, "stop": stop, "exit_time": exit_t,
                     "exit_price": exit_px, "reason": reason, "gross": gross, "fees": fee,
                     "funding": funding_paid, "spread_slip": spread_cost,
                     "pnl": gross - fee - funding_paid, "risk_usd": qty * it.stop_dist,
                     "R": (gross - fee - funding_paid) / (qty * it.stop_dist)})
    df = pd.DataFrame(rows)
    if len(df):
        df["notes"] = df.pop("flags").apply(lambda x: "; ".join(x))
    return df


def summarize(tr: pd.DataFrame, equity: float = 10_000.0) -> dict:
    ok = tr[tr.status == "ok"] if len(tr) else tr
    out = {"intents": int(len(tr)), "trades": int(len(ok)),
           "not_filled": int((tr.status != "ok").sum()) if len(tr) else 0}
    if not len(ok):
        return {**out, "net_pnl": 0.0, "return_pct": 0.0}
    pnl = ok.pnl.to_numpy()
    eq = equity + np.cumsum(pnl)
    peak = np.maximum.accumulate(np.r_[equity, eq])[1:]
    dd = eq / peak - 1
    # длительность просадки в днях (по времени выхода)
    t = pd.to_datetime(ok.exit_time).to_numpy()
    longest, start = pd.Timedelta(0), None
    for i in range(len(eq)):
        if dd[i] < 0 and start is None:
            start = t[i - 1] if i > 0 else t[i]
        elif dd[i] >= 0 and start is not None:
            longest = max(longest, pd.Timestamp(t[i]) - pd.Timestamp(start))
            start = None
    if start is not None:
        longest = max(longest, pd.Timestamp(t[-1]) - pd.Timestamp(start))
    srt = np.sort(pnl)
    k = max(1, int(np.ceil(len(pnl) * 0.10)))
    out.update({
        "net_pnl": round(float(pnl.sum()), 2), "return_pct": round(float(pnl.sum() / equity * 100), 3),
        "avg_trade": round(float(pnl.mean()), 3), "median_trade": round(float(np.median(pnl)), 3),
        "avg_R": round(float(ok.R.mean()), 4),
        "t_stat": round(float(pnl.mean() / (pnl.std(ddof=1) / np.sqrt(len(pnl)))), 2) if len(pnl) > 2 and pnl.std() > 0 else 0.0,
        "win_rate_pct": round(float((pnl > 0).mean() * 100), 1),
        "pnl_p05_p25_p50_p75_p95": [round(float(x), 2) for x in np.percentile(pnl, [5, 25, 50, 75, 95])],
        "worst": round(float(srt[0]), 2), "best": round(float(srt[-1]), 2),
        "net_without_best_10pct": round(float(srt[:-k].sum()), 2),
        "max_dd_pct": round(float(dd.min() * 100), 3), "max_dd_days": round(longest / pd.Timedelta(days=1), 1),
        "gross": round(float(ok.gross.sum()), 2), "fees": round(float(ok.fees.sum()), 2),
        "funding": round(float(ok.funding.sum()), 2), "spread_slip": round(float(ok.spread_slip.sum()), 2),
        "stops": int((ok.reason == "stop").sum()),
        "flagged": int((ok["notes"] != "").sum()),
    })
    return out
