# XAUUSDT perpetual (Binance USDⓈ-M): исследование торгового преимущества

Отдельный проект. Код других проектов (BTC-исследование в `../btc_futures_research`, сайт Qionex, Roxnoy)
не изменяется. Реальная торговля **не реализована**: в коде нет отправки ордеров, торговых ключей и
Algo Order API. Модуль исполнения появится только после положительного результата исследования
и отдельного решения владельца.

Итоги — в [reports/REPORT.md](reports/REPORT.md), гипотезы и критерии — в [PREREGISTRATION.md](PREREGISTRATION.md)
(зафиксированы в Git до загрузки цен).

## Архитектура

| Часть | Файл | Что делает |
|---|---|---|
| Инвентаризация архива | `tools/inventory.py` | Что реально есть по символу в data.binance.vision, первые и последние даты, пропущенные дни |
| Загрузка | `xau/archive.py`, `tools/download.py` | Скачивание с проверкой SHA256. Ничего не синтезирует |
| Данные и аудит | `xau/data.py` | Чтение last/mark/index/premium/funding/metrics, пропуски, закрытия рынка по индексу, оценка спреда по сделкам |
| Сигналы | `xau/strategies.py` | H1 и H2 из предрегистрации и базовые линии. Каждое решение использует только данные до момента решения |
| Исполнение в бэктесте | `xau/backtest.py` | Вход и выход по следующей минуте, спред, проскальзывание, комиссии, частичное исполнение по объёму, стоп по mark price с худшей ценой исполнения, funding |
| Исследование | `xau/research.py`, `xau/report.py` | Dev и holdout, стресс-расходы, разрывы данных, сравнение со случайной стороной и «всегда лонг», вердикт |
| Проверка биржи и аккаунта | `tools/check_exchange.py` | Только чтение: exchangeInfo, fundingInfo, комиссия, режим позиции, права ключа |
| Запись стакана | `xau/bookrec.py`, `tools/record_book.py` | Поток diff depth + снимок, контроль `U/u/pu`, задержки, разрывов, переподключений; JSONL по дням |
| Тесты | `tests/` | Отсутствие заглядывания вперёд, механика исполнения, логика синхронизации стакана |

## Команды (Windows PowerShell)

```powershell
cd C:\путь\к\Qionex
git fetch origin claude/binance-btcusdt-bot-7xlhz8
git checkout claude/binance-btcusdt-bot-7xlhz8
cd xau_research
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt

python -m pytest -q                         # тесты
python tools\inventory.py XAUUSDT           # что есть в архиве
python tools\download.py                    # загрузка (~200 МБ без полного aggTrades)
python -m xau.research                      # исследование → reports\results.json, verdict.json, trades_*.csv
python -m xau.report                        # reports\REPORT.md
Get-Content .\reports\REPORT.md -Encoding UTF8

# Проверка контракта без ключа:
python tools\check_exchange.py
# С ключом ТОЛЬКО НА ЧТЕНИЕ (без торговли и вывода, с ограничением по IP). Ключ задаётся только в текущем окне,
# не сохраняется в файлах и не отправляется в чат:
$env:BINANCE_API_KEY = Read-Host "API key"
$env:BINANCE_API_SECRET = Read-Host "API secret" -MaskInput
python tools\check_exchange.py
Remove-Item Env:BINANCE_API_KEY, Env:BINANCE_API_SECRET

# Запись публичного стакана на 60 минут (адреса WebSocket сначала сверить с документацией):
python tools\record_book.py --minutes 60
```

`-MaskInput` работает в PowerShell 7. В Windows PowerShell 5.1 используйте `-AsSecureString`
и преобразуйте строку, либо задайте переменные в системных настройках пользователя.
