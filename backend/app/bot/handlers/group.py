"""Community supergroup: real-time three-stage moderation, sandbox, karma, member commands."""

from __future__ import annotations

import contextlib
import html
import json
import logging
from datetime import UTC, datetime

from aiogram import Bot, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.types import Message, MessageReactionUpdated, ReactionTypeEmoji
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import texts
from app.bot.enforcement import (
    CHAT_RETRY_QUEUE,
    enqueue_chat_retry,
    flag_for_review,
    punish,
)
from app.bot.filters import IsCommunity, is_chat_admin
from app.bot.handlers.onboarding import RESTRICTED_KEY
from app.bot.media import collect_images
from app.bot.utils import (
    delete_later,
    has_link_entities,
    has_media,
    hidden_links,
    message_text,
    safe_delete,
    spawn,
)
from app.config import settings
from app.db.session import SessionFactory
from app.models import ModerationEvent, User
from app.models.enums import KarmaReason, ModerationAction, SanctionType
from app.moderation import (
    Category,
    Context,
    Decision,
    ModerationEngine,
    ModerationInput,
    Verdict,
)
from app.moderation.antispam import AntiSpam, hit_rate_limit
from app.moderation.policy import Penalty
from app.moderation.prefilter import extract_links
from app.services import notifier
from app.services.karma import award, is_thanks
from app.services.links import bot_link, miniapp_link
from app.services.sanctions import READ_ONLY
from app.services.topics import READ_ONLY_KEYS, topic_by_thread
from app.services.users import is_sandboxed, upsert_user

log = logging.getLogger(__name__)
router = Router(name="group")

SERVICE_CONTENT = {
    "new_chat_members",
    "left_chat_member",
    "new_chat_title",
    "new_chat_photo",
    "delete_chat_photo",
    "pinned_message",
    "forum_topic_created",
    "forum_topic_edited",
    "forum_topic_closed",
    "forum_topic_reopened",
    "general_forum_topic_hidden",
    "general_forum_topic_unhidden",
    "video_chat_started",
    "video_chat_ended",
    "video_chat_scheduled",
    "video_chat_participants_invited",
    "message_auto_delete_timer_changed",
    "migrate_to_chat_id",
    "migrate_from_chat_id",
    "boost_added",
    "chat_background_set",
}
AUTHOR_TTL = 7 * 86400
MAX_CHAT_RETRIES = 6


def _author_key(chat_id: int, message_id: int) -> str:
    return f"msg:author:{chat_id}:{message_id}"


async def _load_user(session: AsyncSession, redis: Redis, message: Message) -> User:
    tg = message.from_user
    if await redis.set(f"bot:seen:{tg.id}", 1, ex=600, nx=True):
        return await upsert_user(session, tg)
    user = await session.get(User, tg.id)
    return user or await upsert_user(session, tg)


async def _notice(bot: Bot, redis: Redis, message: Message, text: str, key: str, ttl: int = 300) -> None:
    """Rate-limited, self-destructing notice in the topic."""
    if not await redis.set(f"notice:{key}:{message.from_user.id}", 1, ex=ttl, nx=True):
        return
    with contextlib.suppress(TelegramAPIError):
        note = await bot.send_message(message.chat.id, text, message_thread_id=message.message_thread_id)
        delete_later(bot, message.chat.id, note.message_id, 45)


