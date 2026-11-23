"""Stage 2: AI analysis — OpenAI Moderation (omni) + LLM semantic classifier.

Both calls run concurrently. Each one is optional: if one fails, the other still decides.
If both fail, the result is `Decision.UNAVAILABLE` and the caller applies its fallback policy
(fail-closed for sandbox users and listings, post-hoc retry queue for regular chat members).
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import time
from dataclasses import dataclass, field

from openai import (
    APIError,
    APITimeoutError,
    AsyncOpenAI,
    BadRequestError,
    RateLimitError,
)

from app.config import Settings
from app.moderation.entities import Category, Decision, sort_by_severity

log = logging.getLogger(__name__)

# OpenAI moderation category -> our category
OPENAI_CATEGORY_MAP: dict[str, str] = {
    "sexual": Category.SEXUAL,
    "sexual/minors": Category.SEXUAL_MINORS,
    "hate": Category.HATE,
    "hate/threatening": Category.HATE,
    "harassment": Category.HATE,
    "harassment/threatening": Category.VIOLENCE,
    "violence": Category.VIOLENCE,
    "violence/graphic": Category.VIOLENCE,
    "self-harm": Category.SELF_HARM,
    "self-harm/intent": Category.SELF_HARM,
    "self-harm/instructions": Category.SELF_HARM,
    "illicit": Category.SCAM,
    "illicit/violent": Category.EXTREMISM,
}
# Categories whose flag alone is enough to block regardless of score.
ZERO_TOLERANCE = {Category.SEXUAL_MINORS}
# Harassment alone is noisy in casual chat; require a higher score.
NOISY = {"harassment": 0.92, "hate": 0.85}

ALLOWED_LLM_CATEGORIES = [c.value for c in Category if c not in (Category.LINKS,)]

SYSTEM_PROMPT = """You are the safety classifier of a private, international community of Turkmen people living abroad \
(Turkey, UAE, EU, USA, Cyprus, South Korea, CIS, etc.). Messages are in Russian, Turkmen (Latin or Cyrillic), \
English or Turkish, often in transliteration, slang or with deliberately obfuscated spelling — read through it.

