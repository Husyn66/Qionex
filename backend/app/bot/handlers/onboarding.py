"""Private chat: /start, human check (captcha), mandatory rules acceptance, join-request approval."""

from __future__ import annotations

import contextlib
import html
import logging
import random
from datetime import UTC, datetime

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import (
    IS_MEMBER,
    IS_NOT_MEMBER,
    ChatMemberUpdatedFilter,
    Command,
    CommandObject,
    CommandStart,
)
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.base import StorageKey
from aiogram.types import CallbackQuery, ChatJoinRequest, ChatMemberUpdated, Message
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import texts
from app.bot.filters import IsCommunity
from app.bot.keyboards import (
    CAPTCHA_ITEMS,
    captcha_keyboard,
    open_app_keyboard,
    rules_keyboard,
)
from app.bot.utils import delete_later
from app.config import settings
from app.models import User
from app.services import notifier
from app.services.links import bot_link
from app.services.sanctions import FULL_MEMBER, READ_ONLY
from app.services.users import upsert_user

log = logging.getLogger(__name__)
router = Router(name="onboarding")

MAX_ATTEMPTS = 3
JOIN_KEY = "onboarding:joinreq:{}"
RESTRICTED_KEY = "onboarding:restricted:{}"
LOCK_KEY = "onboarding:lock:{}"


class Onboarding(StatesGroup):
    captcha = State()
    rules = State()


async def start_captcha(bot: Bot, chat_id: int, state: FSMContext, redis: Redis, user_id: int) -> None:
    if await redis.exists(LOCK_KEY.format(user_id)):
        await bot.send_message(chat_id, texts.CAPTCHA_FAILED)
        return
    target = random.choice(list(CAPTCHA_ITEMS))
    await state.set_state(Onboarding.captcha)
    await state.update_data(target=list(CAPTCHA_ITEMS).index(target), attempts=0)
    await bot.send_message(
        chat_id,
        texts.CAPTCHA_PROMPT.format(target=f"{CAPTCHA_ITEMS[target]} {target}"),
        reply_markup=captcha_keyboard(target, "c"),
    )


@router.message(CommandStart(), F.chat.type == "private")
async def cmd_start(
    message: Message, command: CommandObject, bot: Bot, session: AsyncSession, redis: Redis, state: FSMContext
) -> None:
    user = await upsert_user(session, message.from_user)
    await message.answer(texts.WELCOME.format(name=message.from_user.first_name), reply_markup=open_app_keyboard())
    if user.is_banned:
        return
    if user.rules_accepted_at is None or command.args == "verify":
        if user.rules_accepted_at is not None:
            await finish_onboarding(bot, session, redis, user)
            return
        await start_captcha(bot, message.chat.id, state, redis, user.id)


@router.callback_query(Onboarding.captcha, F.data.startswith("cap:"))
async def on_captcha(call: CallbackQuery, state: FSMContext, redis: Redis) -> None:
    data = await state.get_data()
    chosen = int(call.data.rsplit(":", 1)[1])
    if chosen == data.get("target"):
        await state.set_state(Onboarding.rules)
        await call.message.edit_text(texts.RULES + "\n\n" + texts.RULES_PROMPT, reply_markup=rules_keyboard("r"))
        await call.answer("👍")
        return
    attempts = int(data.get("attempts", 0)) + 1
    if attempts >= MAX_ATTEMPTS:
        await redis.set(LOCK_KEY.format(call.from_user.id), 1, ex=600)
        await state.clear()
        await call.message.edit_text(texts.CAPTCHA_FAILED)
        await call.answer()
        return
    await state.update_data(attempts=attempts)
    await call.answer(texts.CAPTCHA_WRONG, show_alert=True)


@router.callback_query(Onboarding.rules, F.data.startswith("rules:"))
async def on_rules(call: CallbackQuery, state: FSMContext, bot: Bot, session: AsyncSession, redis: Redis) -> None:
    await state.clear()
    user = await session.get(User, call.from_user.id)
    if user is None:
        user = await upsert_user(session, call.from_user)
    user.rules_accepted_at = datetime.now(UTC)
    await session.commit()
    with contextlib.suppress(TelegramAPIError):
        await call.message.edit_reply_markup(reply_markup=None)
    await call.answer("✅")
    await finish_onboarding(bot, session, redis, user)


async def finish_onboarding(bot: Bot, session: AsyncSession, redis: Redis, user: User) -> None:
    """Approve a pending join request or lift the read-only restriction."""
    join_chat = await redis.get(JOIN_KEY.format(user.id))
    restricted_chat = await redis.get(RESTRICTED_KEY.format(user.id))
    text = texts.ACCEPTED
    if join_chat:
        try:
            await bot.approve_chat_join_request(int(join_chat), user.id)
            user.joined_group_at = datetime.now(UTC)
            user.group_messages_count = 0
            text = texts.ACCEPTED_JOIN
        except TelegramAPIError as exc:
            log.info("approve join request failed: %s", exc)
        await redis.delete(JOIN_KEY.format(user.id))
    if restricted_chat:
        with contextlib.suppress(TelegramAPIError):
            await bot.restrict_chat_member(int(restricted_chat), user.id, FULL_MEMBER)
        await redis.delete(RESTRICTED_KEY.format(user.id))
    await session.commit()
    await bot.send_message(user.id, text, reply_markup=open_app_keyboard())


