"""Turning a moderation verdict into actions in the community chat."""

from __future__ import annotations

import html
import json
import logging
from datetime import UTC, datetime

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import texts
from app.bot.utils import delete_later
from app.models import ModerationEvent, User
from app.models.enums import ModerationAction, SanctionType
from app.moderation import Verdict
from app.moderation.entities import CATEGORY_LABELS_RU
from app.moderation.policy import Penalty, penalty_for
from app.services import notifier
from app.services.sanctions import apply_penalty

log = logging.getLogger(__name__)

CHAT_RETRY_QUEUE = "moderation:chat_queue"
ACTION_BY_SANCTION = {
    SanctionType.BAN: ModerationAction.BANNED,
    SanctionType.MUTE: ModerationAction.MUTED,
    SanctionType.WARN: ModerationAction.WARNED,
}


async def punish(
    bot: Bot,
    session: AsyncSession,
    *,
    user: User,
    chat_id: int,
    message_id: int | None,
    thread_id: int | None,
    text: str,
    verdict: Verdict,
    sandbox: bool,
    penalty: Penalty | None = None,
    announce: bool = True,
) -> ModerationEvent:
    """Delete the message, apply the penalty, record the event and report to the admin log."""
    deleted = False
    if message_id:
        try:
            await bot.delete_message(chat_id, message_id)
            deleted = True
        except TelegramAPIError as exc:
            log.info("delete failed: %s", exc)

    event = ModerationEvent(
        user_id=user.id,
        chat_id=chat_id,
        message_id=message_id,
        thread_id=thread_id,
        source=verdict.source,
        decision=verdict.decision.value,
        action=ModerationAction.DELETED.value,
        categories=verdict.categories,
        score=verdict.score,
        reason=verdict.reason,
        content_excerpt=text[:2000],
        details={"matches": verdict.matches, "sandbox": sandbox, **verdict.details},
    )
    session.add(event)
    await session.flush()

    penalty = penalty or penalty_for(verdict.primary_category, sandbox=sandbox)
    applied = await apply_penalty(
        bot, session, user, chat_id, penalty, verdict.reason or "AI-модерация", event_id=event.id
    )
    if applied:
        event.action = ACTION_BY_SANCTION[applied].value
    elif not deleted:
        event.action = ModerationAction.NONE.value
    await session.commit()

    category = CATEGORY_LABELS_RU.get(verdict.primary_category or "", "нарушение правил")
    if announce and applied != SanctionType.BAN:
        try:
            note = await bot.send_message(
                chat_id,
                texts.BLOCKED_NOTICE.format(mention=notifier.user_link(user.id, user.display_name), category=category),
                message_thread_id=thread_id,
            )
            delete_later(bot, chat_id, note.message_id, 30)
        except TelegramAPIError:
            pass

    action_ru = {"banned": "🔨 бан", "muted": "🔇 мут", "warned": "⚠️ предупреждение"}.get(event.action, "🗑 удалено")
    await notifier.send_admin_log(
        f"🛡 <b>{html.escape(category)}</b> · {action_ru}\n"
        f"Пользователь: {notifier.user_link(user.id, user.display_name)} "
        f"{'@' + user.username if user.username else ''} (<code>{user.id}</code>)\n"
        f"Источник: {verdict.source} · score {verdict.score:.2f} · предупреждений: {user.warnings}"
        f"{' · песочница' if sandbox else ''}\n"
        f"Причина: {html.escape(verdict.reason or '—')}\n\n<blockquote>{notifier.excerpt(text)}</blockquote>",
        notifier.kb(
            [
                [("↩️ Снять санкции", f"mod:revoke:{event.id}"), ("✅ Ложное срабатывание", f"mod:fp:{event.id}")],
                [("🔨 Забанить", f"mod:ban:{event.id}")],
            ]
        ),
        bot=bot,
    )
    return event


async def flag_for_review(
    bot: Bot,
    session: AsyncSession,
    *,
    user: User,
    chat_id: int,
    message_id: int,
    thread_id: int | None,
    text: str,
    verdict: Verdict,
) -> None:
    """Borderline content from a regular member: keep the message, ask admins."""
    event = ModerationEvent(
        user_id=user.id,
        chat_id=chat_id,
        message_id=message_id,
        thread_id=thread_id,
        source=verdict.source,
        decision=verdict.decision.value,
        action=ModerationAction.HELD.value,
        categories=verdict.categories,
        score=verdict.score,
        reason=verdict.reason,
        content_excerpt=text[:2000],
        details={"matches": verdict.matches, **verdict.details},
    )
    session.add(event)
    await session.commit()
    link = ""
    if str(chat_id).startswith("-100"):
        link = f'\n<a href="https://t.me/c/{str(chat_id)[4:]}/{message_id}">Перейти к сообщению</a>'
    await notifier.send_admin_log(
        f"🕵️ <b>Спорное сообщение</b> · {notifier.categories_ru(verdict.categories)}\n"
        f"Пользователь: {notifier.user_link(user.id, user.display_name)} (<code>{user.id}</code>)\n"
        f"Причина: {html.escape(verdict.reason or '—')} · score {verdict.score:.2f}{link}\n\n"
        f"<blockquote>{notifier.excerpt(text)}</blockquote>",
        notifier.kb([[("🗑 Удалить и наказать", f"mod:del:{event.id}"), ("✅ Всё в порядке", f"mod:ok:{event.id}")]]),
        bot=bot,
    )


async def enqueue_chat_retry(redis: Redis, payload: dict, delay: int = 60) -> None:
    payload = {**payload, "queued_at": datetime.now(UTC).isoformat()}
    await redis.zadd(CHAT_RETRY_QUEUE, {json.dumps(payload, ensure_ascii=False): datetime.now(UTC).timestamp() + delay})
