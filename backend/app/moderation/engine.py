"""Security engine: orchestrates pre-filter -> cache -> AI pipeline -> final verdict."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging

from redis.asyncio import Redis

from app.config import Settings
from app.moderation.ai import AIModerator, AIResult
from app.moderation.entities import (
    Category,
    Context,
    Decision,
    ModerationInput,
    Verdict,
    sort_by_severity,
)
from app.moderation.normalize import normalize
from app.moderation.prefilter import PrefilterResult, run_prefilter

log = logging.getLogger(__name__)

MIN_AI_TEXT_LEN = 4  # very short chat messages ("ок", "+") without hints are not sent to the AI


class ModerationEngine:
    def __init__(self, settings: Settings, redis: Redis, ai: AIModerator | None = None) -> None:
        self.settings = settings
        self.redis = redis
        self.ai = ai or AIModerator(settings)

    # ------------------------------------------------------------------ public API
    def prefilter(self, data: ModerationInput, extra_links: list[str] | None = None) -> PrefilterResult:
        return run_prefilter(
            data.text,
            allow_links=data.allow_links and not data.strict,
            allowed_domains=self.settings.allowed_link_domains,
            extra_links=extra_links,
        )

    async def check(self, data: ModerationInput, extra_links: list[str] | None = None) -> Verdict:
        pre = self.prefilter(data, extra_links)
        if pre.blocked:
            return Verdict(
                decision=Decision.BLOCK,
                categories=pre.categories,
                score=1.0,
                reason=pre.reason,
                source="prefilter",
                matches=pre.matches,
            )
        return await self.check_ai(data, pre)

    async def check_ai(self, data: ModerationInput, pre: PrefilterResult) -> Verdict:
        norm = normalize(data.text)
        if not data.images and not norm:
            return Verdict(decision=Decision.ALLOW, source="prefilter", reason="empty")
        if (
            data.context == Context.CHAT
            and not data.images
            and not data.strict
            and not pre.suspicious
            and len(norm.replace(" ", "")) < MIN_AI_TEXT_LEN
        ):
            return Verdict(decision=Decision.ALLOW, source="prefilter", reason="short-message")

        if not self.ai.enabled:
            return self._without_ai(data, pre)

        cache_key = self._cache_key(data)
        cached = await self._cache_get(cache_key)
        if cached:
            return cached

        mod_res, cls_res = await asyncio.gather(
            self.ai.moderate(data.text, data.images),
            self.ai.classify(data.text, data.images, pre.suspicious, data.context.value),
        )
        verdict = self._combine(data, pre, mod_res, cls_res)
        if verdict.decision != Decision.UNAVAILABLE:
            await self._cache_set(cache_key, verdict)
        return verdict

    # ------------------------------------------------------------------ internals
    def _without_ai(self, data: ModerationInput, pre: PrefilterResult) -> Verdict:
        """Degraded mode when no OpenAI key is configured (development)."""
        if pre.suspicious and (data.strict or data.context != Context.CHAT):
            return Verdict(
                decision=Decision.REVIEW,
                categories=pre.suspicious,
                score=0.5,
                reason="AI отключён; подозрительные слова — нужна ручная проверка",
                source="prefilter",
                matches=pre.matches,
            )
        return Verdict(decision=Decision.ALLOW, source="prefilter", reason="ai-disabled", matches=pre.matches)

    def _combine(self, data: ModerationInput, pre: PrefilterResult, mod: AIResult, cls: AIResult) -> Verdict:
        details = {
            "moderation": {
                "ok": mod.ok,
                "decision": mod.decision,
                "categories": mod.categories,
                "score": round(mod.score, 4),
                "latency_ms": mod.latency_ms,
                "error": mod.error,
                **mod.raw,
            },
            "classifier": {
                "ok": cls.ok,
                "decision": cls.decision,
                "categories": cls.categories,
                "confidence": round(cls.score, 4),
                "latency_ms": cls.latency_ms,
                "error": cls.error,
                "reason": cls.reason,
            },
            "prefilter_hints": pre.suspicious,
        }
        if not mod.ok and not cls.ok:
            return Verdict(
                decision=Decision.UNAVAILABLE,
                categories=pre.suspicious,
                reason="AI-модератор временно недоступен",
                source="ai",
                matches=pre.matches,
                details=details,
            )

        results = [r for r in (mod, cls) if r.ok]
        rank = {Decision.ALLOW: 0, Decision.REVIEW: 1, Decision.BLOCK: 2}
        decision = max((r.decision for r in results), key=lambda d: rank[d])
        categories: set[str] = set()
        for r in results:
            if r.decision != Decision.ALLOW:
                categories.update(r.categories)
        score = max((r.score for r in results if r.decision != Decision.ALLOW), default=0.0)

        # Only the moderation endpoint answered but pre-filter saw political/scam hints the
        # endpoint does not cover: escalate to review so a human (or a later retry) decides.
        if (
            not cls.ok
            and decision == Decision.ALLOW
            and set(pre.suspicious) & {Category.POLITICS, Category.SCAM, Category.DRUGS, Category.EXTREMISM}
        ):
            decision = Decision.REVIEW
            categories.update(pre.suspicious)
            score = 0.5

        # Off-topic never blocks: only flags listings for review.
        if categories == {Category.OFF_TOPIC}:
            decision = Decision.ALLOW if data.context == Context.CHAT else Decision.REVIEW

        reason = cls.reason if cls.ok and cls.decision != Decision.ALLOW else mod.reason
        return Verdict(
            decision=decision,
            categories=sort_by_severity(categories),
            score=score,
            reason=reason or ("OK" if decision == Decision.ALLOW else "Нарушение правил"),
            source="ai",
            matches=pre.matches,
            details=details,
        )

    def _cache_key(self, data: ModerationInput) -> str:
        h = hashlib.sha256()
        h.update(data.context.value.encode())
        h.update(b"1" if data.strict else b"0")
        h.update(normalize(data.text).encode())
        for image in data.images:
            h.update(hashlib.sha256(image).digest())
        return f"mod:cache:{h.hexdigest()}"

    async def _cache_get(self, key: str) -> Verdict | None:
        try:
            raw = await self.redis.get(key)
        except Exception as exc:  # cache must never break moderation
            log.warning("moderation cache read failed: %s", exc)
            return None
        return Verdict.from_dict(json.loads(raw)) if raw else None

    async def _cache_set(self, key: str, verdict: Verdict) -> None:
        try:
            await self.redis.set(
                key, json.dumps(verdict.to_dict(), default=str), ex=self.settings.moderation_cache_ttl_seconds
            )
        except Exception as exc:
            log.warning("moderation cache write failed: %s", exc)
