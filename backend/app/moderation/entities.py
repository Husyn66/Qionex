from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class Category(StrEnum):
    POLITICS = "politics"
    EXTREMISM = "extremism"
    VIOLENCE = "violence"
    HATE = "hate"
    SEXUAL = "sexual"
    SEXUAL_MINORS = "sexual_minors"
    SCAM = "scam"
    DRUGS = "drugs"
    SELF_HARM = "self_harm"
    SPAM = "spam"
    LINKS = "links"
    OFF_TOPIC = "off_topic"


class Decision(StrEnum):
    ALLOW = "allow"
    REVIEW = "review"
    BLOCK = "block"
    UNAVAILABLE = "unavailable"


class Context(StrEnum):
    CHAT = "chat"
    LISTING = "listing"
    UPLOAD = "upload"


CATEGORY_LABELS_RU: dict[str, str] = {
    Category.POLITICS: "Политика / призывы к протестам",
    Category.EXTREMISM: "Экстремизм / терроризм",
    Category.VIOLENCE: "Насилие / угрозы / шок-контент",
    Category.HATE: "Разжигание розни / оскорбления",
    Category.SEXUAL: "Контент 18+ / интим-услуги",
    Category.SEXUAL_MINORS: "Сексуализация несовершеннолетних",
    Category.SCAM: "Мошенничество / нелегальные схемы",
    Category.DRUGS: "Наркотики",
    Category.SELF_HARM: "Самоповреждение",
    Category.SPAM: "Спам / флуд / реклама",
    Category.LINKS: "Запрещённые ссылки / инвайты",
    Category.OFF_TOPIC: "Не по тематике сообщества",
}


@dataclass(slots=True)
class ModerationInput:
    text: str = ""
    images: list[bytes] = field(default_factory=list)
    context: Context = Context.CHAT
    strict: bool = False  # sandbox users / listings: fail-closed, links forbidden
    allow_links: bool = True


@dataclass(slots=True)
class Verdict:
    decision: Decision
    categories: list[str] = field(default_factory=list)
    score: float = 0.0
    reason: str = ""
    source: str = "none"
    matches: list[str] = field(default_factory=list)
    details: dict = field(default_factory=dict)
    cached: bool = False

    @property
    def blocked(self) -> bool:
        return self.decision == Decision.BLOCK

    @property
    def primary_category(self) -> str | None:
        return self.categories[0] if self.categories else None

    def to_dict(self) -> dict:
        return {
            "decision": self.decision.value,
            "categories": self.categories,
            "score": round(self.score, 4),
            "reason": self.reason,
            "source": self.source,
            "matches": self.matches,
            "details": self.details,
        }

    @classmethod
    def from_dict(cls, data: dict) -> Verdict:
        return cls(
            decision=Decision(data["decision"]),
            categories=list(data.get("categories", [])),
            score=float(data.get("score", 0.0)),
            reason=data.get("reason", ""),
            source=data.get("source", "none"),
            matches=list(data.get("matches", [])),
            details=dict(data.get("details", {})),
            cached=True,
        )


# Severity order used to choose the primary category when several fire.
SEVERITY: list[str] = [
    Category.SEXUAL_MINORS,
    Category.EXTREMISM,
    Category.DRUGS,
    Category.SEXUAL,
    Category.SCAM,
    Category.VIOLENCE,
    Category.HATE,
    Category.POLITICS,
    Category.SELF_HARM,
    Category.LINKS,
    Category.SPAM,
    Category.OFF_TOPIC,
]


def sort_by_severity(categories: set[str] | list[str]) -> list[str]:
    order = {c: i for i, c in enumerate(SEVERITY)}
    return sorted(set(categories), key=lambda c: order.get(c, 999))
