"""Проверка XAUUSDT и аккаунта на Binance USDⓈ-M. Только чтение, заявки не отправляются.

Без ключа: exchangeInfo (статус, тип контракта, фильтры, все поля символа как есть), fundingInfo, премиум/mark.
С ключом (переменные окружения BINANCE_API_KEY / BINANCE_API_SECRET, ключ ТОЛЬКО НА ЧТЕНИЕ):
  ставка комиссии аккаунта, режим позиции (hedge/one-way), multi-assets, ступени плеча/маржи,
  ограничения самого ключа (вывод, фьючерсы, IP).
Пути эндпоинтов взяты из документации на момент написания и в этой среде не сверены с актуальной версией.
Если эндпоинт изменился, скрипт печатает ответ сервера как есть. Секреты не печатаются и не пишутся в файлы.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

FAPI = os.environ.get("BINANCE_FAPI", "https://fapi.binance.com")
SAPI = os.environ.get("BINANCE_SAPI", "https://api.binance.com")
SYMBOL = "XAUUSDT"


def get(base, path, params=None, signed=False):
    params = dict(params or {})
    headers = {"User-Agent": "xau-research-check"}
    if signed:
        key, sec = os.environ.get("BINANCE_API_KEY"), os.environ.get("BINANCE_API_SECRET")
        if not key or not sec:
            return {"_skipped": "нет BINANCE_API_KEY/BINANCE_API_SECRET"}
        params.update(timestamp=int(time.time() * 1000), recvWindow=5000)
        q = urllib.parse.urlencode(params)
        params["signature"] = hmac.new(sec.encode(), q.encode(), hashlib.sha256).hexdigest()
        headers["X-MBX-APIKEY"] = key
    url = f"{base}{path}?{urllib.parse.urlencode(params)}" if params else f"{base}{path}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=20) as r:
            used = {k: v for k, v in r.headers.items() if k.lower().startswith("x-mbx-used-weight")}
            return {"_weight": used, **({"data": json.loads(r.read())})}
    except urllib.error.HTTPError as e:
        return {"_error": e.code, "body": e.read().decode(errors="replace")[:500]}
    except Exception as e:  # noqa: BLE001
        return {"_error": repr(e)[:300]}


def main():
    out = {"checked_at_utc": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())}
    ei = get(FAPI, "/fapi/v1/exchangeInfo")
    if "data" in ei:
        d = ei["data"]
        sym = next((s for s in d["symbols"] if s["symbol"] == SYMBOL), None)
        out["rateLimits"] = d.get("rateLimits")
        out["symbol_raw"] = sym                      # все поля как есть, включая новые
        if sym:
            f = {x["filterType"]: x for x in sym.get("filters", [])}
            out["summary"] = {k: sym.get(k) for k in ("status", "contractType", "underlyingType",
                                                       "underlyingSubType", "marginAsset", "pricePrecision",
                                                       "quantityPrecision", "orderTypes", "timeInForce")}
            out["summary"]["tickSize"] = f.get("PRICE_FILTER", {}).get("tickSize")
            out["summary"]["stepSize"] = f.get("LOT_SIZE", {}).get("stepSize")
            out["summary"]["minQty"] = f.get("LOT_SIZE", {}).get("minQty")
            out["summary"]["marketMaxQty"] = f.get("MARKET_LOT_SIZE", {}).get("maxQty")
            out["summary"]["minNotional"] = f.get("MIN_NOTIONAL", {}).get("notional")
            out["summary"]["percentPrice"] = f.get("PERCENT_PRICE")
    else:
        out["exchangeInfo_error"] = ei
    fi = get(FAPI, "/fapi/v1/fundingInfo")
    out["fundingInfo"] = [x for x in fi.get("data", []) if x.get("symbol") == SYMBOL] if "data" in fi else fi
    out["premiumIndex"] = get(FAPI, "/fapi/v1/premiumIndex", {"symbol": SYMBOL})
    # аккаунт (нужен ключ только на чтение)
    out["commissionRate"] = get(FAPI, "/fapi/v1/commissionRate", {"symbol": SYMBOL}, signed=True)
    out["positionSideDual"] = get(FAPI, "/fapi/v1/positionSide/dual", signed=True)
    out["multiAssetsMargin"] = get(FAPI, "/fapi/v1/multiAssetsMargin", signed=True)
    out["leverageBracket"] = get(FAPI, "/fapi/v1/leverageBracket", {"symbol": SYMBOL}, signed=True)
    r = get(SAPI, "/sapi/v1/account/apiRestrictions", signed=True)
    out["apiKeyRestrictions"] = r
    warn = []
    if "data" in r:
        k = r["data"]
        if k.get("enableWithdrawals"):
            warn.append("КЛЮЧ РАЗРЕШАЕТ ВЫВОД СРЕДСТВ — отключите это право")
        if k.get("enableFutures"):
            warn.append("ключ разрешает торговлю фьючерсами; для исследования нужен ключ только на чтение")
        if not k.get("ipRestrict"):
            warn.append("у ключа нет ограничения по IP")
    out["warnings"] = warn
    print(json.dumps(out, indent=1, ensure_ascii=False))
    if "exchangeInfo_error" in out:
        return 2
    return 1 if warn else 0


if __name__ == "__main__":
    sys.exit(main())
