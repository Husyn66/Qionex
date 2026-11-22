"""Исследовательский конвейер по PREREGISTRATION.md: данные → проверка → подбор на dev → holdout → вердикт."""
from __future__ import annotations

import itertools
import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import config as C
from .backtest import metrics, run
from .data import load_funding, load_klines, validate_funding, validate_klines
from .indicators import atr, confirmed_pivots, repainting_zigzag
from .strategies import buy_and_hold, flat, h1_trend, h2_pivot_reversion, random_entries

GRID = {
    "H1_simple": (h1_trend, {"n": [24, 48, 96, 168], "k": [2, 3]}, None),
    "H1_adaptive": (h1_trend, {"n": [24, 48, 96, 168], "k": [2, 3], "er_thr": [0.25, 0.35]}, None),
    "H2_simple": (h2_pivot_reversion, {"lr": [(5, 2), (5, 3), (10, 3), (10, 5)]}, None),
    "H2_adaptive": (h2_pivot_reversion, {"lr": [(5, 2), (5, 3), (10, 3), (10, 5)], "er_thr": [0.25, 0.35]}, None),
}
MIN_DEV_TRADES = 50
N_RANDOM = 50


def _call(fn, params, df):
    p = dict(params)
    if "lr" in p:
        p["left"], p["right"] = p.pop("lr")
    return fn(df, **p)


def _bt(df, intents, funding, start, end, costs):
    sl = slice(start, end)
    return run(df.loc[sl], intents.loc[sl], funding, costs, C.Rules(), C.Risk())


def _neighbors(grid: dict, params: dict):
    keys = list(grid)
    out = []
    for key in keys:
        vals = grid[key]
        i = vals.index(params[key])
        for j in (i - 1, i + 1):
            if 0 <= j < len(vals):
                q = dict(params)
                q[key] = vals[j]
                out.append(q)
    return out


def _period_table(res, freq="6MS"):
    eq = res.equity
    rows = []
    for start, chunk in eq.groupby(pd.Grouper(freq=freq)):
        if len(chunk) < 2:
            continue
        prev = eq.loc[:start].iloc[:-1]
        base = prev.iloc[-1] if len(prev) else C.Risk().initial_equity
        dd = (chunk / np.maximum.accumulate(np.r_[base, chunk.to_numpy()])[1:] - 1).min()
        tr = res.trades
        n_tr = int(((tr.entry_time >= chunk.index[0]) & (tr.entry_time <= chunk.index[-1])).sum()) if len(tr) else 0
        rows.append({"period": f"{start:%Y-%m}", "return_pct": round((chunk.iloc[-1] / base - 1) * 100, 2),
                     "max_dd_pct": round(dd * 100, 2), "trades": n_tr})
    return rows


def pivot_examples(df, left, right, start, k=6):
    """Конкретные примеры: время экстремума, время подтверждения и цена, по которой реально можно войти."""
    a = atr(df, 14)
    p = confirmed_pivots(df, left, right, C.BAR)
    p = p[p.pivot_time >= start]
    p = p[p.confirm_idx + 1 < len(df)]
    ex = p.iloc[np.linspace(0, len(p) - 1, k).astype(int)] if len(p) >= k else p
    rows = []
    for r in ex.itertuples():
        entry_open = df["open"].iat[r.confirm_idx + 1]
        rows.append({"kind": r.kind, "pivot_time": str(r.pivot_time), "pivot_price": r.price,
                     "confirm_time": str(r.confirm_time), "tradable_time": str(r.tradable_time),
                     "first_tradable_open": entry_open,
                     "lost_move_atr": round(abs(entry_open - r.price) / a.iat[r.confirm_idx], 2)})
    # статистика по всем меткам: насколько далеко ушла цена до момента, когда метку можно использовать
    ok = p[p.confirm_idx + 1 < len(df)]
    lost = (df["open"].to_numpy()[ok.confirm_idx + 1] - ok.price.to_numpy())
    lost = np.abs(lost) / a.to_numpy()[ok.confirm_idx]
    return rows, {"pivots": int(len(ok)), "median_lost_move_atr": round(float(np.nanmedian(lost)), 2),
                  "mean_lost_move_atr": round(float(np.nanmean(lost)), 2)}


