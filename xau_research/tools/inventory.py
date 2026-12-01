"""Инвентаризация публичного архива Binance (S3-листинг data.binance.vision) для символа.
Печатает по каждому типу данных: число файлов, первый и последний период, пропущенные периоды."""
import re
import sys
import urllib.parse
import urllib.request
from datetime import date, timedelta

S3 = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision"


def list_keys(prefix):
    keys, marker = [], ""
    while True:
        q = urllib.parse.urlencode({"prefix": prefix, "marker": marker})
        x = urllib.request.urlopen(f"{S3}?{q}", timeout=60).read().decode()
        k = re.findall(r"<Key>([^<]*)</Key>", x)
        keys += k
        if "<IsTruncated>true" not in x or not k:
            return keys
        marker = k[-1]


def main(sym="XAUUSDT"):
    kinds = {"monthly": ["klines/{s}/1m", "klines/{s}/1h", "markPriceKlines/{s}/1m", "indexPriceKlines/{s}/1m",
                         "premiumIndexKlines/{s}/1m", "fundingRate/{s}", "aggTrades/{s}", "trades/{s}", "bookTicker/{s}"],
             "daily": ["klines/{s}/1m", "aggTrades/{s}", "trades/{s}", "bookTicker/{s}", "bookDepth/{s}", "metrics/{s}",
                       "markPriceKlines/{s}/1m", "indexPriceKlines/{s}/1m"]}
    for freq, ks in kinds.items():
        for k in ks:
            pre = f"data/futures/um/{freq}/{k.format(s=sym)}/"
            keys = [x for x in list_keys(pre) if x.endswith(".zip")]
            tags = sorted(re.search(r"(\d{4}-\d{2}(-\d{2})?)\.zip$", x).group(1) for x in keys)
            gaps = []
            if tags and freq == "daily":
                d0, d1 = date.fromisoformat(tags[0]), date.fromisoformat(tags[-1])
                have = set(tags)
                d = d0
                while d <= d1:
                    if d.isoformat() not in have:
                        gaps.append(d.isoformat())
                    d += timedelta(days=1)
            print(f"{freq:7} {k.split('/')[0] + ('/' + k.split('/')[-1] if k.count('/') > 1 else ''):28} "
                  f"files={len(tags):4} first={tags[0] if tags else '-':10} last={tags[-1] if tags else '-':10} "
                  f"missing_days={len(gaps)} {gaps[:5]}")


if __name__ == "__main__":
    main(*sys.argv[1:])
