"""Загрузка и проверка реальных данных Binance USDⓈ-M.

Источник: официальный архив https://data.binance.vision, файлы проверяются по SHA256 (.CHECKSUM).
Синтетические данные этот модуль не создаёт и не подставляет: если файла нет, это ошибка.
"""
from __future__ import annotations

import hashlib
import io
import json
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

ARCHIVE = "https://data.binance.vision/data/futures/um"
FAPI = "https://fapi.binance.com"
KLINE_COLS = ["open_time", "open", "high", "low", "close", "volume", "close_time",
              "quote_volume", "count", "taker_buy_volume", "taker_buy_quote_volume", "ignore"]
UA = {"User-Agent": "bfr-research/1.0"}


class DataMissing(RuntimeError):
    pass


def _get(url: str, retries: int = 4) -> bytes | None:
    """Возвращает тело ответа или None при 404. Сетевые ошибки повторяются с паузой."""
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if attempt == retries - 1:
                raise
        except (urllib.error.URLError, TimeoutError):
            if attempt == retries - 1:
                raise
        time.sleep(2 ** attempt)
    return None


def _fetch_verified(url: str, dest: Path) -> bool:
    if dest.exists():
        return True
    body = _get(url)
    if body is None:
        return False
    chk = _get(url + ".CHECKSUM")
    if chk is None:
        raise DataMissing(f"нет файла контрольной суммы для {url}")
    expected = chk.decode().split()[0].strip().lower()
    actual = hashlib.sha256(body).hexdigest()
    if actual != expected:
        raise DataMissing(f"SHA256 не совпадает для {url}: {actual} != {expected}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(body)
    return True


def _months(start: pd.Timestamp, end: pd.Timestamp):
    p = pd.Period(start, "M")
    while p <= pd.Period(end, "M"):
        yield p
        p += 1


def download(symbol: str, interval: str, start: str, end: str | None, root: Path, log=print) -> dict:
    """Скачивает месячные архивы свечей и funding. Для месяцев, по которым нет месячного архива,
    берёт дневные файлы свечей и funding из REST. Возвращает манифест с перечнем файлов."""
    root = Path(root)
    start_ts = pd.Timestamp(start, tz="UTC")
    end_ts = pd.Timestamp(end, tz="UTC") if end else pd.Timestamp.now(tz="UTC").floor("D") - pd.Timedelta(days=1)
    manifest = {"source": ARCHIVE, "symbol": symbol, "interval": interval,
                "requested": [str(start_ts), str(end_ts)], "klines": [], "funding": [], "missing": []}
    for p in _months(start_ts, end_ts):
        tag = f"{p.year}-{p.month:02d}"
        kname = f"{symbol}-{interval}-{tag}.zip"
        kurl = f"{ARCHIVE}/monthly/klines/{symbol}/{interval}/{kname}"
        if _fetch_verified(kurl, root / "klines" / kname):
            manifest["klines"].append(kurl)
        else:
            days = pd.date_range(max(p.start_time.tz_localize("UTC"), start_ts),
                                 min(p.end_time.tz_localize("UTC"), end_ts), freq="D")
            for d in days:
                dname = f"{symbol}-{interval}-{d:%Y-%m-%d}.zip"
                durl = f"{ARCHIVE}/daily/klines/{symbol}/{interval}/{dname}"
                if _fetch_verified(durl, root / "klines" / dname):
                    manifest["klines"].append(durl)
                else:
                    manifest["missing"].append(durl)
        fname = f"{symbol}-fundingRate-{tag}.zip"
        furl = f"{ARCHIVE}/monthly/fundingRate/{symbol}/{fname}"
        if _fetch_verified(furl, root / "funding" / fname):
            manifest["funding"].append(furl)
        else:
            got = _funding_rest(symbol, p, root / "funding" / f"{symbol}-fundingRate-{tag}-rest.csv")
            (manifest["funding"] if got else manifest["missing"]).append(
                f"{FAPI}/fapi/v1/fundingRate?symbol={symbol} ({tag})")
        log(f"{tag}: ok")
    (root / "manifest.json").write_text(json.dumps(manifest, indent=1))
    return manifest


def _funding_rest(symbol: str, p: pd.Period, dest: Path) -> bool:
    if dest.exists():
        return True
    s = int(p.start_time.tz_localize("UTC").timestamp() * 1000)
    e = int((p.end_time.tz_localize("UTC")).timestamp() * 1000)
    body = _get(f"{FAPI}/fapi/v1/fundingRate?symbol={symbol}&startTime={s}&endTime={e}&limit=1000")
    if not body:
        return False
    rows = json.loads(body)
    if not rows:
        return False
    df = pd.DataFrame(rows)
    df = pd.DataFrame({"calc_time": df["fundingTime"].astype("int64"),
                       "funding_interval_hours": np.nan,
                       "last_funding_rate": df["fundingRate"].astype(float)})
    dest.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(dest, index=False)
    return True


def _to_utc(ms: pd.Series) -> pd.DatetimeIndex:
    ms = ms.astype("int64")
    # В части архивов Binance перешла на микросекунды; приводим к миллисекундам.
    ms = ms.where(ms < 10**14, ms // 1000)
    return pd.to_datetime(ms, unit="ms", utc=True)


def _read_csv_any(raw: bytes, cols: list[str] | None) -> pd.DataFrame:
    first = raw.split(b"\n", 1)[0]
    has_header = any(c.isalpha() for c in first.decode(errors="ignore").replace("e-", "").replace("E-", ""))
    if has_header:
        # заголовок есть в новых архивах; имена колонок приводим к единому виду по позиции
        return pd.read_csv(io.BytesIO(raw), header=0, names=cols) if cols else pd.read_csv(io.BytesIO(raw))
    return pd.read_csv(io.BytesIO(raw), header=None, names=cols)


def _read_zip_or_csv(path: Path, cols: list[str] | None) -> pd.DataFrame:
    if path.suffix == ".zip":
        with zipfile.ZipFile(path) as z:
            return _read_csv_any(z.read(z.namelist()[0]), cols)
    return _read_csv_any(path.read_bytes(), cols)


def load_klines(root: Path) -> pd.DataFrame:
    files = sorted((Path(root) / "klines").glob("*.zip"))
    if not files:
        raise DataMissing(f"нет файлов свечей в {Path(root) / 'klines'}. Запустите загрузку (download).")
    df = pd.concat([_read_zip_or_csv(f, KLINE_COLS) for f in files], ignore_index=True)
    df = df[KLINE_COLS]
    df["open_time"] = _to_utc(df["open_time"])
    df["close_time"] = _to_utc(df["close_time"])
    for c in ["open", "high", "low", "close", "volume", "quote_volume", "taker_buy_volume"]:
        df[c] = df[c].astype(float)
    df = df.sort_values("open_time")
    return df.set_index("open_time", drop=False)


def load_funding(root: Path) -> pd.DataFrame:
    files = sorted((Path(root) / "funding").glob("*"))
    if not files:
        raise DataMissing("нет данных funding")
    df = pd.concat([_read_zip_or_csv(f, None) for f in files], ignore_index=True)
    df["time"] = _to_utc(df["calc_time"]).dt.round("min")
    df["rate"] = df["last_funding_rate"].astype(float)
    df = df.drop_duplicates("time").sort_values("time").set_index("time")
    return df[["rate", "funding_interval_hours"]]


def validate_klines(raw: pd.DataFrame, bar: pd.Timedelta) -> tuple[pd.DataFrame, dict]:
    """Проверяет свечи и возвращает (очищенные данные, отчёт). Пропуски НЕ заполняются выдуманными барами:
    в бэктесте отсутствующий бар означает отсутствие торговли, а сигналы не опираются на пропущенные бары."""
    rep: dict = {"rows_raw": int(len(raw))}
    dup_mask = raw["open_time"].duplicated(keep=False)
    dups = raw[dup_mask]
    rep["duplicates"] = int(raw["open_time"].duplicated().sum())
    rep["duplicates_conflicting"] = int(
        dups.groupby("open_time")[["open", "high", "low", "close"]].nunique().gt(1).any(axis=1).sum()) if len(dups) else 0
    df = raw[~raw["open_time"].duplicated(keep="last")].copy()
    rep["misaligned_open_time"] = int((df["open_time"] != df["open_time"].dt.floor(bar)).sum())
    expected_close = df["open_time"] + bar - pd.Timedelta(milliseconds=1)
    rep["bad_close_time"] = int((df["close_time"] != expected_close).sum())
    bad_ohlc = (df["high"] < df[["open", "close"]].max(axis=1)) | (df["low"] > df[["open", "close"]].min(axis=1)) \
        | (df["low"] <= 0)
    rep["bad_ohlc"] = int(bad_ohlc.sum())
    rep["zero_volume_bars"] = int((df["volume"] == 0).sum())
    df = df[~bad_ohlc & (df["open_time"] == df["open_time"].dt.floor(bar))]
    full = pd.date_range(df.index[0], df.index[-1], freq=bar)
    missing = full.difference(df.index)
    rep["start"] = str(df.index[0])
    rep["end"] = str(df.index[-1])
    rep["rows_clean"] = int(len(df))
    rep["missing_bars"] = int(len(missing))
    # компактный список дыр
    gaps = []
    if len(missing):
        s = pd.Series(missing)
        grp = (s.diff() != bar).cumsum()
        for _, g in s.groupby(grp):
            gaps.append([str(g.iloc[0]), str(g.iloc[-1]), int(len(g))])
    rep["gaps"] = gaps[:50]
    rep["gaps_total"] = len(gaps)
    # Самые большие бары — для ручной проверки аномалий
    rng = (df["high"] / df["low"] - 1)
    rep["largest_bar_ranges_pct"] = {str(k): round(float(v) * 100, 2) for k, v in rng.nlargest(5).items()}
    return df, rep


def validate_funding(f: pd.DataFrame, start, end) -> dict:
    f = f.loc[start:end]
    rep = {"rows": int(len(f)), "start": str(f.index.min()), "end": str(f.index.max())}
    d = f.index.to_series().diff().dropna()
    rep["interval_hours_counts"] = {str(k): int(v) for k, v in (d / pd.Timedelta(hours=1)).round(2).value_counts().head(8).items()}
    rep["funding_interval_hours_field"] = {str(k): int(v) for k, v in f["funding_interval_hours"].value_counts(dropna=False).items()}
    rep["off_grid_times"] = int((f.index.hour % 8 != 0).sum() + (f.index.minute != 0).sum())
    rep["rate_min"], rep["rate_max"] = float(f["rate"].min()), float(f["rate"].max())
    rep["rate_mean_annualized_pct"] = float(f["rate"].mean() * 3 * 365 * 100)
    return rep