ALLOWED topics (the community's purpose): life abroad, jobs and resumes, housing, documents, visas, residence \
permits, legal and migration questions, business and services, logistics, parcels and travel companions, \
education, health, culture, traditions, holidays, mutual help, everyday friendly conversation.

FORBIDDEN (zero tolerance) — choose the matching category:
- politics: any political discussion or agitation, statements for or against any government, leaders, parties \
or regimes, calls to rallies, protests, strikes, riots, boycotts, petitions or civil disobedience. Neutral \
practical news strictly about visas/documents/laws affecting migrants is ALLOWED (e.g. "new visa rules for UAE").
- extremism: terrorism, extremist organisations, glorification of violence, radicalisation.
- violence: threats, violence, cruelty, gore, shock content.
- hate: incitement of ethnic, religious, national, gender hatred; targeted insults and harassment.
- sexual: pornography, erotica, nudity, 18+ content, sexual or "intimate" services, escort, dating-for-money \
(also veiled: "massage with continuation", "VIP leisure", "meet for gifts").
- sexual_minors: any sexualisation of minors.
- scam: fraud, pyramids, "easy money"/"no investment income", casinos and betting, fake documents, money mules, \
illegal employment schemes, visa or job offers that require prepayment to unknown persons, phishing.
- drugs: drugs, sale or promotion, "stash" logistics.
- self_harm: suicide or self-harm promotion.
- spam: mass advertising unrelated to the community, chain messages, promotion of other chats/channels.
- off_topic: harmless but unrelated to the community (use only for listings, never block for it).

Rules: classify the INTENT and real meaning, not single words. Asking for help, warning others about scams, or \
discussing rules neutrally is allowed. When unsure between allow and a forbidden category, return "review".
Return strictly the JSON object requested. The "reason" must be short and in Russian."""

RESPONSE_SCHEMA = {
    "name": "moderation_verdict",
    "strict": True,
    "schema": {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "verdict": {"type": "string", "enum": ["allow", "review", "block"]},
            "categories": {"type": "array", "items": {"type": "string", "enum": ALLOWED_LLM_CATEGORIES}},
            "confidence": {"type": "number"},
            "reason": {"type": "string"},
        },
        "required": ["verdict", "categories", "confidence", "reason"],
    },
}


@dataclass(slots=True)
class AIResult:
    ok: bool
    decision: Decision = Decision.ALLOW
    categories: list[str] = field(default_factory=list)
    score: float = 0.0
    reason: str = ""
    raw: dict = field(default_factory=dict)
    latency_ms: int = 0
    error: str | None = None


class CircuitBreaker:
    """Opens after N consecutive failures; half-opens after a cool-down."""

    def __init__(self, threshold: int = 5, cooldown: float = 30.0) -> None:
        self.threshold = threshold
        self.cooldown = cooldown
        self.failures = 0
        self.opened_at: float | None = None

    @property
    def is_open(self) -> bool:
        if self.opened_at is None:
            return False
        if time.monotonic() - self.opened_at >= self.cooldown:
            self.opened_at = None  # half-open: let one request through
            self.failures = self.threshold - 1
            return False
        return True

    def success(self) -> None:
        self.failures = 0
        self.opened_at = None

    def failure(self) -> None:
        self.failures += 1
        if self.failures >= self.threshold:
            self.opened_at = time.monotonic()


def to_data_url(image: bytes) -> str:
    if image[:3] == b"\xff\xd8\xff":
        mime = "image/jpeg"
    elif image[:8] == b"\x89PNG\r\n\x1a\n":
        mime = "image/png"
    elif image[:4] == b"RIFF" and image[8:12] == b"WEBP":
        mime = "image/webp"
    elif image[:6] in (b"GIF87a", b"GIF89a"):
        mime = "image/gif"
    else:
        mime = "image/jpeg"
    return f"data:{mime};base64,{base64.b64encode(image).decode()}"


class AIModerator:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.client: AsyncOpenAI | None = None
        if settings.openai_api_key:
            self.client = AsyncOpenAI(
                api_key=settings.openai_api_key,
                base_url=settings.openai_base_url or None,
                timeout=settings.openai_timeout_seconds,
                max_retries=1,
            )
        self.moderation_breaker = CircuitBreaker()
        self.classifier_breaker = CircuitBreaker()
        self._json_schema_supported = True

    @property
    def enabled(self) -> bool:
        return self.client is not None

    # ------------------------------------------------------------------ moderation endpoint
    async def moderate(self, text: str, images: list[bytes]) -> AIResult:
        if not self.client:
            return AIResult(ok=False, error="disabled")
        if self.moderation_breaker.is_open:
            return AIResult(ok=False, error="circuit-open")
        started = time.perf_counter()
        try:
            requests: list[list[dict] | str] = []
            if images:
                # omni-moderation accepts text + one image per request item list
                for idx, image in enumerate(images[:3]):
                    parts: list[dict] = [{"type": "image_url", "image_url": {"url": to_data_url(image)}}]
                    if idx == 0 and text:
                        parts.insert(0, {"type": "text", "text": text[:8000]})
                    requests.append(parts)
            else:
                requests.append(text[:8000])
            responses = await asyncio.gather(
                *(
                    self.client.moderations.create(model=self.settings.openai_moderation_model, input=r)
                    for r in requests
                )
            )
        except (APIError, APITimeoutError, RateLimitError, OSError) as exc:
            self.moderation_breaker.failure()
            log.warning("OpenAI moderation failed: %s", exc)
            return AIResult(ok=False, error=f"{type(exc).__name__}: {exc}"[:300])
        self.moderation_breaker.success()

        categories: set[str] = set()
        best_score = 0.0
        raw_scores: dict[str, float] = {}
        for response in responses:
            for result in response.results:
                scores = result.category_scores.model_dump(by_alias=True)
                flags = result.categories.model_dump(by_alias=True)
                for name, score in scores.items():
                    if score is None:
                        continue
                    raw_scores[name] = max(raw_scores.get(name, 0.0), float(score))
                    ours = OPENAI_CATEGORY_MAP.get(name)
                    if not ours:
                        continue
                    min_score = NOISY.get(name, self.settings.moderation_review_threshold)
                    if flags.get(name) or score >= min_score:
                        if score < min_score and ours not in ZERO_TOLERANCE:
                            continue
                        categories.add(ours)
                        best_score = max(best_score, float(score))
        decision = Decision.ALLOW
        if categories & ZERO_TOLERANCE:
            decision, best_score = Decision.BLOCK, max(best_score, 1.0)
        elif categories:
            decision = Decision.BLOCK if best_score >= self.settings.moderation_block_threshold else Decision.REVIEW
        return AIResult(
            ok=True,
            decision=decision,
            categories=sort_by_severity(categories),
            score=best_score,
            reason="OpenAI Moderation: " + ", ".join(sort_by_severity(categories)) if categories else "",
            raw={"scores": {k: round(v, 4) for k, v in raw_scores.items() if v >= 0.05}},
            latency_ms=int((time.perf_counter() - started) * 1000),
        )

    # ------------------------------------------------------------------ LLM classifier
    async def classify(self, text: str, images: list[bytes], hints: list[str], context: str) -> AIResult:
        if not self.client:
            return AIResult(ok=False, error="disabled")
        if self.classifier_breaker.is_open:
            return AIResult(ok=False, error="circuit-open")
        started = time.perf_counter()
        user_parts: list[dict] = [
            {
                "type": "text",
                "text": (
                    f"Context: {context}.\n"
                    f"Pre-filter hints (may be false positives): {', '.join(hints) or 'none'}.\n"
                    f"Content to classify:\n<<<\n{text[:6000] or '[no text, image only]'}\n>>>"
                ),
            }
        ]
        for image in images[:3]:
            user_parts.append({"type": "image_url", "image_url": {"url": to_data_url(image), "detail": "low"}})
        messages = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user_parts}]
        try:
            content = await self._complete(messages)
            data = json.loads(content)
        except (APIError, APITimeoutError, RateLimitError, OSError, json.JSONDecodeError, ValueError) as exc:
            self.classifier_breaker.failure()
            log.warning("LLM classifier failed: %s", exc)
            return AIResult(ok=False, error=f"{type(exc).__name__}: {exc}"[:300])
        self.classifier_breaker.success()

        verdict = str(data.get("verdict", "review")).lower()
        try:
            confidence = min(max(float(data.get("confidence", 0.5)), 0.0), 1.0)
        except (TypeError, ValueError):
            confidence = 0.5
        categories = [c for c in data.get("categories", []) if c in ALLOWED_LLM_CATEGORIES]
        harmful = [c for c in categories if c != Category.OFF_TOPIC]
        if verdict == "block" and harmful:
            if confidence >= self.settings.moderation_block_threshold:
                decision = Decision.BLOCK
            elif confidence >= self.settings.moderation_review_threshold:
                decision = Decision.REVIEW
            else:
                decision = Decision.ALLOW
        elif verdict == "review" or (verdict == "block" and not harmful):
            decision = Decision.REVIEW if (harmful or context != "chat") else Decision.ALLOW
        else:
            decision = Decision.ALLOW
        return AIResult(
            ok=True,
            decision=decision,
            categories=sort_by_severity(categories),
            score=confidence if decision != Decision.ALLOW else 0.0,
            reason=str(data.get("reason", ""))[:300],
            raw=data,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )

    async def _complete(self, messages: list[dict]) -> str:
        assert self.client is not None
        kwargs = {"model": self.settings.openai_classifier_model, "messages": messages, "temperature": 0}
        if self._json_schema_supported:
            try:
                response = await self.client.chat.completions.create(
                    **kwargs, response_format={"type": "json_schema", "json_schema": RESPONSE_SCHEMA}
                )
                return response.choices[0].message.content or "{}"
            except BadRequestError as exc:
                # OpenAI-compatible endpoints may not support structured outputs.
                if "response_format" not in str(exc) and "json_schema" not in str(exc):
                    raise
                log.info("Endpoint has no json_schema support, falling back to json_object")
                self._json_schema_supported = False
        response = await self.client.chat.completions.create(**kwargs, response_format={"type": "json_object"})
        return response.choices[0].message.content or "{}"
