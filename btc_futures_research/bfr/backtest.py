"""Событийный бэктест одной позиции в BTCUSDT perpetual.

Хронология одного бара j (open_time[j] .. close_time[j]):
  1. funding: если open_time[j] — время расчёта funding, применяется к позиции, открытой до начала бара;
  2. на открытии исполняются рыночные заявки по решениям, принятым на закрытии бара j-1-extra_delay;
  3. внутри бара проверяются: ликвидация (только при гэпе через цену ликвидации), стоп, лимитная цель.
     Если в одном баре достижимы и стоп, и цель, считаем, что первым сработал стоп (пессимистично);
  4. на закрытии стратегия видит бары <= j и формирует намерения на следующий бар.

Намерения стратегии (DataFrame на тех же индексах):
  entry      +1 / -1 / 0  — открыть позицию, если нет позиции;
  stop_abs   абсолютная цена стопа (или NaN);
  stop_dist  расстояние стопа от цены исполнения (используется, если stop_abs = NaN);
  target     цена лимитной заявки на фиксацию прибыли (или NaN);
  exit       +1 закрыть лонг, -1 закрыть шорт, 0 ничего.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .config import Costs, Risk, Rules


@dataclass
class Result:
    trades: pd.DataFrame
    equity: pd.Series            # капитал на закрытии каждого бара (с переоценкой открытой позиции)
    rejected: list = field(default_factory=list)
    totals: dict = field(default_factory=dict)


def run(df: pd.DataFrame, intents: pd.DataFrame, funding: pd.Series | None,
        costs: Costs = Costs(), rules: Rules = Rules(), risk: Risk = Risk()) -> Result:
    o, h, l, c = (df[k].to_numpy(float) for k in ("open", "high", "low", "close"))
    times = df.index
    n = len(df)
    entry_sig = intents["entry"].to_numpy()
    stop_abs = intents["stop_abs"].to_numpy(float)
    stop_dist = intents["stop_dist"].to_numpy(float)
    target_arr = intents["target"].to_numpy(float)
    exit_sig = intents["exit"].to_numpy()
    d = 1 + costs.extra_delay_bars

    # funding, привязанный к индексу бара (если бар отсутствует — к следующему существующему)
    fund_at = np.zeros(n)
    if funding is not None and len(funding):
        f = funding.loc[times[0]:times[-1]]
        pos = np.searchsorted(times.values, f.index.values)
        ok = pos < n
        np.add.at(fund_at, pos[ok], f.to_numpy(float)[ok])

    mkt_cost = costs.half_spread + costs.slippage
    cash = risk.initial_equity
    side = 0
    qty = entry_px = stop = target = liq = 0.0
    cur: dict = {}
    trades, rejected = [], []
    equity = np.empty(n)
    tot = {"fees": 0.0, "funding": 0.0, "spread_slippage": 0.0}

    def close_pos(j, px_raw, px_fill, reason, maker=False):
        nonlocal cash, side
        fee = qty * px_fill * (costs.maker_fee if maker else costs.taker_fee)
        pnl = side * qty * (px_fill - entry_px)
        cash += pnl - fee
        tot["fees"] += fee
        tot["spread_slippage"] += qty * abs(px_fill - px_raw)
        cur.update(exit_time=times[j], exit_price=px_fill, reason=reason,
                   fees=cur["fees"] + fee,
                   slip=cur["slip"] + qty * abs(px_fill - px_raw))
        cur["gross"] = side * qty * (px_fill - entry_px)
        cur["pnl_net"] = cur["gross"] - cur["fees"] - cur["funding"]
        cur["R"] = cur["pnl_net"] / cur["risk_usd"] if cur["risk_usd"] > 0 else np.nan
        trades.append(dict(cur))
        side = 0

    for j in range(n):
        # 1. funding
        if side != 0 and fund_at[j] != 0.0:
            pay = side * qty * o[j] * fund_at[j]   # лонг платит при положительной ставке
            cash -= pay
            tot["funding"] += pay
            cur["funding"] += pay

        # 2. рыночные заявки по решению на баре k = j - d
        k = j - d
        if k >= 0:
            if side != 0 and exit_sig[k] == side:
                px = o[j] * (1 - side * mkt_cost)
                close_pos(j, o[j], px, "signal_exit")
            if side == 0 and entry_sig[k] != 0:
                s = int(entry_sig[k])
                px = o[j] * (1 + s * mkt_cost)
                stp = stop_abs[k] if not np.isnan(stop_abs[k]) else px - s * stop_dist[k]
                dist = s * (px - stp)
                if not np.isfinite(dist) or dist <= 0:
                    rejected.append((times[j], "цена ушла за стоп до исполнения"))
                else:
                    eq = cash
                    q = risk.risk_per_trade * eq / dist
                    q = min(q, risk.max_leverage * eq / px)
                    q = np.floor(q / rules.step_size + 1e-9) * rules.step_size
                    lq = px * (1 - s / risk.max_leverage + s * rules.maint_margin_rate)
                    if q * px < rules.min_notional:
                        rejected.append((times[j], "объём меньше min_notional"))
                    elif s * (stp - lq) <= 0:
                        rejected.append((times[j], "стоп дальше цены ликвидации"))
                    else:
                        side, qty, entry_px, stop, liq = s, q, px, stp, lq
                        target = target_arr[k]
                        fee = qty * px * costs.taker_fee
                        cash -= fee
                        tot["fees"] += fee
                        tot["spread_slippage"] += qty * abs(px - o[j])
                        cur = dict(entry_time=times[j], signal_time=times[k], side=s, qty=qty,
                                   entry_price=px, stop=stp, target=target, liq=lq,
                                   fees=fee, slip=qty * abs(px - o[j]), funding=0.0,
                                   risk_usd=qty * dist)

        # 3. события внутри бара
        if side != 0:
            gap_liq = (o[j] <= liq) if side == 1 else (o[j] >= liq)
            hit_stop = (l[j] <= stop) if side == 1 else (h[j] >= stop)
            tick = rules.tick_size
            hit_tgt = (not np.isnan(target)) and ((h[j] > target + tick) if side == 1 else (l[j] < target - tick))
            if gap_liq:
                close_pos(j, liq, liq * (1 - side * mkt_cost), "liquidation")
            elif hit_stop:
                raw = min(o[j], stop) if side == 1 else max(o[j], stop)   # гэп через стоп
                close_pos(j, raw, raw * (1 - side * mkt_cost), "stop")
            elif hit_tgt:
                raw = max(o[j], target) if side == 1 else min(o[j], target)
                close_pos(j, raw, raw, "target", maker=True)

        equity[j] = cash + (side * qty * (c[j] - entry_px) if side != 0 else 0.0)

    if side != 0:   # принудительное закрытие на последнем баре
        close_pos(n - 1, c[-1], c[-1] * (1 - side * mkt_cost), "end_of_data")
        equity[-1] = cash
    tr = pd.DataFrame(trades)
    return Result(trades=tr, equity=pd.Series(equity, index=times), rejected=rejected, totals=tot)


def metrics(res: Result, initial: float) -> dict:
    eq = res.equity
    tr = res.trades
    out = {"net_pnl": float(eq.iloc[-1] - initial), "return_pct": float((eq.iloc[-1] / initial - 1) * 100),
           "trades": int(len(tr))}
    peak = eq.cummax()
    dd = eq / peak - 1
    out["max_dd_pct"] = float(dd.min() * 100)
    # длительность самой длинной просадки (от пика до восстановления или конца данных)
    under = dd < 0
    longest, start = pd.Timedelta(0), None
    for t, u in under.items():
        if u and start is None:
            start = t
        elif not u and start is not None:
            longest = max(longest, t - start)
            start = None
    if start is not None:
        longest = max(longest, eq.index[-1] - start)
    out["max_dd_days"] = round(longest / pd.Timedelta(days=1), 1)
    daily = eq.resample("1D").last().dropna().pct_change().dropna()
    out["sharpe_daily_ann"] = float(daily.mean() / daily.std() * np.sqrt(365)) if daily.std() > 0 else 0.0
    if len(tr):
        out["avg_trade_usd"] = float(tr["pnl_net"].mean())
        out["avg_trade_R"] = float(tr["R"].mean())
        out["win_rate_pct"] = float((tr["pnl_net"] > 0).mean() * 100)
        gp, gl = tr.loc[tr.pnl_net > 0, "pnl_net"].sum(), -tr.loc[tr.pnl_net < 0, "pnl_net"].sum()
        out["profit_factor"] = float(gp / gl) if gl > 0 else float("inf")
        out["exit_reasons"] = {str(k): int(v) for k, v in tr["reason"].value_counts().items()}
        out["avg_hold_hours"] = float(((tr.exit_time - tr.entry_time) / pd.Timedelta(hours=1)).mean())
    else:
        out.update(avg_trade_usd=0.0, avg_trade_R=0.0, win_rate_pct=0.0, profit_factor=0.0)
    out.update({k: round(v, 2) for k, v in res.totals.items()})
    out["rejected_orders"] = len(res.rejected)
    return out
