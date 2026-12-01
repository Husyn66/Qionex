"""Логика синхронизации стакана на сконструированных сообщениях (без сети)."""
import json

from xau.bookrec import BookSync, Recorder


def ev(U, u, pu, b=(), a=(), E=1000):
    return {"e": "depthUpdate", "E": E, "T": E, "s": "XAUUSDT", "U": U, "u": u, "pu": pu,
            "b": [list(x) for x in b], "a": [list(x) for x in a]}


SNAP = {"lastUpdateId": 100, "bids": [["2000.0", "1"], ["1999.9", "2"]], "asks": [["2000.1", "1"]]}


def test_buffer_then_sync_and_drop_old():
    s = BookSync()
    assert s.on_event(ev(90, 95, 89)) == []          # буфер до снимка
    s.on_event(ev(96, 105, 95, b=[("2000.0", "3")]))
    out = s.on_snapshot(SNAP)
    assert out[0]["type"] == "synced" and s.state == "synced"
    assert s.bids[2000.0] == 3                        # событие 90..95 отброшено, 96..105 применено
    assert s.on_event(ev(106, 110, 105, a=[("2000.1", "0")])) == []
    assert 2000.1 not in s.asks


def test_gap_detected_by_pu():
    s = BookSync()
    s.on_snapshot(SNAP)
    s.on_event(ev(99, 101, 98))
    out = s.on_event(ev(105, 107, 104))              # pu=104 != 101 → разрыв
    assert out[0]["type"] == "gap" and s.state == "need_snapshot" and s.gaps == 1


def test_first_event_must_overlap_snapshot():
    s = BookSync()
    s.on_snapshot(SNAP)
    out = s.on_event(ev(150, 160, 149))              # U > lastUpdateId → пропущены события
    assert out[0]["type"] == "gap"


def test_recorder_logs_stale_disconnect_and_crossed(tmp_path):
    r = Recorder(tmp_path, "XAUUSDT", max_lag_ms=500)
    r.handle_snapshot(SNAP, 1_700_000_000_000)
    r.handle_event(ev(99, 101, 98, b=[("2000.2", "1")], E=1_700_000_000_000), 1_700_000_002_000)
    r.handle_disconnect(1_700_000_003_000, "ConnectionClosed")
    recs = [json.loads(x) for f in tmp_path.glob("*.jsonl") for x in f.read_text().splitlines()]
    types = [x["type"] for x in recs]
    assert {"snapshot", "synced", "depth", "stale", "crossed_book", "disconnect"} <= set(types)
    assert r.sync.state == "need_snapshot"           # после разрыва — только через новый снимок
