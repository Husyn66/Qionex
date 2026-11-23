# 🌍 Земляки — супер-апп сообщества туркменистанцев за рубежом

Telegram-экосистема взаимопомощи для диаспоры в любой стране мира (Турция, ОАЭ, ЕС, США, Кипр,
Южная Корея, СНГ и т.д.): **бот-модератор супергруппы-форума** + **Telegram Mini App** с каталогом
проверенных специалистов, доской работы и жилья, попутчиками для посылок и «Кармой земляка».

Главная фича — **трёхступенчатая система модерации** (regex/стоп-слова → AI-анализ текста и
изображений → «песочница» для новичков). Её проходит каждое сообщение в чате и каждое объявление.

---

## Содержание

1. [Архитектура](#архитектура)
2. [Структура проекта](#структура-проекта)
3. [Схема базы данных](#схема-базы-данных)
4. [Как работает модерация](#как-работает-модерация)
5. [Быстрый старт: `docker compose up --build`](#быстрый-старт)
6. [Настройка Telegram: бот, Mini App, супергруппа с темами](#настройка-telegram)
7. [Команды бота](#команды-бота)
8. [Разработка без Docker](#разработка-без-docker)
9. [Тесты](#тесты)
10. [Безопасность](#безопасность)

---

## Архитектура

```
                       ┌──────────────── Telegram ────────────────┐
                       │  Супергруппа-форум   Mini App   Личка бота │
                       └──────┬─────────────────┬────────────┬─────┘
             updates (polling │ или webhook)    │ HTTPS      │
                              ▼                 ▼            │
 ┌───────────────┐     ┌─────────────┐    ┌──────────┐       │
 │  bot (aiogram │◄────┤   Caddy     │◄───┤ miniapp  │ React 19 + Vite + Tailwind
 │  + APScheduler)     │ (HTTPS, LE) │    │ (nginx)  │ /api, /media → api
 └──────┬────────┘     └─────────────┘    └────┬─────┘
        │   ModerationEngine (общий код)       │
        │   prefilter → OpenAI → policy        ▼
        │                               ┌────────────┐
        ├──────────────────────────────►│ api FastAPI│  валидация initData (HMAC-SHA256)
        ▼                               └─────┬──────┘
 ┌────────────┐   ┌───────────┐               │
 │ PostgreSQL │◄──┤  Redis    │◄──────────────┘
 │ 16 (+Alembic)  │ FSM, кэш вердиктов, rate-limit, антифлуд, очереди повторной AI-проверки
 └────────────┘   └───────────┘
```

| Сервис     | Что делает |
|------------|-----------|
| `postgres` | PostgreSQL 16 — пользователи, страны/города, объявления, модерация, санкции, карма |
| `redis`    | FSM бота, кэш AI-вердиктов, rate-limit, антифлуд/антирейд, очереди повторов |
| `migrate`  | одноразовый: `alembic upgrade head` + справочник стран (+ демо-контент при `SEED_DEMO=true`) |
| `api`      | FastAPI — REST API Mini App, загрузка фото, админ-API |
| `bot`      | aiogram 3 — онбординг/капча, модерация форума, карма, админ-команды, APScheduler (дайджест, повторы AI, housekeeping), webhook-сервер в режиме `BOT_MODE=webhook` |
| `miniapp`  | nginx со статикой React-приложения, проксирует `/api` и `/media` на `api` (один origin) |
| `caddy`    | автоматический HTTPS (Let's Encrypt) для Mini App и webhook |

## Структура проекта

```
.
├── docker-compose.yml          # весь стек одной командой
├── Caddyfile                   # HTTPS reverse proxy
├── .env.example                # все переменные с описанием
├── backend/
│   ├── Dockerfile, docker-entrypoint.sh (migrate | api | bot)
│   ├── requirements*.txt, alembic.ini, ruff.toml, pytest.ini
│   ├── alembic/versions/0001_initial_schema.py
│   ├── app/
│   │   ├── config.py           # pydantic-settings
│   │   ├── core/               # security.py (initData HMAC), redis, logging
│   │   ├── db/                 # Base, async engine/session
│   │   ├── models/             # SQLAlchemy 2.0: user, geo, catalog, moderation, enums
│   │   ├── schemas/            # Pydantic-схемы API (+ admin)
│   │   ├── moderation/         # ⭐ Security Engine
│   │   │   ├── normalize.py    #   анти-обфускация: транслит RU/TK→lat, гомоглифы, leet, «п.о.р.н.о»
│   │   │   ├── wordlists.py    #   стоп-слова RU/TK/EN (жёсткие и «подозрительные»)
│   │   │   ├── prefilter.py    #   ступень 1: regex, ссылки/инвайты, сокращатели, спам-эвристики
│   │   │   ├── ai.py           #   ступень 2: omni-moderation + LLM-классификатор, circuit breaker
│   │   │   ├── engine.py       #   оркестрация, кэш, объединение вердиктов, fallback
│   │   │   ├── antispam.py     #   флуд, дубликаты, рейды, rate-limit (Redis)
│   │   │   └── policy.py       #   категория → санкция (бан/мут/предупреждение), эскалация
│   │   ├── services/           # карма, санкции, модерация объявлений + очередь, дайджест, темы, медиа
│   │   ├── api/                # FastAPI: deps (auth), routers/{me,meta,services,listings,trips,deals,uploads,admin}
│   │   ├── bot/                # aiogram: handlers/{onboarding,group,admin}, enforcement, scheduler, main
│   │   └── seed.py             # 16 стран, ~50 городов, демо-контент
│   └── tests/                  # initData, пре-фильтр, движок, AI с замоканным OpenAI
└── miniapp/
    ├── Dockerfile, nginx.conf, vite.config.ts, tsconfig.json
    └── src/
        ├── lib/                # telegram.ts (SDK), api.ts, nav.tsx (стек экранов ↔ BackButton), geo.tsx, types, labels
        ├── hooks/              # useMainButton (нативная MainButton), react-query хуки
        ├── components/         # UI-кит, скелетоны, bottom sheet, фильтр стран/городов, загрузка фото
        └── screens/            # Services, Board (работа/жильё), Trips, Profile, детали, формы, Admin, RulesGate
```

## Схема базы данных

```
countries ──< cities
    │
users (id = Telegram ID; karma, is_verified, warnings, rules_accepted_at, joined_group_at, group_messages_count)
    ├──< service_providers ──< reviews            каталог «проверенных своих» + рейтинг
    ├──< listings (job_vacancy | job_resume | housing_offer | housing_request, attributes JSONB)
    ├──< trips (маршрут страна/город → страна/город, дата, carry[], кг, статус)
    ├──< deals (initiator ↔ counterparty по объекту) → подтверждение = карма обоим
    ├──< karma_events (уникальность: даритель+получатель+сообщение+причина)
    ├──< moderation_events (источник, категории, score, действие, разбор админом)
    └──< sanctions (warn | mute | ban, срок, кем выдана/снята)
forum_topics (chat_id, thread_id, key: rules | jobs | … | country:TR)
```

У всех модерируемых сущностей общий набор полей: `status` (`pending → approved | rejected | needs_review | archived`),
`moderation_reason`, `moderation_categories[]`, `moderation_score`, `moderation_attempts`, `published_at`, `views`.

## Как работает модерация

### Ступень 1 — мгновенный пре-фильтр (без сети, < 1 мс)
* Нормализация: NFKC, удаление zero-width символов, туркменские буквы (ä ç ň ö ş ü ý ž), транслитерация
  кириллицы, замена гомоглифов в смешанных словах (`пoрно` с латинской «o»), leet (`p0rn0`, `s3x`),
  схлопывание повторов (`пооорно`) и склейка разбитых слов (`п.о.р.н.о`, `p o r n o`).
* Стоп-слова RU/TK/EN: **жёсткие** (мгновенный блок) и **мягкие** (обязательная AI-проверка с подсказкой).
  Словари написаны с учётом туркменского: например, «миннетдар» (благодарю) не путается с запрещёнными словами.
* Ссылки: инвайты Telegram/WhatsApp/Discord, промо-ссылки `t.me`, сокращатели (`bit.ly`…),
  домены с adult/casino-ключами, скрытые ссылки в `text_link`-entity. Для новичков — любые ссылки вне allowlist.
* Спам-эвристики: массовые упоминания, КАПС, эмодзи-флуд, списки телефонов, «мусор».
* Redis: флуд (N сообщений за окно), повторы одного текста, **рейды** (один текст от 3+ аккаунтов).

### Ступень 2 — AI (асинхронно, параллельно)
* **OpenAI Moderation `omni-moderation-latest`** — текст + изображения (фото, статичные стикеры,
  превью видео/GIF/анимированных стикеров).
* **LLM-классификатор `gpt-4o-mini`** со строгим JSON-schema ответом: понимает контекст, сленг,
  транслит и завуалированные формулировки; знает разрешённый домен сообщества. Ловит то, чего нет
  в moderation API: **политику и призывы к протестам, мошенничество, наркотики, оффтоп в объявлениях**.
* Вердикты объединяются (берётся самый строгий), кэшируются в Redis по хэшу нормализованного текста.
* **Fallback**: таймауты, повтор, circuit breaker. Если упал один из двух вызовов — решает второй
  (а при политических/скам-подсказках пре-фильтра — «спорное» → модератор). Если оба недоступны:
  * сообщение новичка удаляется (fail-closed),
  * сообщение обычного участника публикуется и встаёт в очередь пост-проверки с экспоненциальной задержкой,
  * объявление остаётся `pending` и перепроверяется воркером; после `MODERATION_MAX_RETRIES` — к модератору.

### Ступень 3 — «Песочница» и вход в сообщество
* Вход только через бота: заявка на вступление → капча (эмодзи) → принятие правил → бот одобряет заявку.
  Вошедшие напрямую остаются read-only до прохождения проверки.
* Первые **24 часа И первые 3 сообщения**: нельзя ссылки, пересылки и медиа; каждое сообщение — strict-AI.
  Спам/инвайт от новичка = бан (почти всегда бот).

### Санкции (`app/moderation/policy.py`)
| Категория | Действие |
|---|---|
| 18+, интим-услуги, наркотики, мошенничество, экстремизм, сексуализация несовершеннолетних | удаление + **бан** |
| насилие/угрозы | удаление + мут 24 ч |
| разжигание розни | удаление + мут 12 ч |
| политика, призывы к протестам | удаление + мут 6 ч |
| ссылки/инвайты | удаление + предупреждение (2-е → мут) |
| спам/флуд | удаление + мут |

После `WARNINGS_BEFORE_BAN` предупреждений — автобан. Каждое срабатывание пишется в `moderation_events`
и в админ-канал с кнопками **«Снять санкции» / «Ложное срабатывание» / «Забанить»**; спорные — с кнопками
**«Удалить и наказать» / «Всё в порядке»**.

---

## Быстрый старт

Нужны: сервер с Docker и Docker Compose v2, домен с A-записью на IP сервера (для HTTPS).

```bash
git clone <repo> && cd <repo>
cp .env.example .env
nano .env          # минимум: BOT_TOKEN, BOT_USERNAME, ADMIN_IDS, OPENAI_API_KEY, DOMAIN, PUBLIC_BASE_URL, MINIAPP_URL
docker compose up --build -d
docker compose logs -f bot api
```

Что произойдёт:
1. поднимутся `postgres` и `redis`;
2. `migrate` применит миграции Alembic и заполнит справочник стран/городов (и демо-контент, если `SEED_DEMO=true`);
3. запустятся `api`, `bot` (polling), `miniapp` и `caddy`, который сам получит сертификат Let's Encrypt для `DOMAIN`.

Проверка: `https://<DOMAIN>/health` → `{"status":"ok","ai":true}`.

> Локально без домена: оставьте `DOMAIN=localhost` — Mini App будет на `https://localhost` (самоподписанный
> сертификат Caddy) и на `http://localhost:8080`. Для теста внутри Telegram нужен публичный HTTPS —
> используйте, например, `cloudflared tunnel --url http://localhost:8080` и подставьте выданный адрес в `MINIAPP_URL`.

### Какие токены нужны

| Переменная | Где взять |
|---|---|
| `BOT_TOKEN` | [@BotFather](https://t.me/BotFather) → `/newbot` |
| `BOT_USERNAME` | username бота без `@` |
| `OPENAI_API_KEY` | <https://platform.openai.com/api-keys> (нужен доступ к `omni-moderation-latest` и `gpt-4o-mini`). Можно указать любой OpenAI-совместимый endpoint через `OPENAI_BASE_URL` |
| `ADMIN_IDS` | ваш Telegram ID — узнать у [@userinfobot](https://t.me/userinfobot) |
| `COMMUNITY_CHAT_ID`, `ADMIN_LOG_CHAT_ID` | см. ниже, шаг 3 |

Полное описание всех переменных — в [`.env.example`](.env.example).

---

## Настройка Telegram

### 1. Бот в @BotFather
1. `/newbot` → получите `BOT_TOKEN`.
2. `/setprivacy` → **Disable** (бот должен видеть все сообщения группы; как админ он их видит и так, но так надёжнее).
3. `/setjoingroups` → **Enable** (на время настройки; после добавления в группу можно выключить).

### 2. Mini App
1. `/newapp` → выберите бота → название, описание, картинка 640×360 →
   **Web App URL**: `https://<DOMAIN>/` → **short name**, например `app` (впишите его в `MINIAPP_SHORT_NAME`).
   Ссылка на приложение: `https://t.me/<BOT_USERNAME>/<short_name>`; бот публикует deep-link'и вида
   `…?startapp=listing_12`, `trip_3`, `service_5`, `profile`.
2. Кнопка меню: бот сам ставит кнопку «Приложение» (`MINIAPP_URL`) при старте. Вручную — `/setmenubutton`.
3. Вход в Mini App не требует пароля: бэкенд проверяет подпись `initData` (HMAC-SHA256 от `BOT_TOKEN`)
   на каждом запросе и срок её жизни (`INIT_DATA_TTL_SECONDS`).

### 3. Супергруппа-форум с темами
1. Создайте группу → **Настройки → Тип группы**: публичная или приватная → включите **Темы (Topics)**.
2. **Настройки → Тип группы → «Одобрение новых участников» (Approve new members)** — включите:
   вступление пойдёт через заявки, а бот проведёт капчу и принятие правил в личке.
3. Добавьте бота **администратором** с правами: *удаление сообщений*, *блокировка пользователей*,
   *пригласительные ссылки* (нужно для одобрения заявок), *закрепление*, *управление темами*.
4. Узнайте ID группы: напишите в неё любое сообщение и откройте
   `https://api.telegram.org/bot<BOT_TOKEN>/getUpdates` (поле `chat.id`, вида `-100…`) → `COMMUNITY_CHAT_ID`.
   Пока бот работает в polling, удобнее временно оставить `COMMUNITY_CHAT_ID=0` и переслать сообщение
   из группы боту [@RawDataBot](https://t.me/RawDataBot).
5. Создайте **приватный канал/группу для логов**, добавьте бота админом → его ID в `ADMIN_LOG_CHAT_ID`.
6. `docker compose up -d` (перезапуск с новыми переменными) → в группе от имени админа: **`/setup_topics`**.
   Бот создаст ветки: «📜 Правила и навигация», «💬 Общий чат», «💼 Работа», «🏠 Жильё»,
   «✈️ Попутчики и посылки», «🛠 Услуги и бизнес», «📑 Документы и визы», «🎪 Ярмарка недели»
   и по ветке на каждую активную страну. «Правила» и «Ярмарка» — только для чтения.
7. Дайджест «Ярмарка недели» публикуется каждую пятницу (`DIGEST_DAY_OF_WEEK`, `DIGEST_HOUR`, `TIMEZONE`)
   в ветку «🎪 Ярмарка недели» или в `DIGEST_CHAT_ID`/`DIGEST_THREAD_ID`. Вручную: `/digest_now`.

### 4. Webhook вместо polling (опционально, продакшен)
`BOT_MODE=webhook`, `PUBLIC_BASE_URL=https://<DOMAIN>`, `WEBHOOK_SECRET=<случайная строка>` →
бот поднимет сервер на `bot:8081`, Caddy проксирует `https://<DOMAIN>/tg/webhook`, бот сам вызовет `setWebhook`.

---

## Команды бота

**Участникам (личка):** `/start` (проверка и правила), `/app`, `/rules`, `/karma`, `/top`, `/help`.
**В группе:** `/karma` (ответом — карма другого), `/top`, `/rules`, `/app`, а также `/thanks` ответом на сообщение.

**Карма земляка:** ответ на сообщение словами «спасибо / рахмат / sag boluň / миннетдар / thanks…» или
реакция 🙏 ❤ 👍 🔥 → +1 автору. Анти-накрутка: себе нельзя, одна пара людей — раз в `KARMA_COOLDOWN_HOURS`,
не более `KARMA_DAILY_LIMIT` в сутки. Подтверждённая сделка из Mini App: +3 владельцу объявления, +1 инициатору.
При `VERIFIED_KARMA_THRESHOLD` и отсутствии нарушений — статус **«Проверенный участник»**.

**Администраторам:**

| Команда | Действие |
|---|---|
| `/stats` | статистика сообщества и фильтра |
| `/queue` | объявления на ручной проверке с кнопками одобрить/отклонить |
| `/ban`, `/mute [мин]`, `/warn` | ответом на сообщение в группе или с `id/@username` |
| `/unban <id\|@user>` | снять все санкции (разбан + размут) |
| `/verify <id\|@user>` | выдать/снять «Проверенный участник» |
| `/karma_add <id\|@user> <n>` | ручная корректировка кармы |
| `/addcountry PL 🇵🇱 Польша\|Poland\|Polşa` | добавить страну |
| `/addcity PL Гданьск\|Gdansk\|Gdansk` | добавить город |
| `/setup_topics` | (в группе) создать недостающие ветки |
| `/digest_now` | опубликовать дайджест сейчас |

**Админ-панель в Mini App** (Профиль → «Админ-панель», видна пользователям из `ADMIN_IDS`): статистика и
график нарушений, очередь ручной модерации, лента срабатываний AI-фильтра с отметкой «ложное срабатывание»
(автоматически снимает санкции), активные баны/муты с разбаном, управление странами и городами, превью и публикация дайджеста.

---

## Разработка без Docker

```bash
# Backend (Python 3.12+), нужны локальные PostgreSQL 16 и Redis
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
export DATABASE_URL=postgresql+asyncpg://diaspora:diaspora@localhost:5432/diaspora REDIS_URL=redis://localhost:6379/0 \
       MEDIA_DIR=./media BOT_TOKEN=<token> ENVIRONMENT=development DEV_AUTH_BYPASS=true ADMIN_IDS=1
alembic upgrade head && python -m app.seed
uvicorn app.api.main:app --reload --port 8000      # API + Swagger на /api/docs
python -m app.bot.main                             # бот (в другом терминале)

# Mini App
cd miniapp
npm install
VITE_DEV_USER_ID=1 npm run dev                     # http://localhost:5173 — открывается и в обычном браузере
```

В браузерном dev-режиме Telegram-окружение мокается (`mockTelegramEnv`), а запросы идут с заголовком
`Authorization: dev <id>` — бэкенд принимает его **только** при `ENVIRONMENT=development` и `DEV_AUTH_BYPASS=true`.
Нативные MainButton/BackButton в браузере заменяются кнопками на странице.

Новая миграция после изменения моделей: `alembic revision --autogenerate -m "..."`.

## Тесты

```bash
cd backend && pytest            # 49 тестов: initData HMAC, нормализация/пре-фильтр, движок, AI-клиент на моке OpenAI, карма
ruff check . && ruff format --check .
cd ../miniapp && npm run typecheck && npm run build
```

## Безопасность

* `initData` проверяется по алгоритму Telegram (HMAC-SHA256, `WebAppData`), с TTL и защитой от подмены/дублей ключей.
* Пользователь не может видеть чужие неопубликованные объявления; админ-эндпоинты — только для `ADMIN_IDS`/`is_admin`.
* Rate-limit на создание объявлений, отзывов, сделок и загрузок (Redis).
* Загружаемые изображения проверяются Pillow, перекодируются в JPEG (удаляются EXIF и полиглот-нагрузки),
  уменьшаются и проходят AI-модерацию до сохранения.
* Ссылки в объявлениях запрещены, контакты — только Telegram username.
* Контейнеры бэкенда работают от непривилегированного пользователя; секреты — только в `.env` (в `.gitignore`).
