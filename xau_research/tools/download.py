import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from xau.archive import sync  # noqa: E402

ROOT = Path(__file__).resolve().parents[1] / "data" / "XAUUSDT"
LAST_MONTHLY = "2026-10"   # месяцы с полным monthly-архивом; позже — daily


def day_filter(kind, day):
    if kind.startswith("daily/aggTrades"):
        # выборка для оценки спреда: 1, 8, 15, 22 число каждого месяца
        return int(day[8:]) in (1, 8, 15, 22) or (day[:7] == "2025-12" and int(day[8:]) in (12, 20, 29))
    if kind.startswith(("daily/bookDepth", "daily/metrics")):
        return True
    return day[:7] > LAST_MONTHLY


KINDS = ["monthly/klines/{s}/1m", "monthly/markPriceKlines/{s}/1m", "monthly/indexPriceKlines/{s}/1m",
         "monthly/premiumIndexKlines/{s}/1m", "monthly/fundingRate/{s}",
         "daily/klines/{s}/1m", "daily/markPriceKlines/{s}/1m", "daily/indexPriceKlines/{s}/1m",
         "daily/premiumIndexKlines/{s}/1m", "daily/metrics/{s}", "daily/bookDepth/{s}", "daily/aggTrades/{s}"]

if __name__ == "__main__":
    sync("XAUUSDT", ROOT, KINDS, day_filter)
