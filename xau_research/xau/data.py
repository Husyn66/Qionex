"""Чтение загруженного архива XAUUSDT и аудит качества. Пропуски не заполняются."""
from __future__ import annotations

import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

KCOLS = ["open_time", "open", "high", "low", "close", "volume", "close_time", "quote_volume", "count",
         "taker_buy_volume", "taker_buy_quote_volume", "ignore"]
MIN = pd.Timedelta(minutes=1)


def _read(path: Path, names=None) -> pd.DataFrame:
    with zipfile.ZipFile(path) as z:
        with z.open(z.namelist()[0]) as f:
            first = f.readline().decode()
        has_header = any(ch.isalpha() for ch in first.replace("e-", "").replace("E-", ""))
        with z.open(z.namelist()[0]) as f:
            if names:
                return pd.read_csv(f, header=0 if has_header else None, names=names)
            return pd.read_csv(f)


def _ts(ms: pd.Series) -> pd.Series:
    ms = ms.astype("int64")
    ms = ms.where(ms < 10**14, ms // 1000)       # микросекунды → миллисекунды
    return pd.to_datetime(ms, unit="ms", utc=True)


def load_kind(root: Path, kind: str) -> pd.DataFrame:
    """kind: klines | markPriceKlines | indexPriceKlines | premiumIndexKlines. Склеивает monthly и daily."""
    files = sorted((Path(root) / "monthly" / kind).rglob("*.zip")) + sorted((Path(root) / "daily" / kind).rglob("*.zip"))
    if not files:
        raise FileNotFoundError(f"нет файлов {kind} в {root}")
    df = pd.concat([_read(f, KCOLS) for f in files], ignore_index=True)
    df["open_time"] = _ts(df["open_time"])
    df = df.drop_duplicates("open_time", keep="last").sort_values("open_time").set_index("open_time")
    for c in ["open", "high", "low", "close", "volume", "quote_volume", "taker_buy_volume"]:
        df[c] = df[c].astype(float)
    df["count"] = df["count"].astype("int64")
    return df.drop(columns=["ignore", "close_time"])


def load_funding(root: Path) -> pd.DataFrame:
    files = sorted((Path(root) / "monthly" / "fundingRate").rglob("*.zip"))
    df = pd.concat([_read(f) for f in files], ignore_index=True)
    df["time"] = _ts(df["calc_time"]).dt.floor("min")
    return df.drop_duplicates("time").set_index("time").sort_index()[["funding_interval_hours", "last_funding_rate"]] \
        .rename(columns={"last_funding_rate": "rate"})


def load_metrics(root: Path) -> pd.DataFrame:
    files = sorted((Path(root) / "daily" / "metrics").rglob("*.zip"))
    if not files:
        return pd.DataFrame()
    df = pd.concat([_read(f) for f in files], ignore_index=True)
    df["time"] = pd.to_datetime(df["create_time"], utc=True)
    return df.drop_duplicates("time").set_index("time").sort_index()


def audit_bars(df: pd.DataFrame, name: str) -> dict:
    idx = df.index
    full = pd.date_range(idx[0], idx[-1], freq=MIN)
    missing = full.difference(idx)
    gaps = []
    if len(missing):
        s = pd.Series(missing)
        for _, g in s.groupby((s.diff() != MIN).cumsum()):
            gaps.append((g.iloc[0], len(g)))
    bad = ((df.high < df[["open", "close"]].max(axis=1) - 1e-9) | (df.low > df[["open", "close"]].min(axis=1) + 1e-9)).sum()
    big = sorted(gaps, key=lambda x: -x[1])[:8]
    return {"name": name, "start": str(idx[0]), "end": str(idx[-1]), "bars": int(len(df)),
            "missing_minutes": int(len(missing)), "gap_count": len(gaps),
            "largest_gaps": [[str(a), n] for a, n in big], "bad_ohlc": int(bad),
            "misaligned": int((idx != idx.floor("min")).sum())}


def closures(index: pd.DataFrame, min_minutes: int = 60) -> pd.DataFrame:
    """Отрезки, где индекс не меняется ≥ min_minutes (по предрегистрации). Возвращает start (первая «мёртвая»
    минута), reopen (первая минута с движением), длительность и цену индекса на начало закрытия."""
    flat = (index["high"] == index["low"]) & (index["close"] == index["close"].shift(1))
    # пропущенные минуты индекса не считаются ни закрытием, ни торговлей: разрывы помечаются отдельно
    contiguous = index.index.to_series().diff() == MIN
    flat &= contiguous
    grp = (flat != flat.shift()).cumsum()
    rows = []
    for _, g in flat.groupby(grp):
        if g.iloc[0] and len(g) >= min_minutes:
            start, last = g.index[0], g.index[-1]
            reopen = last + MIN
            rows.append({"start": start, "reopen": reopen, "minutes": len(g),
                         "index_at_close": float(index["close"].loc[:start].iloc[-2])})
    return pd.DataFrame(rows)


def spread_estimate(root: Path) -> pd.DataFrame:
    """Оценка эффективного спреда по выборке дневных aggTrades: для соседних сделок противоположной стороны
    разница цен ≈ спред, когда середина не сдвинулась. Берётся медиана по минуте, затем по дню.
    Это ОЦЕНКА по сделкам, а не история bid/ask."""
    rows = []
    for f in sorted((Path(root) / "daily" / "aggTrades").rglob("*.zip")):
        t = _read(f)
        t.columns = [c.lower() for c in t.columns]
        if "is_buyer_maker" not in t.columns:   # формат без заголовка
            t.columns = ["agg_id", "price", "quantity", "first_id", "last_id", "transact_time", "is_buyer_maker"][:t.shape[1]]
        p = t["price"].to_numpy(float)
        side = np.where(t["is_buyer_maker"].astype(str).str.lower() == "true", -1, 1)   # +1 агрессивный покупатель
        flip = side[1:] != side[:-1]
        d = (p[1:] - p[:-1]) * side[1:]          # покупка после продажи: ask - bid > 0
        dt = np.diff(t["transact_time"].to_numpy("int64"))
        m = flip & (dt < 1000) & (d >= 0)
        rel = d[m] / p[1:][m]
        qty = t["quantity"].to_numpy(float)
        notional = p * qty
        rows.append({"day": f.stem[-10:], "pairs": int(m.sum()), "trades": len(t),
                     "median_spread_bps": float(np.median(rel) * 1e4) if m.any() else np.nan,
                     "p90_spread_bps": float(np.percentile(rel, 90) * 1e4) if m.any() else np.nan,
                     "median_trade_usdt": float(np.median(notional))})
    return pd.DataFrame(rows)
