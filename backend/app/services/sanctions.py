"""Applying and revoking chat sanctions (warn / mute / ban) with audit trail."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import ChatPermissions
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import Sanction, User
from app.models.enums import SanctionType
from app.moderation.policy import Penalty

log = logging.getLogger(__name__)

READ_ONLY = ChatPermissions(
    can_send_messages=False,
    can_send_audios=False,
    can_send_documents=False,
    can_send_photos=False,
    can_send_videos=False,
    can_send_video_notes=False,
    can_send_voice_notes=False,
    can_send_polls=False,
    can_send_other_messages=False,
    can_add_web_page_previews=False,
)
FULL_MEMBER = ChatPermissions(
    can_send_messages=True,
    can_send_audios=True,
    can_send_documents=True,
    can_send_photos=True,
    can_send_videos=True,
    can_send_video_notes=True,
    can_send_voice_notes=True,
    can_send_polls=True,
    can_send_other_messages=True,
    can_add_web_page_previews=True,
)


async def apply_penalty(
    bot: Bot,
    session: AsyncSession,
    user: User,
    chat_id: int,
    penalty: Penalty,
    reason: str,
    *,
    issued_by: int | None = None,
    event_id: int | None = None,
) -> SanctionType | None:
    """Apply a penalty with warning escalation. Returns the sanction actually applied."""
    if user.is_admin:
        return None
    sanction_type = penalty.sanction
    minutes = penalty.minutes
    if penalty.counts_as_warning:
        user.warnings += 1
        if user.warnings >= settings.warnings_before_ban and sanction_type != SanctionType.BAN:
            sanction_type, minutes = SanctionType.BAN, None
            reason = f"{reason} (лимит предупреждений: {user.warnings})"
        elif sanction_type == SanctionType.WARN and user.warnings >= 2:
            sanction_type, minutes = SanctionType.MUTE, settings.mute_minutes_default
    if sanction_type is None:
        await session.commit()
        return None

    until: datetime | None = None
    try:
        if sanction_type == SanctionType.BAN:
            await bot.ban_chat_member(chat_id, user.id, revoke_messages=True)
            user.is_banned = True
        elif sanction_type == SanctionType.MUTE:
            until = datetime.now(UTC) + timedelta(minutes=minutes or settings.mute_minutes_default)
            await bot.restrict_chat_member(chat_id, user.id, READ_ONLY, until_date=until)
            user.muted_until = until
    except TelegramAPIError as exc:
        log.warning("cannot apply %s to %s: %s", sanction_type, user.id, exc)

    session.add(
        Sanction(
            user_id=user.id, type=sanction_type, reason=reason, until=until, issued_by=issued_by, event_id=event_id
        )
    )
    await session.commit()
    return sanction_type


async def revoke_all(bot: Bot, session: AsyncSession, user: User, chat_id: int, admin_id: int) -> int:
    """Unban/unmute a member and deactivate their sanctions. Returns number revoked."""
    try:
        if user.is_banned:
            await bot.unban_chat_member(chat_id, user.id, only_if_banned=True)
        await bot.restrict_chat_member(chat_id, user.id, FULL_MEMBER)
    except TelegramAPIError as exc:
        log.info("revoke sanctions for %s: %s", user.id, exc)
    result = await session.execute(
        update(Sanction)
        .where(Sanction.user_id == user.id, Sanction.active.is_(True))
        .values(active=False, revoked_by=admin_id, revoked_at=datetime.now(UTC))
    )
    user.is_banned = False
    user.muted_until = None
    user.warnings = max(0, user.warnings - 1)
    await session.commit()
    return result.rowcount or 0


async def active_sanctions(session: AsyncSession, limit: int = 100) -> list[Sanction]:
    now = datetime.now(UTC)
    rows = await session.execute(
        select(Sanction)
        .where(
            Sanction.active.is_(True),
            Sanction.type.in_([SanctionType.BAN, SanctionType.MUTE]),
            (Sanction.until.is_(None)) | (Sanction.until > now),
        )
        .order_by(Sanction.created_at.desc())
        .limit(limit)
    )
    return list(rows.scalars().unique())
