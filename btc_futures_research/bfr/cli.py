"""Командная строка исследования. Реальных заявок этот пакет не отправляет и ключей не читает.

  python -m bfr.cli download   --start 2020-01-01            # реальные данные с data.binance.vision
  python -m bfr.cli validate                                 # отчёт о пропусках/дубликатах/времени
  python -m bfr.cli check-rules                              # сверка тика/лота/min_notional с exchangeInfo
  python -m bfr.cli research                                 # полный прогон по PREREGISTRATION.md
  python -m bfr.cli pivots --left 5 --right 2 --from 2024-07-01 --to 2024-07-10
  python -m bfr.cli signal                                   # заблокировано, пока проверка не пройдена
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

from . import config as C

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / C.SYMBOL
REPORTS = ROOT / "reports"


def main(argv=None):
    ap = argparse.ArgumentParser(prog="bfr")
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("download")
    d.add_argument("--start", default="2020-01-01")
    d.add_argument("--end", default=None)
    sub.add_parser("validate")
    sub.add_parser("check-rules")
    sub.add_parser("research")
    p = sub.add_parser("pivots")
    p.add_argument("--left", type=int, default=5)
    p.add_argument("--right", type=int, default=2)
    p.add_argument("--from", dest="frm", required=True)
    p.add_argument("--to", required=True)
    sub.add_parser("signal")
    a = ap.parse_args(argv)

    if a.cmd == "download":
        from .data import download
        m = download(C.SYMBOL, C.INTERVAL, a.start, a.end, DATA)
        print(f"свечей файлов: {len(m['klines'])}, funding файлов: {len(m['funding'])}, отсутствует: {len(m['missing'])}")
        for x in m["missing"][:20]:
            print("  нет:", x)
    elif a.cmd == "validate":
        from .data import load_funding, load_klines, validate_funding, validate_klines
        df, rep = validate_klines(load_klines(DATA), C.BAR)
        print(json.dumps(rep, indent=1, ensure_ascii=False))
        print(json.dumps(validate_funding(load_funding(DATA), df.index[0], df.index[-1]), indent=1))
    elif a.cmd == "check-rules":
        from .data import FAPI, _get
        info = json.loads(_get(f"{FAPI}/fapi/v1/exchangeInfo"))
        s = next(x for x in info["symbols"] if x["symbol"] == C.SYMBOL)
        f = {x["filterType"]: x for x in s["filters"]}
        live = {"tick_size": float(f["PRICE_FILTER"]["tickSize"]), "step_size": float(f["LOT_SIZE"]["stepSize"]),
                "min_notional": float(f["MIN_NOTIONAL"]["notional"])}
        cfg = C.Rules()
        ok = True
        for k, v in live.items():
            same = abs(getattr(cfg, k) - v) < 1e-12
            ok &= same
            print(f"{k}: биржа {v}  конфиг {getattr(cfg, k)}  {'OK' if same else 'РАСХОЖДЕНИЕ'}")
        print(f"contractType={s['contractType']} status={s['status']} marginAsset={s['marginAsset']}")
        print("Комиссии и ставку поддерживающей маржи сверьте вручную: fee/futureFee и leverage-margin.")
        sys.exit(0 if ok else 2)
    elif a.cmd == "research":
        from .research import research
        r = research(DATA, REPORTS)
        print("\nВЫВОД:", "преимущество обнаружено (см. reports/report.md)" if r["edge_found"]
              else "преимущество не обнаружено. Торговля не включается.")
    elif a.cmd == "pivots":
        from .data import load_klines, validate_klines
        from .indicators import confirmed_pivots
        df, _ = validate_klines(load_klines(DATA), C.BAR)
        p = confirmed_pivots(df, a.left, a.right, C.BAR)
        p = p[(p.pivot_time >= pd.Timestamp(a.frm, tz="UTC")) & (p.pivot_time <= pd.Timestamp(a.to, tz="UTC"))]
        pd.set_option("display.width", 200)
        print(p[["kind", "pivot_time", "price", "confirm_time", "tradable_time"]].to_string(index=False))
    elif a.cmd == "signal":
        v = REPORTS / "verdict.json"
        verdict = json.loads(v.read_text()) if v.exists() else {"edge_found": False}
        if not verdict.get("edge_found"):
            print("WAIT: режим сигналов заблокирован — проверка на отложенных данных не пройдена или не выполнялась.")
            sys.exit(3)
        print("Проверка пройдена, но режим сигналов/бумажной торговли ещё не реализован: "
              "он будет добавлен отдельным шагом только для прошедшей стратегии.")
        sys.exit(4)


if __name__ == "__main__":
    main()