def illusion_check(df, funding, left, right, start, end):
    """Сколько «зарабатывает» та же H2, если входить по цене экстремума в момент экстремума (недостижимо)
    по сравнению с честным входом после подтверждения. Разница — цена заглядывания в будущее."""
    honest = h2_pivot_reversion(df, left, right)
    cheat = flat(df)
    p = confirmed_pivots(df, left, right, C.BAR)
    for r in p.itertuples():
        src = honest.iloc[r.confirm_idx]
        if src.entry != 0 and r.pivot_idx >= 1:
            # входим «на открытии бара экстремума» — информация с будущих right баров
            row = cheat.index[r.pivot_idx - 1]
            cheat.loc[row, ["entry", "stop_abs", "target"]] = [src.entry, src.stop_abs, src.target]
    zero = C.Costs()
    return (metrics(_bt(df, honest, funding, start, end, zero), C.Risk().initial_equity),
            metrics(_bt(df, cheat, funding, start, end, zero), C.Risk().initial_equity))


def research(data_dir: Path, out_dir: Path, dev_start=C.DEV_START, dev_end=C.DEV_END,
             holdout_start=C.HOLDOUT_START, log=print) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    raw = load_klines(data_dir)
    df, drep = validate_klines(raw, C.BAR)
    fund = load_funding(data_dir)
    frep = validate_funding(fund, df.index[0], df.index[-1])
    funding = fund["rate"]
    end = df.index[-1]
    log(f"данные: {drep['start']} .. {drep['end']}, баров {drep['rows_clean']}, пропусков {drep['missing_bars']}")
    if df.index[0] > dev_start + pd.Timedelta(days=31) or end < holdout_start + pd.Timedelta(days=90):
        raise RuntimeError("загруженный период не покрывает разбиение из PREREGISTRATION.md")
    mf = Path(data_dir) / "manifest.json"
    source = (f"реальные данные, {json.loads(mf.read_text())['source']} (manifest.json, SHA256 проверен)"
              if mf.exists() else "ИСТОЧНИК НЕ ПОДТВЕРЖДЁН: нет manifest.json от команды download")
    report = {"source": source, "data": drep, "funding": frep, "split": {"dev": [str(dev_start), str(dev_end)],
                                                     "holdout": [str(holdout_start), str(end)]},
              "variants": {}}
    base, stress = C.Costs(), C.Costs().stressed()
    init = C.Risk().initial_equity

    for name, (fn, grid, _) in GRID.items():
        keys = list(grid)
        rows, cache = [], {}
        for combo in itertools.product(*grid.values()):
            params = dict(zip(keys, combo))
            it = _call(fn, params, df)
            m = metrics(_bt(df, it, funding, dev_start, dev_end, base), init)
            cache[json.dumps(params, default=list)] = (it, m)
            rows.append({"params": params, **{k: m[k] for k in ("return_pct", "trades", "sharpe_daily_ann",
                                                                 "max_dd_pct", "profit_factor")}})
        eligible = [r for r in rows if r["trades"] >= MIN_DEV_TRADES]
        if not eligible:
            report["variants"][name] = {"dev_grid": rows, "selected": None, "note": "нет конфигураций с ≥50 сделок"}
            continue
        best = max(eligible, key=lambda r: r["sharpe_daily_ann"])
        params = best["params"]
        it = cache[json.dumps(params, default=list)][0]
        neigh = []
        for q in _neighbors(grid, params):
            m = cache[json.dumps(q, default=list)][1]
            neigh.append({"params": q, "dev_return_pct": round(m["return_pct"], 2), "trades": m["trades"]})
        robust = sum(r["dev_return_pct"] > 0 for r in neigh) / max(1, len(neigh))
        dev_m = metrics(_bt(df, it, funding, dev_start, dev_end, base), init)
        hb = _bt(df, it, funding, holdout_start, end, base)
        hs = _bt(df, it, funding, holdout_start, end, stress)
        hb_m, hs_m = metrics(hb, init), metrics(hs, init)
        dev_stress_m = metrics(_bt(df, it, funding, dev_start, dev_end, stress), init)
        # случайная базовая линия той же частоты на holdout
        n_bars = len(df.loc[holdout_start:end])
        hold_h = hb_m.get("avg_hold_hours", 24) or 24
        prob = hb_m["trades"] / max(1, n_bars - hb_m["trades"] * hold_h) if hb_m["trades"] else 0.001
        rnd = [metrics(_bt(df, random_entries(df, max(prob, 1e-4), s), funding, holdout_start, end, base),
                       init)["net_pnl"] for s in range(N_RANDOM)]
        periods = _period_table(_bt(df, it, funding, dev_start, end, base))
        hold_periods = [p for p in periods if pd.Timestamp(p["period"] + "-01", tz="UTC") >= holdout_start]
        regime_tr = None
        if (it["regime"] != "").any() and len(hb.trades):
            regs = it["regime"].reindex(hb.trades.signal_time).to_numpy()
            regime_tr = hb.trades.assign(regime=regs).groupby("regime")["pnl_net"].agg(["count", "sum", "mean"]).round(2).to_dict("index")
        crit = {
            "1_holdout_base_positive_pf_ge_1.10": hb_m["net_pnl"] > 0 and hb_m["profit_factor"] >= 1.10,
            "2_holdout_stress_positive": hs_m["net_pnl"] > 0,
            "3_holdout_trades_ge_30": hb_m["trades"] >= 30,
            "4_dev_neighbors_positive_ge_70pct": robust >= 0.70,
            "5_beats_random_median": hb_m["net_pnl"] > float(np.median(rnd)),
            "6_no_halfyear_dd_over_25pct": all(p["max_dd_pct"] > -25 for p in hold_periods),
        }
        report["variants"][name] = {
            "selected": params, "dev": dev_m, "dev_stress": dev_stress_m, "holdout_base": hb_m,
            "holdout_stress": hs_m, "neighbors": neigh, "neighbors_positive_share": round(robust, 2),
            "random_baseline_holdout": {"median_net": round(float(np.median(rnd)), 2),
                                        "p90_net": round(float(np.percentile(rnd, 90)), 2), "runs": N_RANDOM},
            "periods": periods, "holdout_trades_by_regime": regime_tr,
            "criteria": crit, "edge": all(crit.values()), "dev_grid": rows,
        }
        log(f"{name}: {params} dev {dev_m['return_pct']:.1f}% | holdout {hb_m['return_pct']:.1f}% "
            f"/ стресс {hs_m['return_pct']:.1f}% | критерии {sum(crit.values())}/6")

    report["baselines"] = {}
    for bname, it in (("flat", flat(df)), ("buy_and_hold_1x", buy_and_hold(df.loc[holdout_start:]))):
        risk = C.Risk(risk_per_trade=1.0, max_leverage=1.0)
        r = run(df.loc[holdout_start:end], it.loc[holdout_start:end], funding, base, C.Rules(), risk)
        report["baselines"][bname] = metrics(r, init)
    rows, stat = pivot_examples(df, 5, 2, holdout_start)
    honest, cheat = illusion_check(df, funding, 5, 2, holdout_start, end)
    report["pivots"] = {"examples_left5_right2": rows, "stats": stat,
                        "illusion_check_holdout": {"honest_entry_after_confirm": honest,
                                                   "impossible_entry_at_extreme": cheat}}
    z = repainting_zigzag(df.loc[holdout_start:], 0.03)
    zz = z.iloc[:-1]
    report["pivots"]["zigzag_3pct_delay_bars_median"] = float((zz.known_idx - zz.pivot_idx).median()) if len(zz) else None
    report["edge_found"] = any(v.get("edge") for v in report["variants"].values())
    (out_dir / "results.json").write_text(json.dumps(report, indent=1, default=str, ensure_ascii=False))
    (out_dir / "report.md").write_text(render_md(report), encoding="utf-8")
    (out_dir / "verdict.json").write_text(json.dumps(
        {"edge_found": report["edge_found"], "trading_enabled": False,
         "variants": {k: v.get("edge", False) for k, v in report["variants"].items()}}, indent=1))
    return report


