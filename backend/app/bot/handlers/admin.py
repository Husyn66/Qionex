"""Admin commands (private chat / admin log / group replies) and moderation-log callbacks."""

from __future__ import annotations

import contextlib
import html
from datetime import UTC, datetime

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, Message
from redis.asyncio import Redis
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.filters import is_chat_admin
from app.config import settings
from app.models import City, Country, ModerationEvent, User
from app.models.enums import KarmaReason, ModerationStatus, SanctionType
from app.moderation import Decision, Verdict
from app.moderation.policy import Penalty, penalty_for
from app.services import notifier
from app.services.content_moderation import QUEUE_KEY, admin_decide
from app.services.digest import publish_digest
from app.services.karma import award
from app.services.objects import OBJECT_MODELS, OBJECT_TITLES_RU, object_title
from app.services.sanctions import apply_penalty, revoke_all
from app.services.topics import ensure_topics
from app.services.users import find_user, upsert_user

router = Router(name="admin")


async def _is_admin(user_id: int, session: AsyncSession) -> bool:
    if user_id in settings.admin_ids:
        return True
    user = await session.get(User, user_id)
    return bool(user and user.is_admin)


class AdminOnly:
    """Filter: only bot admins (ADMIN_IDS or users.is_admin)."""

    async def __call__(self, event: Message | CallbackQuery, session: AsyncSession) -> bool:
        return bool(event.from_user) and await _is_admin(event.from_user.id, session)


admin_only = AdminOnly()


def _community_chat(message: Message) -> int:
    if message.chat.type == "supergroup":
        return message.chat.id
    return settings.community_chat_id


async def _target_from(message: Message, command: CommandObject, session: AsyncSession) -> User | None:
    if (
        message.reply_to_message
        and message.reply_to_message.from_user
        and not message.reply_to_message.forum_topic_created
    ):
        tg = message.reply_to_message.from_user
        return await session.get(User, tg.id) or await upsert_user(session, tg)
    if command.args:
        return await find_user(session, command.args.split()[0])
    return None


# ------------------------------------------------------------------ statistics & queue
@router.message(Command("stats"), admin_only)
async def cmd_stats(message: Message, session: AsyncSession, redis: Redis) -> None:
    users = (await session.execute(select(func.count(User.id)))).scalar_one()
    banned = (await session.execute(select(func.count(User.id)).where(User.is_banned.is_(True)))).scalar_one()
    day_ago = datetime.now(UTC).timestamp() - 86400
    events = (
        await session.execute(
            select(func.count(ModerationEvent.id)).where(
                ModerationEvent.created_at >= datetime.fromtimestamp(day_ago, UTC)
            )
        )
    ).scalar_one()
    queue = 0
    for model in OBJECT_MODELS.values():
        queue += (
            await session.execute(select(func.count(model.id)).where(model.status == ModerationStatus.NEEDS_REVIEW))
        ).scalar_one()
    await message.answer(
        "📊 <b>Статистика</b>\n"
        f"Участников в базе: {users}\nЗаблокировано: {banned}\n"
        f"Срабатываний фильтра за 24ч: {events}\nНа ручной проверке: {queue}\n"
        f"Ожидают повторной AI-проверки: {await redis.zcard(QUEUE_KEY)}\n"
        f"AI-модерация: {'включена ✅' if settings.ai_enabled else 'выключена ⚠️ (нет OPENAI_API_KEY)'}"
    )


@router.message(Command("queue"), admin_only)
async def cmd_queue(message: Message, session: AsyncSession) -> None:
    sent = 0
    for object_type, model in OBJECT_MODELS.items():
        rows = (
            (
                await session.execute(
                    select(model)
                    .where(model.status == ModerationStatus.NEEDS_REVIEW)
                    .order_by(model.created_at)
                    .limit(10)
                )
            )
            .scalars()
            .unique()
        )
        for obj in rows:
            await message.answer(
                f"🕵️ {OBJECT_TITLES_RU[object_type]} #{obj.id}: <b>{html.escape(object_title(obj))}</b>\n"
                f"{html.escape(getattr(obj, 'moderation_reason', None) or '')}",
                reply_markup=notifier.kb(
                    [
                        [
                            ("✅ Одобрить", f"q:approve:{object_type}:{obj.id}"),
                            ("⛔️ Отклонить", f"q:reject:{object_type}:{obj.id}"),
                        ]
                    ]
                ),
            )
            sent += 1
    if not sent:
        await message.answer("Очередь ручной модерации пуста ✨")


# ------------------------------------------------------------------ sanctions
@router.message(Command("unban"), admin_only)
async def cmd_unban(message: Message, command: CommandObject, bot: Bot, session: AsyncSession) -> None:
    target = await _target_from(message, command, session)
    if target is None:
        await message.answer("Использование: /unban &lt;id|@username&gt; или ответом на сообщение")
        return
    count = await revoke_all(bot, session, target, _community_chat(message), message.from_user.id)
    await message.answer(f"♻️ Санкции сняты с {notifier.user_link(target.id, target.display_name)} ({count})")
    await notifier.send_admin_log(
        f"♻️ {notifier.user_link(message.from_user.id, message.from_user.full_name)} снял(а) санкции с "
        f"{notifier.user_link(target.id, target.display_name)}",
        bot=bot,
    )


