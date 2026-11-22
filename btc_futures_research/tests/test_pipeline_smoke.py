"""Сквозная проверка конвейера на СЛУЧАЙНОМ БЛУЖДАНИИ, записанном в формате архива Binance.
Это проверка ложных срабатываний: на ряде без закономерностей вердикт должен быть «не обнаружено»."""
import io
import json
import zipfile

import numpy as np
import pandas as pd

from bfr.research import research
from conftest import make_bars

EPOCH = pd.Timestamp("1970-01-01", tz="UTC")


def _write(tmp, df):
    (tmp / "klines").mkdir(parents=True)
    (tmp / "funding").mkdir()
    for per, g in df.groupby(df.index.tz_localize(None).to_period("M")):
        ms = lambda s: ((s - EPOCH) // pd.Timedelta(milliseconds=1)).astype("int64")
        out = pd.DataFrame({"a": ms(g.open_time), "o": g.open, "h": g.high, "l": g.low, "c": g.close,
                            "v": g.volume, "ct": ms(g.close_time), "qv": 0, "n": 0, "tb": 0, "tq": 0, "i": 0})
        buf = io.StringIO()
        out.to_csv(buf, header=(per.year >= 2021), index=False)   # смесь форматов с заголовком и без
        with zipfile.ZipFile(tmp / "klines" / f"X-1h-{per}.zip", "w") as z:
            z.writestr("k.csv", buf.getvalue())
    ft = pd.date_range(df.index[0], df.index[-1], freq="8h")
    f = pd.DataFrame({"calc_time": ((ft - EPOCH) // pd.Timedelta(milliseconds=1)) + 7, "funding_interval_hours": 8,
                      "last_funding_rate": 0.0001})
    with zipfile.ZipFile(tmp / "funding" / "X-fundingRate.zip", "w") as z:
        z.writestr("f.csv", f.to_csv(index=False))


def test_research_end_to_end_random_walk(tmp_path):
    df = make_bars(n=24 * 30 * 18, seed=7, start="2020-01-01")
    df = df.drop(df.index[5000:5003])          # пропуск, который должен попасть в отчёт
    _write(tmp_path / "data", df)
    out = tmp_path / "rep"
    r = research(tmp_path / "data", out, dev_start=pd.Timestamp("2020-01-01", tz="UTC"),
                 dev_end=pd.Timestamp("2020-12-31 23:00", tz="UTC"),
                 holdout_start=pd.Timestamp("2021-01-01", tz="UTC"), log=lambda *_: None)
    assert r["data"]["missing_bars"] == 3
    assert r["funding"]["off_grid_times"] == 0
    assert (out / "report.md").exists()
    v = json.loads((out / "verdict.json").read_text())
    assert v["trading_enabled"] is False
    assert v["edge_found"] is False
    for name, var in r["variants"].items():
        if var.get("selected"):
            # стресс-расходы не могут улучшать результат больше, чем шум задержки; хотя бы комиссии выше
            assert var["holdout_stress"]["fees"] >= 0