@router.chat_join_request(IsCommunity())
async def on_join_request(
    request: ChatJoinRequest, bot: Bot, session: AsyncSession, redis: Redis, state: FSMContext
) -> None:
    user = await upsert_user(session, request.from_user)
    if user.is_banned:
        with contextlib.suppress(TelegramAPIError):
            await request.decline()
        return
    if user.rules_accepted_at is not None:
        await request.approve()
        user.joined_group_at = datetime.now(UTC)
        user.group_messages_count = 0
        await session.commit()
        return
    await redis.set(JOIN_KEY.format(user.id), request.chat.id, ex=2 * 86400)
    # The FSM context injected here is bound to the group chat; build a private one.
    private_state = FSMContext(
        storage=state.storage,
        key=StorageKey(bot_id=bot.id, chat_id=request.user_chat_id, user_id=user.id),
    )
    try:
        await bot.send_message(request.user_chat_id, texts.WELCOME.format(name=request.from_user.first_name))
        await start_captcha(bot, request.user_chat_id, private_state, redis, user.id)
    except TelegramAPIError as exc:
        log.info("cannot DM join requester %s: %s", user.id, exc)


@router.chat_member(IsCommunity(), ChatMemberUpdatedFilter(IS_NOT_MEMBER >> IS_MEMBER))
async def on_member_joined(event: ChatMemberUpdated, bot: Bot, session: AsyncSession, redis: Redis) -> None:
    member = event.new_chat_member.user
    if member.is_bot:
        return
    user = await upsert_user(session, member)
    if user.is_banned:
        with contextlib.suppress(TelegramAPIError):
            await bot.ban_chat_member(event.chat.id, member.id)
        return
    if user.joined_group_at is None or user.rules_accepted_at is None:
        user.joined_group_at = datetime.now(UTC)
        user.group_messages_count = 0
    await session.commit()
    if user.rules_accepted_at is None:
        with contextlib.suppress(TelegramAPIError):
            await bot.restrict_chat_member(event.chat.id, member.id, READ_ONLY)
        await redis.set(RESTRICTED_KEY.format(member.id), event.chat.id, ex=7 * 86400)
        try:
            note = await bot.send_message(
                event.chat.id,
                texts.VERIFY_FIRST.format(mention=notifier.user_link(member.id, member.full_name)),
                reply_markup=notifier.kb([[("✅ Пройти проверку", bot_link("verify"))]]),
            )
            delete_later(bot, event.chat.id, note.message_id, 180)
        except TelegramAPIError:
            pass


@router.message(Command("rules"), F.chat.type == "private")
async def cmd_rules(message: Message) -> None:
    await message.answer(texts.RULES)


@router.message(Command("app"), F.chat.type == "private")
async def cmd_app(message: Message) -> None:
    await message.answer("Супер-апп земляков: услуги, работа, жильё, попутчики 👇", reply_markup=open_app_keyboard())


@router.message(Command("karma"), F.chat.type == "private")
async def cmd_karma(message: Message, session: AsyncSession) -> None:
    user = await session.get(User, message.from_user.id)
    karma = user.karma if user else 0
    badge = (
        "\n✅ Статус: Проверенный участник"
        if user and user.is_verified
        else (f"\nДо статуса «Проверенный участник»: {max(0, settings.verified_karma_threshold - karma)}")
    )
    await message.answer(f"🌟 Ваша карма земляка: <b>{karma}</b>{badge}")


@router.message(Command("top"), F.chat.type == "private")
async def cmd_top(message: Message, session: AsyncSession) -> None:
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
    lines = [f"{i + 1}. {html.escape(u.display_name)} — {u.karma}" for i, u in enumerate(rows)]
    await message.answer("🏆 <b>Топ земляков по карме</b>\n" + ("\n".join(lines) or "Пока пусто"))


@router.message(Command("help"), F.chat.type == "private")
async def cmd_help(message: Message) -> None:
    lines = [
        "/app — открыть приложение",
        "/rules — правила",
        "/karma — ваша карма",
        "/top — топ земляков по карме",
    ]
    if message.from_user.id in settings.admin_ids:
        lines += [
            "",
            "<b>Админ:</b>",
            "/stats — статистика",
            "/queue — очередь ручной модерации",
            "/unban &lt;id|@user&gt; — снять санкции",
            "/ban, /mute &lt;мин&gt;, /warn — ответом в группе",
            "/verify &lt;id|@user&gt; — статус «Проверенный»",
            "/karma_add &lt;id|@user&gt; &lt;n&gt;",
            "/addcountry CODE 🇽🇽 Рус|Eng|Türkmen",
            "/addcity CODE Рус|Eng|Türkmen",
            "/setup_topics — создать ветки (в группе)",
            "/digest_now — опубликовать дайджест",
        ]
    await message.answer("\n".join(lines))
