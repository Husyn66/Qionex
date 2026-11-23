"""What happens to a chat member when the engine blocks their message."""

from __future__ import annotations

from dataclasses import dataclass

from app.models.enums import SanctionType
from app.moderation.entities import Category


@dataclass(frozen=True, slots=True)
class Penalty:
    sanction: SanctionType | None  # None -> only delete the message
    minutes: int | None = None  # for mutes; None = permanent for bans
    counts_as_warning: bool = True


CHAT_POLICY: dict[str, Penalty] = {
    Category.SEXUAL_MINORS: Penalty(SanctionType.BAN),
    Category.EXTREMISM: Penalty(SanctionType.BAN),
    Category.DRUGS: Penalty(SanctionType.BAN),
    Category.SEXUAL: Penalty(SanctionType.BAN),
    Category.SCAM: Penalty(SanctionType.BAN),
    Category.VIOLENCE: Penalty(SanctionType.MUTE, minutes=24 * 60),
    Category.HATE: Penalty(SanctionType.MUTE, minutes=12 * 60),
    Category.POLITICS: Penalty(SanctionType.MUTE, minutes=6 * 60),
    Category.SELF_HARM: Penalty(None, counts_as_warning=False),
    Category.LINKS: Penalty(SanctionType.WARN),
    Category.SPAM: Penalty(SanctionType.MUTE, minutes=60),
    Category.OFF_TOPIC: Penalty(None, counts_as_warning=False),
}

# Sandbox newcomers posting invites/spam are almost always bots: ban outright.
SANDBOX_BAN_CATEGORIES = {Category.LINKS, Category.SPAM}


def penalty_for(category: str | None, *, sandbox: bool) -> Penalty:
    if category is None:
        return Penalty(None, counts_as_warning=False)
    if sandbox and category in SANDBOX_BAN_CATEGORIES:
        return Penalty(SanctionType.BAN)
    return CHAT_POLICY.get(category, Penalty(SanctionType.WARN))
