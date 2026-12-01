"""Исследование XAUUSDT по PREREGISTRATION.md. Запуск: python -m xau.research"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from .backtest import Costs, simulate, summarize
from .data import audit_bars, closures, load_funding, load_kind, spread_estimate
from .strategies import h1_intents, h2_intents, random_sides

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "XAUUSDT"
OUT = ROOT / "reports"
DEV = (pd.Timestamp("2025-12-25", tz="UTC"), pd.Timestamp("2026-07-31 23:59", tz="UTC"))
HOLD = (pd.Timestamp("2026-08-01", tz="UTC"), pd.Timestamp("2026-11-30 23:59", tz="UTC"))
FEES = [0.0002, 0.0004, 0.0005, 0.0007]
N_RANDOM = 200


def _sim(intents, d, costs):
    return simulate(intents, d["last"], d["mark"], d["funding"], costs)


def _monthly(tr):
    ok = tr[tr.status == "ok"]
    if not len(ok):
        return {}
    g = ok.groupby(pd.to_datetime(ok.entry_time).dt.strftime("%Y-%m"))["pnl"]
    return {k: [int(c), round(float(s), 2)] for k, c, s in zip(g.sum().index, g.count(), g.sum())}


def evaluate(name, make, d, base, log):
    """make(start, end) -> (intents, events)."""
    res = {}
    for lab, (s, e) in (("dev", DEV), ("holdout", HOLD)):
        ints, ev = make(s, e)
        tb, ts = _sim(ints, d, base), _sim(ints, d, base.stressed())
        r = {"events": int(len(ev)), "base": summarize(tb), "stress": summarize(ts),
             "monthly_base": _monthly(tb) if len(tb) else {}}
        if len(ev) and ev["fwd_bps"].notna().sum() > 2:
            x = ev.dropna()
            key = "dev_bps" if "dev_bps" in x else "sig_bps"
            r["corr_signal_forward"] = round(float(np.corrcoef(x[key], x["fwd_bps"])[0, 1]), 3)
        r["fee_sensitivity"] = {f"{f * 100:.2f}%": summarize(_sim(ints, d, Costs(**{**base.__dict__, "taker_fee": f})))
                                ["net_pnl"] for f in FEES}
        if ints:
            rnd = [summarize(_sim(random_sides(ints, k), d, base))["net_pnl"] for k in range(N_RANDOM)]
            r["random_side"] = {"median": round(float(np.median(rnd)), 2), "p95": round(float(np.percentile(rnd, 95)), 2),
                                "share_random_better": round(float(np.mean(np.array(rnd) >= r["base"]["net_pnl"])), 3)}
        res[lab] = r
        log(f"{name} {lab}: событий {len(ev)}, сделок {r['base']['trades']}, "
            f"база {r['base']['net_pnl']} / стресс {r['stress']['net_pnl']} USDT")
        res[f"_{lab}_trades"] = tb
    return res


def gap_stress(make, d, base, seed=0):
    """Разрывы данных: удаляем 2 % случайных минут и 3-часовой блок каждую неделю из last и mark."""
    rng = np.random.default_rng(seed)
    last = d["last"]
    keep = rng.random(len(last)) > 0.02
    idx = last.index[keep]
    blocks = pd.date_range(last.index[0], last.index[-1], freq="7D") + pd.Timedelta(hours=int(rng.integers(0, 160)))
    for b in blocks:
        idx = idx[(idx < b) | (idx >= b + pd.Timedelta(hours=3))]
    dd = {"last": last.loc[idx], "mark": d["mark"].loc[d["mark"].index.intersection(idx)], "funding": d["funding"]}
    out = {}
    for lab, (s, e) in (("dev", DEV), ("holdout", HOLD)):
        ints, _ = make(s, e)        # сигналы считаются по полным данным; разрывы мешают исполнению
        tr = simulate(ints, dd["last"], dd["mark"], dd["funding"], base)
        sm = summarize(tr)
        out[lab] = {"net_pnl": sm["net_pnl"], "trades": sm["trades"], "not_filled": sm["not_filled"],
                    "flagged": sm.get("flagged", 0)}
    return out


def verdict_h(res, min_hold_events, min_hold_trades):
    dv, ho = res["dev"], res["holdout"]
    refuted = []
    if dv["base"]["trades"] == 0 or dv["base"].get("avg_trade", 0) <= 0:
        refuted.append("средний результат сделки на dev ≤ 0")
    if "corr_signal_forward" in dv and dv["corr_signal_forward"] is not None and res.get("_h1") and dv["corr_signal_forward"] >= 0:
        refuted.append("на dev корреляция отклонения с последующей доходностью ≥ 0")
    if ho["base"]["trades"] >= min_hold_trades and ho["base"]["net_pnl"] <= 0:
        refuted.append("holdout ≤ 0 при базовых расходах")
    if ho["base"]["trades"] >= min_hold_trades and ho["stress"]["net_pnl"] <= 0:
        refuted.append("holdout ≤ 0 при стресс-расходах")
    if refuted:
        return "нет доказанного преимущества", refuted
    if ho["events"] < min_hold_events or ho["base"]["trades"] < min_hold_trades:
        return "преимущество требует более долгой проверки", ["мало событий в holdout"]
    if ho["base"].get("net_without_best_10pct", 0) <= 0 or dv["stress"]["net_pnl"] <= 0:
        return "преимущество требует более долгой проверки", ["результат держится на лучших сделках или не выдерживает стресс на dev"]
    return "можно продолжать paper trading", []


def main(log=print):
    OUT.mkdir(exist_ok=True)
    last = load_kind(DATA, "klines")
    mark = load_kind(DATA, "markPriceKlines")
    index = load_kind(DATA, "indexPriceKlines")
    fund = load_funding(DATA)
    d = {"last": last, "mark": mark, "funding": fund["rate"]}
    n_files = sum(1 for _ in DATA.rglob("*.zip"))
    rep = {"source": f"https://data.binance.vision (через S3-листинг s3-ap-northeast-1.amazonaws.com/data.binance.vision), "
                     f"{n_files} zip-файлов, SHA256 каждого проверен при загрузке",
           "audit": [audit_bars(x, n) for x, n in ((last, "last 1m"), (mark, "mark 1m"), (index, "index 1m"))],
           "funding": {"rows": len(fund), "start": str(fund.index[0]), "end": str(fund.index[-1]),
                       "interval_hours": {str(k): int(v) for k, v in fund.funding_interval_hours.value_counts().items()},
                       "mean_rate_per_period": float(fund.rate.mean()),
                       "annualized_long_pays_pct": round(float(fund.rate.mean() * 6 * 365 * 100), 2),
                       "min": float(fund.rate.min()), "max": float(fund.rate.max())}}
    cl = closures(index, 60)
    rep["index_closures"] = {"count": len(cl), "last_closure_start": str(cl.start.max()),
                             "last_closure_reopen": str(cl.reopen.max()),
                             "weekend_closures_ge12h": int((cl.minutes >= 720).sum())}
    # спред: только по дням dev
    sp = spread_estimate(DATA)
    sp_dev = sp[pd.to_datetime(sp.day, utc=True) <= DEV[1]] if len(sp) else sp
    if len(sp_dev):
        half = float(sp_dev.median_spread_bps.median()) / 2 / 1e4
        rep["spread_estimate"] = {"days": len(sp_dev), "median_spread_bps": round(half * 2e4, 3),
                                  "p90_of_daily_p90_bps": round(float(sp_dev.p90_spread_bps.quantile(.9)), 3),
                                  "median_trade_usdt": round(float(sp_dev.median_trade_usdt.median()), 1),
                                  "per_day": sp.round(3).to_dict("records")}
    else:
        half = 0.00005
        rep["spread_estimate"] = {"note": "нет aggTrades — использовано ДОПУЩЕНИЕ: половина спреда 0.5 б.п."}
    base = Costs(half_spread=half)
    rep["costs_base"], rep["costs_stress"] = base.__dict__, base.stressed().__dict__

    H = {
        "H1_weekend_reversion": lambda s, e: h1_intents(last, index, s, e),
        "H2_ny_momentum_filtered": lambda s, e: h2_intents(last, s, e, use_filter=True),
        "H2_ny_momentum_unfiltered": lambda s, e: h2_intents(last, s, e, use_filter=False),
        "BASE_long_same_window_filtered": lambda s, e: h2_intents(last, s, e, use_filter=True, side_mode="long"),
    }
    rep["hypotheses"] = {}
    for name, make in H.items():
        r = evaluate(name, make, d, base, log)
        r["gap_stress"] = gap_stress(make, d, base)
        if name.startswith("H1"):
            r["_h1"] = True
            v, why = verdict_h(r, 10, 10)
        elif name.startswith("H2"):
            v, why = verdict_h(r, 40, 40)
        else:
            v, why = "базовая линия", []
        r["verdict"], r["verdict_reasons"] = v, why
        for lab in ("dev", "holdout"):
            tr = r.pop(f"_{lab}_trades")
            if len(tr):
                tr.to_csv(OUT / f"trades_{name}_{lab}.csv", index=False)
        r.pop("_h1", None)
        rep["hypotheses"][name] = r
    # чувствительность (только dev, для отчёта, НЕ для выбора)
    sens = {}
    for hold in (1, 2, 4, 8):
        ints, _ = h1_intents(last, index, *DEV, hold=pd.Timedelta(hours=hold))
        sens[f"H1 hold={hold}h"] = summarize(_sim(ints, d, base))["net_pnl"]
    for lb in (10, 20, 40):
        for ex in ("12:25", "13:25", "14:25"):
            ints, _ = h2_intents(last, *DEV, lookback=lb, trade=("09:31", ex))
            sens[f"H2 lookback={lb} exit={ex}"] = summarize(_sim(ints, d, base))["net_pnl"]
    rep["sensitivity_dev"] = sens
    rep["baseline_no_trade"] = {"net_pnl": 0.0}
    order = {"нет доказанного преимущества": 0, "преимущество требует более долгой проверки": 1,
             "можно продолжать paper trading": 2}
    vs = [v["verdict"] for k, v in rep["hypotheses"].items() if k.startswith("H")]
    rep["overall"] = max(vs, key=lambda v: order[v])
    (OUT / "results.json").write_text(json.dumps(rep, indent=1, default=str, ensure_ascii=False))
    (OUT / "verdict.json").write_text(json.dumps({"overall": rep["overall"], "live_trading_enabled": False,
                                                  "per_hypothesis": {k: v["verdict"] for k, v in rep["hypotheses"].items()}},
                                                 indent=1, ensure_ascii=False))
    log("ИТОГ: " + rep["overall"])
    return rep


if __name__ == "__main__":
    main()
