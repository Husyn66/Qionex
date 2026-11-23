"""Bot entrypoint: `python -m app.bot.main` (polling or webhook, see BOT_MODE)."""

from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.redis import RedisStorage
from aiogram.types import (
    BotCommand,
    BotCommandScopeAllPrivateChats,
    MenuButtonWebApp,
    WebAppInfo,
)

from app.bot.handlers import admin, group, onboarding
from app.bot.middlewares.db import DbSessionMiddleware
from app.bot.scheduler import create_scheduler
from app.config import settings
from app.core.logging import setup_logging
from app.core.redis import redis
from app.moderation import ModerationEngine
from app.moderation.antispam import AntiSpam
from app.services.notifier import get_bot

log = logging.getLogger(__name__)


def create_dispatcher() -> Dispatcher:
    storage = RedisStorage.from_url(settings.redis_url)
    dp = Dispatcher(storage=storage)
    engine = ModerationEngine(settings, redis)
    dp["redis"] = redis
    dp["engine"] = engine
    dp["antispam"] = AntiSpam(redis, flood_max=settings.flood_max_messages, flood_window=settings.flood_window_seconds)
    middleware = DbSessionMiddleware()
    for observer in (
        dp.message,
        dp.edited_message,
        dp.callback_query,
        dp.chat_join_request,
        dp.chat_member,
        dp.message_reaction,
    ):
        observer.outer_middleware(middleware)
    # Order matters: admin commands -> private onboarding -> community moderation pipeline.
    dp.include_routers(admin.router, onboarding.router, group.router)
    return dp


async def setup_bot_ui(bot: Bot) -> None:
    await bot.set_my_commands(
        [
            BotCommand(command="start", description="Начать / пройти проверку"),
            BotCommand(command="app", description="Открыть супер-апп"),
            BotCommand(command="rules", description="Правила сообщества"),
            BotCommand(command="karma", description="Моя карма земляка"),
            BotCommand(command="top", description="Топ по карме"),
            BotCommand(command="help", description="Помощь"),
        ],
        scope=BotCommandScopeAllPrivateChats(),
    )
    if settings.miniapp_url.startswith("https://"):
        await bot.set_chat_menu_button(
            menu_button=MenuButtonWebApp(text="Приложение", web_app=WebAppInfo(url=settings.miniapp_url))
        )


async def run_polling() -> None:
    bot = get_bot()
    dp = create_dispatcher()
    scheduler = create_scheduler(bot, redis, dp["engine"])
    try:
        await setup_bot_ui(bot)
        scheduler.start()
        await bot.delete_webhook(drop_pending_updates=False)
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        if scheduler.running:
            scheduler.shutdown(wait=False)
        await bot.session.close()
        await dp.storage.close()
        await redis.aclose()


def run_webhook() -> None:
    """Webhook mode: a small FastAPI app receives updates (reverse proxy -> bot:8081)."""
    from contextlib import asynccontextmanager

    import uvicorn
    from aiogram.types import Update
    from fastapi import FastAPI, Header, HTTPException, Request

    bot = get_bot()
    dp = create_dispatcher()
    scheduler = create_scheduler(bot, redis, dp["engine"])

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        await setup_bot_ui(bot)
        await bot.set_webhook(
            f"{settings.public_base_url.rstrip('/')}{settings.webhook_path}",
            secret_token=settings.webhook_secret or None,
            allowed_updates=dp.resolve_used_update_types(),
        )
        scheduler.start()
        yield
        scheduler.shutdown(wait=False)
        await bot.session.close()

    app = FastAPI(lifespan=lifespan, docs_url=None, openapi_url=None)

    @app.post(settings.webhook_path)
    async def telegram_webhook(
        request: Request, x_telegram_bot_api_secret_token: str | None = Header(default=None)
    ) -> dict:
        if settings.webhook_secret and x_telegram_bot_api_secret_token != settings.webhook_secret:
            raise HTTPException(403, "bad secret")
        update = Update.model_validate(await request.json(), context={"bot": bot})
        await dp.feed_update(bot, update)
        return {"ok": True}

    @app.get("/health")
    async def health() -> dict:
        return {"status": "ok"}

    uvicorn.run(app, host="0.0.0.0", port=8081, log_level=settings.log_level.lower())


def main() -> None:
    setup_logging()
    if not settings.bot_token:
        raise SystemExit("BOT_TOKEN is not set")
    log.info("starting bot in %s mode (AI moderation: %s)", settings.bot_mode, settings.ai_enabled)
    if settings.bot_mode == "webhook":
        run_webhook()
    else:
        asyncio.run(run_polling())


if __name__ == "__main__":
    main()
