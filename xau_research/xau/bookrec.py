"""Запись публичного потока стакана USDⓈ-M (diff depth) с контролем последовательности и времени событий.

Процедура локального стакана для USDⓈ-M, как её описывала документация Binance на момент написания.
ПЕРЕД ЗАПУСКОМ сверить с актуальной страницей «How to manage a local order book correctly»:
  1. открыть поток <symbol>@depth@100ms и буферизовать события;
  2. получить снимок GET /fapi/v1/depth?symbol=...&limit=1000 (lastUpdateId);
  3. отбросить события с u < lastUpdateId;
  4. первое применяемое событие должно удовлетворять U <= lastUpdateId <= u;
  5. для каждого следующего события pu должно равняться u предыдущего, иначе — разрыв и новый снимок.
Каждое событие записывается вместе с локальным временем получения, что позволяет считать задержку E→приём.
Разрывы и пересинхронизации пишутся отдельными записями: исследование не должно склеивать их молча.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class BookSync:
    state: str = "need_snapshot"         # need_snapshot | waiting_first | synced
    last_u: int | None = None
    snapshot_id: int | None = None
    bids: dict = field(default_factory=dict)
    asks: dict = field(default_factory=dict)
    buffer: list = field(default_factory=list)
    gaps: int = 0
    applied: int = 0

    def on_snapshot(self, snap: dict) -> list[dict]:
        self.snapshot_id = snap["lastUpdateId"]
        self.bids = {float(p): float(q) for p, q in snap["bids"]}
        self.asks = {float(p): float(q) for p, q in snap["asks"]}
        self.state = "waiting_first"
        self.last_u = None
        out, buf, self.buffer = [], self.buffer, []
        for ev in buf:
            out += self.on_event(ev)
        return out

    def on_event(self, ev: dict) -> list[dict]:
        """Возвращает служебные записи (gap/resync/synced) для журнала."""
        if self.state == "need_snapshot":
            self.buffer.append(ev)
            return []
        if self.state == "waiting_first":
            if ev["u"] < self.snapshot_id:
                return []
            if not (ev["U"] <= self.snapshot_id <= ev["u"]):
                return self._gap(ev, "первое событие не перекрывает снимок")
            self.state = "synced"
            self._apply(ev)
            return [{"type": "synced", "E": ev["E"], "u": ev["u"]}]
        if ev["pu"] != self.last_u:
            return self._gap(ev, f"pu={ev['pu']} != предыдущий u={self.last_u}")
        self._apply(ev)
        return []

    def _gap(self, ev, why):
        self.gaps += 1
        self.state = "need_snapshot"
        self.buffer = [ev]
        return [{"type": "gap", "E": ev["E"], "U": ev["U"], "u": ev["u"], "reason": why}]

    def _apply(self, ev):
        for side, book in (("b", self.bids), ("a", self.asks)):
            for p, q in ev[side]:
                p, q = float(p), float(q)
                if q == 0:
                    book.pop(p, None)
                else:
                    book[p] = q
        self.last_u = ev["u"]
        self.applied += 1

    def top(self):
        if not self.bids or not self.asks:
            return None
        b, a = max(self.bids), min(self.asks)
        return {"bid": b, "ask": a, "crossed": b >= a}


class Recorder:
    """Пишет JSONL: сырые события с локальным временем + служебные записи. Файл ротируется по UTC-дню."""

    def __init__(self, out_dir: Path, symbol: str, max_lag_ms: int = 1000):
        self.out_dir, self.symbol, self.max_lag_ms = Path(out_dir), symbol, max_lag_ms
        self.sync = BookSync()
        self.out_dir.mkdir(parents=True, exist_ok=True)

    def _write(self, rec: dict):
        day = time.strftime("%Y-%m-%d", time.gmtime(rec["recv_ms"] / 1000))
        with open(self.out_dir / f"{self.symbol}-depth-{day}.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, separators=(",", ":")) + "\n")

    def handle_event(self, ev: dict, recv_ms: int):
        lag = recv_ms - ev["E"]
        self._write({"type": "depth", "recv_ms": recv_ms, "lag_ms": lag, **ev})
        for r in self.sync.on_event(ev):
            self._write({**r, "recv_ms": recv_ms})
        if lag > self.max_lag_ms:
            self._write({"type": "stale", "recv_ms": recv_ms, "E": ev["E"], "lag_ms": lag})
        top = self.sync.top()
        if top and top["crossed"]:
            self._write({"type": "crossed_book", "recv_ms": recv_ms, **top})

    def handle_snapshot(self, snap: dict, recv_ms: int):
        self._write({"type": "snapshot", "recv_ms": recv_ms, "lastUpdateId": snap["lastUpdateId"],
                     "bids": snap["bids"][:50], "asks": snap["asks"][:50]})
        for r in self.sync.on_snapshot(snap):
            self._write({**r, "recv_ms": recv_ms})

    def handle_disconnect(self, recv_ms: int, why: str):
        self._write({"type": "disconnect", "recv_ms": recv_ms, "reason": why})
        self.sync = BookSync()   # после переподключения — только через новый снимок


async def run(symbol: str, out_dir: Path, ws_base: str, rest_base: str, minutes: float | None = None):
    """Сетевой цикл. Требует пакет `websockets`. URL берутся из конфигурации и должны быть сверены с документацией."""
    import asyncio
    import urllib.request

    import websockets

    rec = Recorder(out_dir, symbol)
    stop_at = time.time() + minutes * 60 if minutes else None
    stream = f"{ws_base}/{symbol.lower()}@depth@100ms"
    while stop_at is None or time.time() < stop_at:
        try:
            async with websockets.connect(stream, ping_interval=20, ping_timeout=20) as ws:
                last_snap = 0.0
                while stop_at is None or time.time() < stop_at:
                    msg = await asyncio.wait_for(ws.recv(), timeout=10)
                    now = int(time.time() * 1000)
                    ev = json.loads(msg)
                    ev = ev.get("data", ev)
                    rec.handle_event(ev, now)
                    # не чаще одного снимка в 5 с: снимок limit=1000 тяжёлый по весу запроса
                    if rec.sync.state == "need_snapshot" and time.time() - last_snap > 5:
                        snap = json.loads(urllib.request.urlopen(
                            f"{rest_base}/fapi/v1/depth?symbol={symbol}&limit=1000", timeout=10).read())
                        rec.handle_snapshot(snap, int(time.time() * 1000))
                        last_snap = time.time()
        except Exception as e:  # noqa: BLE001 — любая ошибка сети фиксируется и ведёт к переподключению
            rec.handle_disconnect(int(time.time() * 1000), repr(e)[:300])
            await asyncio.sleep(2)
