"""Запись публичного потока стакана XAUUSDT (без ключей).
Адреса по умолчанию — из документации на момент написания; ПЕРЕД ЗАПУСКОМ сверьте их с актуальной документацией
(в 2025–2026 Binance меняла маршруты WebSocket USDⓈ-M). Переопределение: XAU_WS_BASE, XAU_REST_BASE.
Пример: python tools/record_book.py --minutes 60"""
import argparse
import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from xau.bookrec import run  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--minutes", type=float, default=None)
ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "data" / "book_stream"))
a = ap.parse_args()
asyncio.run(run("XAUUSDT", Path(a.out), os.environ.get("XAU_WS_BASE", "wss://fstream.binance.com/ws"),
                os.environ.get("XAU_REST_BASE", "https://fapi.binance.com"), a.minutes))