async def _manual_sanction(
    message: Message,
    command: CommandObject,
    bot: Bot,
    session: AsyncSession,
    sanction: SanctionType,
    minutes: int | None = None,
) -> None:
    target = await _target_from(message, command, session)
    if target is None:
        await message.answer("Ответьте на сообщение нарушителя или укажите id/@username")
        return
    chat_id = _community_chat(message)
    if message.reply_to_message and message.chat.type == "supergroup":
        with contextlib.suppress(TelegramAPIError):
            await message.reply_to_message.delete()
    applied = await apply_penalty(
        bot,
        session,
        target,
        chat_id,
        Penalty(sanction, minutes=minutes, counts_as_warning=sanction == SanctionType.WARN),
        f"Решение администратора {message.from_user.id}",
        issued_by=message.from_user.id,
    )
    if message.chat.type == "supergroup":
        with contextlib.suppress(TelegramAPIError):
            await message.delete()
    label = {
        SanctionType.BAN: "🔨 Бан",
        SanctionType.MUTE: f"🔇 Мут {minutes} мин",
        SanctionType.WARN: "⚠️ Предупреждение",
    }
    await notifier.send_admin_log(
        f"{label.get(applied or sanction, str(sanction))} → {notifier.user_link(target.id, target.display_name)} "
        f"(админ {notifier.user_link(message.from_user.id, message.from_user.full_name)})",
        bot=bot,
    )


@router.message(Command("ban"), admin_only)
async def cmd_ban(message: Message, command: CommandObject, bot: Bot, session: AsyncSession) -> None:
    await _manual_sanction(message, command, bot, session, SanctionType.BAN)


@router.message(Command("mute"), admin_only)
async def cmd_mute(message: Message, command: CommandObject, bot: Bot, session: AsyncSession) -> None:
    minutes = settings.mute_minutes_default
    if command.args:
        last = command.args.split()[-1]
        if last.isdigit():
            minutes = max(1, min(int(last), 525600))
            if message.reply_to_message:
                command = CommandObject(
                    prefix=command.prefix, command=command.command, mention=command.mention, args=None
                )
    await _manual_sanction(message, command, bot, session, SanctionType.MUTE, minutes)


@router.message(Command("warn"), admin_only)
async def cmd_warn(message: Message, command: CommandObject, bot: Bot, session: AsyncSession) -> None:
    await _manual_sanction(message, command, bot, session, SanctionType.WARN)


@router.message(Command("verify"), admin_only)
async def cmd_verify(message: Message, command: CommandObject, session: AsyncSession) -> None:
    target = await _target_from(message, command, session)
    if target is None:
        await message.answer("Использование: /verify &lt;id|@username&gt;")
        return
    target.is_verified = not target.is_verified
    await session.commit()
    state = "присвоен ✅" if target.is_verified else "снят"
    await message.answer(f"Статус «Проверенный участник» {state}: {notifier.user_link(target.id, target.display_name)}")


@router.message(Command("karma_add"), admin_only)
async def cmd_karma_add(message: Message, command: CommandObject, session: AsyncSession, redis: Redis) -> None:
    parts = (command.args or "").split()
    if len(parts) != 2 or not parts[1].lstrip("-").isdigit():
        await message.answer("Использование: /karma_add &lt;id|@username&gt; &lt;число&gt;")
        return
    target = await find_user(session, parts[0])
    if target is None:
        await message.answer("Пользователь не найден")
        return
    karma = await award(
        session,
        redis,
        giver_id=None,
        receiver_id=target.id,
        amount=int(parts[1]),
        reason=KarmaReason.ADMIN,
        chat_id=message.chat.id,
        message_id=message.message_id,
        enforce_limits=False,
    )
    await message.answer(f"Карма {notifier.user_link(target.id, target.display_name)}: {karma}")


# ------------------------------------------------------------------ countries & topics & digest
@router.message(Command("addcountry"), admin_only)
async def cmd_addcountry(message: Message, command: CommandObject, session: AsyncSession) -> None:
    try:
        code, flag, names = (command.args or "").split(maxsplit=2)
        name_ru, name_en, name_tk = [n.strip() for n in names.split("|")]
        assert len(code) == 2
    except (ValueError, AssertionError):
        await message.answer("Использование: /addcountry PL 🇵🇱 Польша|Poland|Polşa")
        return
    session.add(Country(code=code.upper(), flag=flag, name_ru=name_ru, name_en=name_en, name_tk=name_tk))
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        await message.answer("Такая страна уже есть")
        return
    await message.answer(
        f"Страна добавлена: {flag} {html.escape(name_ru)}. Создайте ветку командой /setup_topics в группе."
    )


