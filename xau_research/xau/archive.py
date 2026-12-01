"""Загрузка публичного архива Binance (data.binance.vision) через его S3-адрес с проверкой SHA256.
Ничего не синтезирует: отсутствующий файл попадает в манифест как отсутствующий."""
from __future__ import annotations

import hashlib
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

S3 = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision"
PUBLIC = "https://data.binance.vision"


def _get(url: str, retries: int = 4) -> bytes | None:
    for a in range(retries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "xau-research"}),
                                        timeout=120) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (403, 404):
                return None
            if a == retries - 1:
                raise
        except (urllib.error.URLError, TimeoutError):
            if a == retries - 1:
                raise
        time.sleep(2 ** a)
    return None


def list_keys(prefix: str, base: str = S3) -> list[str]:
    keys, marker = [], ""
    while True:
        x = _get(f"{base}?{urllib.parse.urlencode({'prefix': prefix, 'marker': marker})}").decode()
        k = re.findall(r"<Key>([^<]*)</Key>", x)
        keys += k
        if "<IsTruncated>true" not in x or not k:
            return [y for y in keys if y.endswith(".zip")]
        marker = k[-1]


def fetch(key: str, dest_root: Path, base: str = S3) -> Path:
    dest = Path(dest_root) / key.split("/futures/um/")[1]
    if dest.exists():
        return dest
    body = _get(f"{base}/{key}")
    chk = _get(f"{base}/{key}.CHECKSUM")
    if body is None or chk is None:
        raise FileNotFoundError(key)
    exp = chk.decode().split()[0].lower()
    if hashlib.sha256(body).hexdigest() != exp:
        raise ValueError(f"SHA256 mismatch: {key}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(body)
    return dest


def sync(symbol: str, root: Path, kinds: list[str], day_filter=None, log=print) -> dict:
    """kinds — подпути, например 'monthly/klines/{s}/1m' или 'daily/metrics/{s}'.
    Для daily-видов скачиваются только дни, которых нет в соответствующем monthly (если он задан в kinds)."""
    man = {"source": f"{PUBLIC} (через {S3})", "symbol": symbol, "files": {}}
    for kind in kinds:
        pre = f"data/futures/um/{kind.format(s=symbol)}/"
        keys = list_keys(pre)
        if day_filter and kind.startswith("daily/"):
            keys = [k for k in keys if day_filter(kind, re.search(r"(\d{4}-\d{2}-\d{2})\.zip$", k).group(1))]
        for k in keys:
            fetch(k, root)
        man["files"][kind] = [k.split("/")[-1] for k in keys]
        log(f"{kind}: {len(keys)} файлов")
    (Path(root) / "manifest.json").write_text(json.dumps(man, indent=1))
    return man