# ====================================================================== main pipeline
@router.message(IsCommunity())
@router.edited_message(IsCommunity())
async def on_community_message(
    message: Message, bot: Bot, session: AsyncSession, redis: Redis, engine: ModerationEngine, antispam: AntiSpam
) -> None:
    if message.content_type in SERVICE_CONTENT or message.is_automatic_forward:
        return
    edited = message.edit_date is not None
    chat_id = message.chat.id

    # Messages sent on behalf of other channels/groups = promo spam.
    if message.sender_chat and message.sender_chat.id != chat_id:
        await safe_delete(message)
        return
    if message.from_user is None or message.from_user.is_bot:
        return
    if await is_chat_admin(bot, redis, chat_id, message.from_user.id):
        if not edited:
            await _member_commands(message, bot, session, redis)
        return

    user = await _load_user(session, redis, message)
    if user.is_banned:
        await safe_delete(message)
        with contextlib.suppress(TelegramAPIError):
            await bot.ban_chat_member(chat_id, user.id)
        return

    # ---- mandatory rules acceptance -------------------------------------------------
    if user.rules_accepted_at is None:
        await safe_delete(message)
        with contextlib.suppress(TelegramAPIError):
            await bot.restrict_chat_member(chat_id, user.id, READ_ONLY)
        await redis.set(RESTRICTED_KEY.format(user.id), chat_id, ex=7 * 86400)
        if user.joined_group_at is None:
            user.joined_group_at = datetime.now(UTC)
            await session.commit()
        if await redis.set(f"notice:verify:{user.id}", 1, ex=600, nx=True):
            with contextlib.suppress(TelegramAPIError):
                note = await bot.send_message(
                    chat_id,
                    texts.VERIFY_FIRST.format(mention=notifier.user_link(user.id, user.display_name)),
                    message_thread_id=message.message_thread_id,
                    reply_markup=notifier.kb([[("✅ Пройти проверку", bot_link("verify"))]]),
                )
                delete_later(bot, chat_id, note.message_id, 120)
        return

    # ---- read-only topics (rules, digest) --------------------------------------------
    topic = await topic_by_thread(session, chat_id, message.message_thread_id if message.is_topic_message else None)
    if topic and topic.key in READ_ONLY_KEYS:
        await safe_delete(message)
        return

    text = message_text(message)
    sandbox = is_sandboxed(user)
    common = dict(
        user=user, chat_id=chat_id, message_id=message.message_id, thread_id=message.message_thread_id, text=text
    )

    # ---- stage 1a: flood / duplicates / raids ----------------------------------------
    if not edited and await antispam.is_flood(chat_id, user.id):
        verdict = Verdict(Decision.BLOCK, [Category.SPAM], 1.0, "Флуд: слишком много сообщений подряд", "antispam")
        await punish(
            bot,
            session,
            verdict=verdict,
            sandbox=sandbox,
            penalty=Penalty(SanctionType.MUTE, minutes=30, counts_as_warning=False),
            **common,
        )
        return
    if text and not edited:
        dup = await antispam.duplicate_kind(chat_id, user.id, text)
        if dup:
            verdict = Verdict(
                Decision.BLOCK,
                [Category.SPAM],
                1.0,
                "Массовая рассылка (рейд)" if dup == "raid" else "Повтор одного и того же сообщения",
                "antispam",
            )
            penalty = Penalty(SanctionType.BAN) if (dup == "raid" and sandbox) else None
            await punish(bot, session, verdict=verdict, sandbox=sandbox, penalty=penalty, **common)
            return

    # ---- stage 3 (cheap part): sandbox restrictions ----------------------------------
    if sandbox:
        violation = None
        if message.forward_origin:
            violation = "пересылка"
        elif has_media(message):
            violation = "медиа"
        elif has_link_entities(message) or extract_links(text):
            violation = "ссылка"
        if violation:
            await safe_delete(message)
            session.add(
                ModerationEvent(
                    user_id=user.id,
                    chat_id=chat_id,
                    message_id=message.message_id,
                    thread_id=message.message_thread_id,
                    source="sandbox",
                    decision="block",
                    action=ModerationAction.DELETED.value,
                    categories=[],
                    score=0.0,
                    reason=f"Песочница: {violation}",
                    content_excerpt=text[:1000],
                )
            )
            await session.commit()
            await _notice(
                bot,
                redis,
                message,
                texts.SANDBOX_NOTICE.format(
                    mention=notifier.user_link(user.id, user.display_name),
                    hours=settings.sandbox_hours,
                    messages=settings.sandbox_messages,
                ),
                "sandbox",
            )
            return

    # ---- stage 1b: regex / blacklist pre-filter --------------------------------------
    data = ModerationInput(text=text, context=Context.CHAT, strict=sandbox, allow_links=not sandbox)
    pre = engine.prefilter(data, hidden_links(message))
    if pre.blocked:
        verdict = Verdict(Decision.BLOCK, pre.categories, 1.0, pre.reason, "prefilter", pre.matches)
        await punish(bot, session, verdict=verdict, sandbox=sandbox, **common)
        return

    if not edited:
        user.group_messages_count += 1
        await session.commit()
        await redis.set(_author_key(chat_id, message.message_id), user.id, ex=AUTHOR_TTL)
        await _maybe_thanks(message, bot, session, redis, user)
        await _member_commands(message, bot, session, redis)

    # ---- stage 2: AI analysis (async, does not block the update loop) ----------------
    spawn(_ai_stage(bot, redis, engine, message, user.id, data, pre, sandbox))