def _fmt(m: dict) -> str:
    return (f"| {m['return_pct']:.2f}% | {m['net_pnl']:.0f} | {m['trades']} | {m.get('avg_trade_usd', 0):.2f} | "
            f"{m.get('avg_trade_R', 0):.3f} | {m.get('win_rate_pct', 0):.1f}% | {m.get('profit_factor', 0):.2f} | "
            f"{m['max_dd_pct']:.2f}% | {m['max_dd_days']} | {m['sharpe_daily_ann']:.2f} | "
            f"{m.get('fees', 0):.0f} / {m.get('spread_slippage', 0):.0f} / {m.get('funding', 0):.0f} |")


HDR = ("| Срез | Доходность | P&L, USDT | Сделок | Ср. сделка, USDT | Ср. R | Доля прибыльных | PF | Макс. просадка | "
       "Дней в просадке | Sharpe | Комиссии / спред+проск. / funding |\n|" + "---|" * 12)


def render_md(r: dict) -> str:
    L = ["# Отчёт: BTCUSDT perpetual, 1h", "",
         f"**Вывод: {'преимущество обнаружено (см. ограничения)' if r['edge_found'] else 'преимущество не обнаружено'}.** "
         "Реальная торговля отключена в любом случае.", "",
         "## Данные", "", f"Источник: {r['source']}", "", "```", json.dumps(r["data"], indent=1, ensure_ascii=False),
         json.dumps(r["funding"], indent=1, ensure_ascii=False), "```",
         f"Разбиение: dev {r['split']['dev']}, holdout {r['split']['holdout']}.", "",
         "Допущения (не из данных): комиссии VIP0 0.05%/0.02%, половина спреда 0.5 б.п., проскальзывание 1 б.п., "
         "mark price = open бара, правила лота/тика/маржи — на текущие значения. "
         "Стресс: комиссии ×1.5, спред ×3, проскальзывание ×5, исполнение на 1 бар позже.", ""]
    for name, v in r["variants"].items():
        L += [f"## {name}", ""]
        if not v.get("selected"):
            L += [v.get("note", ""), ""]
            continue
        L += [f"Выбрано на dev: `{v['selected']}`", "", HDR]
        for lab, key in (("dev, база", "dev"), ("dev, стресс", "dev_stress"), ("holdout, база", "holdout_base"),
                         ("holdout, стресс", "holdout_stress")):
            L.append(f"| {lab} " + _fmt(v[key]))
        L += ["", f"Случайный вход (holdout, {v['random_baseline_holdout']['runs']} прогонов): медиана "
              f"{v['random_baseline_holdout']['median_net']} USDT, 90-й перцентиль {v['random_baseline_holdout']['p90_net']}.",
              "", f"Чувствительность (соседи на dev, доля прибыльных {v['neighbors_positive_share']}):", ""]
        L += [f"- `{n['params']}` → {n['dev_return_pct']}% ({n['trades']} сделок)" for n in v["neighbors"]]
        L += ["", "По полугодиям (база, весь период):", "", "| Период | Доходность | Макс. просадка | Сделок |", "|---|---|---|---|"]
        L += [f"| {p['period']} | {p['return_pct']}% | {p['max_dd_pct']}% | {p['trades']} |" for p in v["periods"]]
        if v.get("holdout_trades_by_regime"):
            L += ["", f"Сделки holdout по режиму на момент сигнала: `{v['holdout_trades_by_regime']}`"]
        L += ["", "Критерии:", ""] + [f"- {'✅' if ok else '❌'} {k}" for k, ok in v["criteria"].items()]
        L += ["", f"**{name}: {'преимущество есть' if v['edge'] else 'преимущество не обнаружено'}**", ""]
    L += ["## Базовые линии (holdout, базовые расходы)", "", HDR]
    for k, m in r["baselines"].items():
        L.append(f"| {k} " + _fmt(m))
    p = r["pivots"]
    L += ["", "## Метки High/Low: два времени", "",
          "Подтверждение = закрытие бара экстремума + right баров (close_time .59.999 округлён до часа).", "",
          "| Тип | Время экстремума | Цена | Подтверждено (закрытие бара) | Первое исполнение | Цена открытия | Упущено, ATR |",
          "|---|---|---|---|---|---|---|"]
    L += [f"| {e['kind']} | {e['pivot_time']} | {e['pivot_price']} | {e['confirm_time']} | {e['tradable_time']} | "
          f"{e['first_tradable_open']} | {e['lost_move_atr']} |" for e in p["examples_left5_right2"]]
    h, c = p["illusion_check_holdout"]["honest_entry_after_confirm"], p["illusion_check_holdout"]["impossible_entry_at_extreme"]
    L += ["", f"Статистика по меткам: {p['stats']}.",
          f"ZigZag 3% (TradingView-подобный): медиана задержки между нарисованной вершиной и моментом, когда она стала известна — "
          f"{p['zigzag_3pct_delay_bars_median']} баров; последняя вершина перерисовывается.", "",
          f"Иллюзия заглядывания вперёд (H2 5/2, holdout): честный вход после подтверждения {h['return_pct']:.2f}% "
          f"({h['trades']} сделок) против недостижимого входа в момент экстремума {c['return_pct']:.2f}% ({c['trades']} сделок).", ""]
    return "\n".join(L)
