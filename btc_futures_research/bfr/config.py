"""Параметры исследования. Всё, что не взято из данных, помечено как ДОПУЩЕНИЕ.

Значения биржевых правил и комиссий нужно сверить с официальными страницами Binance перед прогоном:
  * комиссии:  https://www.binance.com/en/fee/futureFee
  * правила:   GET https://fapi.binance.com/fapi/v1/exchangeInfo  (фильтры PRICE_FILTER, LOT_SIZE, MIN_NOTIONAL)
  * маржа:     GET https://fapi.binance.com/fapi/v1/leverageBracket (нужен ключ только на чтение) или страница
               https://www.binance.com/en/futures/trading-rules/perpetual/leverage-margin
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import pandas as pd

SYMBOL = "BTCUSDT"
INTERVAL = "1h"
BAR = pd.Timedelta(hours=1)

# Разбиение зафиксировано в PREREGISTRATION.md
DEV_START = pd.Timestamp("2020-01-01 00:00", tz="UTC")
DEV_END = pd.Timestamp("2024-06-30 23:00", tz="UTC")  # open_time последнего бара dev
HOLDOUT_START = pd.Timestamp("2024-07-01 00:00", tz="UTC")


@dataclass(frozen=True)
class Costs:
    # ДОПУЩЕНИЕ: VIP0 USDⓈ-M без скидки BNB (на момент последней проверки автора: maker 0.02%, taker 0.05%).
    taker_fee: float = 0.0005
    maker_fee: float = 0.0002
    # ДОПУЩЕНИЕ: половина спреда. Обычно у BTCUSDT спред 1 тик (0.1 USDT ≈ 0.0002%), берём с запасом 0.5 б.п.
    half_spread: float = 0.00005
    # ДОПУЩЕНИЕ: проскальзывание рыночной заявки небольшого объёма на открытии часа.
    slippage: float = 0.0001
    # Дополнительная задержка исполнения в барах (0 = открытие следующего бара после сигнала).
    extra_delay_bars: int = 0

    def stressed(self) -> "Costs":
        return replace(self, taker_fee=self.taker_fee * 1.5, maker_fee=self.maker_fee * 1.5,
                       half_spread=self.half_spread * 3, slippage=self.slippage * 5,
                       extra_delay_bars=self.extra_delay_bars + 1)


@dataclass(frozen=True)
class Rules:
    # ДОПУЩЕНИЕ (сверить с exchangeInfo): BTCUSDT perpetual
    tick_size: float = 0.1
    step_size: float = 0.001
    min_notional: float = 100.0
    # ДОПУЩЕНИЕ (сверить с leverageBracket): первая ступень, ставка поддерживающей маржи 0.4%
    maint_margin_rate: float = 0.004


@dataclass(frozen=True)
class Risk:
    initial_equity: float = 10_000.0
    risk_per_trade: float = 0.005   # 0.5% капитала до стопа
    max_leverage: float = 3.0       # предел номинала позиции к капиталу