async def _ai_stage(
    bot: Bot,
    redis: Redis,
    engine: ModerationEngine,
    message: Message,
    user_id: int,
    data: ModerationInput,
    pre,
    sandbox: bool,
) -> None:
    try:
        if has_media(message):
            data.images = await collect_images(bot, message)
        verdict = await engine.check_ai(data, pre)
        if verdict.decision == Decision.ALLOW:
            return
        async with SessionFactory() as session:
            user = await session.get(User, user_id)
            if user is None:
                return
            common = dict(
                user=user,
                chat_id=message.chat.id,
                message_id=message.message_id,
                thread_id=message.message_thread_id,
                text=data.text,
            )
            if verdict.decision == Decision.BLOCK:
                await punish(bot, session, verdict=verdict, sandbox=sandbox, **common)
            elif verdict.decision == Decision.REVIEW:
                if sandbox:  # fail-closed for newcomers: remove, no sanction
                    await punish(
                        bot,
                        session,
                        verdict=verdict,
                        sandbox=True,
                        penalty=Penalty(None, counts_as_warning=False),
                        **common,
                    )
                else:
                    await flag_for_review(bot, session, verdict=verdict, **common)
            else:  # UNAVAILABLE
                if sandbox:
                    await safe_delete(message)
                    await _notice(
                        bot,
                        redis,
                        message,
                        f"{notifier.user_link(user.id, user.display_name)}, проверка сообщений временно "
                        "недоступна — попробуйте отправить через пару минут.",
                        "ai-down",
                        120,
                    )
                else:
                    await enqueue_chat_retry(
                        redis,
                        {
                            "chat_id": message.chat.id,
                            "message_id": message.message_id,
                            "thread_id": message.message_thread_id,
                            "user_id": user.id,
                            "text": data.text,
                            "attempt": 1,
                        },
                    )
    except Exception:  # background task: never crash silently
        log.exception("AI stage failed for message %s", message.message_id)


async def process_chat_retry_queue(bot: Bot, redis: Redis, engine: ModerationEngine) -> int:
    """Post-hoc re-check of chat messages that were published while the AI was unavailable."""
    now = datetime.now(UTC).timestamp()
    items = await redis.zrangebyscore(CHAT_RETRY_QUEUE, 0, now, start=0, num=30)
    done = 0
    for raw in items:
        if not await redis.zrem(CHAT_RETRY_QUEUE, raw):
            continue
        payload = json.loads(raw)
        data = ModerationInput(text=payload["text"], context=Context.CHAT)
        verdict = await engine.check(data)
        async with SessionFactory() as session:
            user = await session.get(User, payload["user_id"])
            if user is None:
                continue
            common = dict(
                user=user,
                chat_id=payload["chat_id"],
                message_id=payload["message_id"],
                thread_id=payload.get("thread_id"),
                text=payload["text"],
            )
            if verdict.decision == Decision.BLOCK:
                await punish(bot, session, verdict=verdict, sandbox=False, announce=False, **common)
            elif verdict.decision == Decision.REVIEW:
                await flag_for_review(bot, session, verdict=verdict, **common)
            elif verdict.decision == Decision.UNAVAILABLE:
                attempt = int(payload.get("attempt", 1)) + 1
                if attempt > MAX_CHAT_RETRIES:
                    verdict.reason = "AI был недоступен — сообщение не проверено"
                    await flag_for_review(bot, session, verdict=verdict, **common)
                else:
                    await enqueue_chat_retry(redis, {**payload, "attempt": attempt}, delay=60 * 2**attempt)
        done += 1
    return done