@router.message(Command("addcity"), admin_only)
async def cmd_addcity(message: Message, command: CommandObject, session: AsyncSession) -> None:
    try:
        code, names = (command.args or "").split(maxsplit=1)
        name_ru, name_en, name_tk = [n.strip() for n in names.split("|")]
    except ValueError:
        await message.answer("Использование: /addcity TR Измир|Izmir|Izmir")
        return
    country = (await session.execute(select(Country).where(Country.code == code.upper()))).scalar_one_or_none()
    if country is None:
        await message.answer("Страна не найдена")
        return
    session.add(City(country_id=country.id, name_ru=name_ru, name_en=name_en, name_tk=name_tk))
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        await message.answer("Такой город уже есть")
        return
    await message.answer(f"Город добавлен: {html.escape(name_ru)} ({country.flag})")


@router.message(Command("setup_topics"), F.chat.type == "supergroup")
async def cmd_setup_topics(message: Message, bot: Bot, session: AsyncSession, redis: Redis) -> None:
    if not await is_chat_admin(bot, redis, message.chat.id, message.from_user.id):
        return
    if not message.chat.is_forum:
        await message.reply("Включите «Темы» (Topics) в настройках группы и повторите команду.")
        return
    created = await ensure_topics(bot, session, message.chat.id)
    await message.reply("Созданы ветки:\n" + "\n".join(created) if created else "Все ветки уже существуют ✅")


@router.message(Command("digest_now"), admin_only)
async def cmd_digest_now(message: Message, bot: Bot, session: AsyncSession, redis: Redis) -> None:
    sent = await publish_digest(bot, session, redis, force=True)
    await message.answer(
        f"Дайджест опубликован: {sent} сообщ." if sent else "Не удалось опубликовать — проверьте DIGEST_CHAT_ID"
    )


# ------------------------------------------------------------------ admin-log callbacks
@router.callback_query(F.data.startswith("mod:"), admin_only)
async def on_mod_callback(call: CallbackQuery, bot: Bot, session: AsyncSession) -> None:
    _, action, raw_id = call.data.split(":")
    event = await session.get(ModerationEvent, int(raw_id))
    if event is None or event.user_id is None:
        await call.answer("Событие не найдено", show_alert=True)
        return
    user = await session.get(User, event.user_id)
    chat_id = event.chat_id or settings.community_chat_id
    admin = call.from_user
    event.reviewed_by = admin.id
    event.reviewed_at = datetime.now(UTC)
    result = ""
    if action in ("revoke", "fp"):
        await revoke_all(bot, session, user, chat_id, admin.id)
        event.resolution = "false_positive" if action == "fp" else "revoked"
        result = "♻️ Санкции сняты" + (" · ложное срабатывание" if action == "fp" else "")
    elif action == "ban":
        await apply_penalty(
            bot,
            session,
            user,
            chat_id,
            Penalty(SanctionType.BAN),
            "Бан администратором",
            issued_by=admin.id,
            event_id=event.id,
        )
        event.resolution = "confirmed"
        result = "🔨 Забанен"
    elif action == "del":
        with contextlib.suppress(TelegramAPIError):
            await bot.delete_message(chat_id, event.message_id)
        verdict = Verdict(Decision.BLOCK, list(event.categories), event.score, event.reason or "", "admin")
        await apply_penalty(
            bot,
            session,
            user,
            chat_id,
            penalty_for(verdict.primary_category, sandbox=False),
            event.reason or "Решение администратора",
            issued_by=admin.id,
            event_id=event.id,
        )
        event.resolution = "confirmed"
        event.action = "deleted"
        result = "🗑 Удалено, санкция применена"
    elif action == "ok":
        event.resolution = "false_positive"
        result = "✅ Оставлено"
    await session.commit()
    with contextlib.suppress(TelegramAPIError):
        await call.message.edit_text(
            f"{call.message.html_text}\n\n<b>{result}</b> — {notifier.user_link(admin.id, admin.full_name)}",
            reply_markup=None,
        )
    await call.answer(result)


@router.callback_query(F.data.startswith("q:"), admin_only)
async def on_queue_callback(call: CallbackQuery, session: AsyncSession) -> None:
    _, action, object_type, raw_id = call.data.split(":")
    model = OBJECT_MODELS.get(object_type)
    obj = await session.get(model, int(raw_id)) if model else None
    if obj is None:
        await call.answer("Объект не найден", show_alert=True)
        return
    approve = action == "approve"
    await admin_decide(session, obj, approve=approve, admin_id=call.from_user.id)
    result = "✅ Одобрено" if approve else "⛔️ Отклонено"
    with contextlib.suppress(TelegramAPIError):
        await call.message.edit_text(
            f"{call.message.html_text}\n\n<b>{result}</b> — {notifier.user_link(call.from_user.id, call.from_user.full_name)}",
            reply_markup=None,
        )
    await call.answer(result)


@router.callback_query(F.data.startswith(("mod:", "q:")))
async def on_foreign_callback(call: CallbackQuery) -> None:
    await call.answer("Только для администраторов", show_alert=True)