# ====================================================================== karma
async def _maybe_thanks(message: Message, bot: Bot, session: AsyncSession, redis: Redis, user: User) -> None:
    reply = message.reply_to_message
    if not reply or reply.forum_topic_created or not reply.from_user or reply.from_user.is_bot:
        return
    if reply.from_user.id == user.id or not is_thanks(message.text):
        return
    receiver = await session.get(User, reply.from_user.id) or await upsert_user(session, reply.from_user)
    karma = await award(
        session,
        redis,
        giver_id=user.id,
        receiver_id=receiver.id,
        amount=1,
        reason=KarmaReason.THANKS_REPLY,
        chat_id=message.chat.id,
        message_id=reply.message_id,
    )
    if karma is None:
        return
    with contextlib.suppress(TelegramAPIError):
        await message.react([ReactionTypeEmoji(emoji="🙏")])
    with contextlib.suppress(TelegramAPIError):
        note = await message.reply(
            f"🌟 +1 к карме земляка для {notifier.user_link(receiver.id, receiver.display_name)} (теперь {karma})"
        )
        delete_later(bot, message.chat.id, note.message_id, 30)


@router.message_reaction(IsCommunity())
async def on_reaction(event: MessageReactionUpdated, session: AsyncSession, redis: Redis) -> None:
    if event.user is None or event.user.is_bot:
        return
    thanks = set(settings.thanks_reaction_emojis)
    old = {r.emoji for r in event.old_reaction if isinstance(r, ReactionTypeEmoji)}
    new = {r.emoji for r in event.new_reaction if isinstance(r, ReactionTypeEmoji)}
    if not ((new - old) & thanks):
        return
    author_id = await redis.get(_author_key(event.chat.id, event.message_id))
    if not author_id or int(author_id) == event.user.id:
        return
    giver = await session.get(User, event.user.id)
    if giver is None or giver.is_banned or giver.rules_accepted_at is None:
        return
    await award(
        session,
        redis,
        giver_id=giver.id,
        receiver_id=int(author_id),
        amount=1,
        reason=KarmaReason.THANKS_REACTION,
        chat_id=event.chat.id,
        message_id=event.message_id,
    )


# ====================================================================== member commands
async def _member_commands(message: Message, bot: Bot, session: AsyncSession, redis: Redis) -> None:
    text = (message.text or "").strip()
    if not text.startswith("/"):
        return
    command = text.split()[0].split("@")[0].lower()
    if command not in {"/karma", "/top", "/rules", "/app"}:
        return
    if await hit_rate_limit(redis, f"rl:cmd:{message.from_user.id}", 5, 60):
        return
    reply_text: str | None = None
    if command == "/karma":
        target_tg = (
            message.reply_to_message.from_user
            if (
                message.reply_to_message
                and not message.reply_to_message.forum_topic_created
                and message.reply_to_message.from_user
            )
            else message.from_user
        )
        target = await session.get(User, target_tg.id)
        karma = target.karma if target else 0
        badge = " ✅ Проверенный участник" if target and target.is_verified else ""
        reply_text = f"🌟 Карма {notifier.user_link(target_tg.id, target_tg.full_name)}: <b>{karma}</b>{badge}"
    elif command == "/top":
        rows = (
            (
                await session.execute(
                    select(User).where(User.is_banned.is_(False), User.karma > 0).order_by(User.karma.desc()).limit(10)
                )
            )
            .scalars()
            .unique()
            .all()
        )
        medals = ["🥇", "🥈", "🥉"] + ["▫️"] * 7
        lines = [f"{medals[i]} {html.escape(u.display_name)} — {u.karma}" for i, u in enumerate(rows)]
        reply_text = "🏆 <b>Топ земляков по карме</b>\n" + ("\n".join(lines) or "Пока пусто — помогайте друг другу!")
    elif command == "/rules":
        reply_text = texts.RULES
    elif command == "/app":
        reply_text = f'📲 <a href="{miniapp_link()}">Открыть супер-апп сообщества</a>'
    if reply_text:
        with contextlib.suppress(TelegramAPIError):
            note = await message.reply(reply_text)
            delete_later(bot, message.chat.id, note.message_id, 90)
            delete_later(bot, message.chat.id, message.message_id, 90)
