import httpx
import pytest
from openai import AsyncOpenAI

from app.config import Settings
from app.moderation import Context, Decision, ModerationEngine, ModerationInput
from app.moderation.ai import AIModerator, AIResult
from app.moderation.entities import Category


class FakeRedis:
    def __init__(self):
        self.data = {}

    async def get(self, key):
        return self.data.get(key)

    async def set(self, key, value, ex=None, nx=False):
        if nx and key in self.data:
            return None
        self.data[key] = value
        return True


class FakeAI:
    enabled = True

    def __init__(self, mod: AIResult, cls: AIResult):
        self.mod, self.cls, self.calls = mod, cls, 0

    async def moderate(self, text, images):
        self.calls += 1
        return self.mod

    async def classify(self, text, images, hints, context):
        return self.cls


def engine_with(mod, cls):
    settings = Settings(openai_api_key="sk-test", bot_token="1:x")
    return ModerationEngine(settings, FakeRedis(), ai=FakeAI(mod, cls))


OK = AIResult(ok=True, decision=Decision.ALLOW)
DOWN = AIResult(ok=False, error="timeout")


async def test_prefilter_blocks_before_ai():
    eng = engine_with(OK, OK)
    verdict = await eng.check(ModerationInput(text="закладки мефедрон"))
    assert verdict.blocked and verdict.source == "prefilter"
    assert eng.ai.calls == 0


async def test_llm_political_block():
    cls = AIResult(
        ok=True, decision=Decision.BLOCK, categories=[Category.POLITICS], score=0.93, reason="Призыв к протесту"
    )
    verdict = await engine_with(OK, cls).check(ModerationInput(text="Давайте все вместе выразим недовольство властями"))
    assert verdict.decision == Decision.BLOCK
    assert verdict.categories == [Category.POLITICS]


async def test_both_ai_down_is_unavailable():
    verdict = await engine_with(DOWN, DOWN).check(ModerationInput(text="Обычное сообщение про работу в Стамбуле"))
    assert verdict.decision == Decision.UNAVAILABLE


async def test_moderation_only_with_political_hint_escalates_to_review():
    verdict = await engine_with(OK, DOWN).check(ModerationInput(text="Что думаете про президента и оппозицию?"))
    assert verdict.decision == Decision.REVIEW
    assert Category.POLITICS in verdict.categories


async def test_off_topic_never_blocks_chat_but_reviews_listing():
    cls = AIResult(ok=True, decision=Decision.REVIEW, categories=[Category.OFF_TOPIC], score=0.6)
    chat = await engine_with(OK, cls).check(ModerationInput(text="Какая сегодня погода у всех?"))
    assert chat.decision == Decision.ALLOW
    listing = await engine_with(OK, cls).check(
        ModerationInput(text="Продаю коллекцию марок", context=Context.LISTING, strict=True)
    )
    assert listing.decision == Decision.REVIEW


async def test_verdicts_are_cached():
    eng = engine_with(OK, OK)
    data = ModerationInput(text="Ищу работу поваром в Анкаре")
    await eng.check(data)
    again = await eng.check(data)
    assert again.cached and eng.ai.calls == 1


# ---- the real AIModerator against a mocked OpenAI HTTP API --------------------------
def _mock_client(handler) -> AsyncOpenAI:
    return AsyncOpenAI(
        api_key="sk-test", http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)), max_retries=0
    )


def _moderation_payload(**scores):
    cats = [
        "sexual",
        "sexual/minors",
        "hate",
        "hate/threatening",
        "harassment",
        "harassment/threatening",
        "self-harm",
        "self-harm/intent",
        "self-harm/instructions",
        "violence",
        "violence/graphic",
        "illicit",
        "illicit/violent",
    ]
    return {
        "id": "modr-1",
        "model": "omni-moderation-latest",
        "results": [
            {
                "flagged": any(v > 0.5 for v in scores.values()),
                "categories": {c: scores.get(c, 0) > 0.5 for c in cats},
                "category_scores": {c: scores.get(c, 0.001) for c in cats},
                "category_applied_input_types": {c: ["text"] for c in cats},
            }
        ],
    }


async def test_ai_moderator_parses_openai_responses():
    def handler(request: httpx.Request):
        if request.url.path.endswith("/moderations"):
            return httpx.Response(200, json=_moderation_payload(sexual=0.97))
        return httpx.Response(
            200,
            json={
                "id": "c1",
                "object": "chat.completion",
                "created": 1,
                "model": "gpt-4o-mini",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {
                            "role": "assistant",
                            "content": '{"verdict":"block","categories":["sexual"],"confidence":0.95,"reason":"Интим-услуги"}',
                        },
                    }
                ],
            },
        )

    ai = AIModerator(Settings(openai_api_key="sk-test", bot_token="1:x"))
    ai.client = _mock_client(handler)
    mod = await ai.moderate("text", [])
    assert mod.ok and mod.decision == Decision.BLOCK and mod.categories == [Category.SEXUAL]
    cls = await ai.classify("text", [], [], "chat")
    assert cls.ok and cls.decision == Decision.BLOCK and cls.reason == "Интим-услуги"


async def test_ai_moderator_handles_api_errors_and_opens_circuit():
    ai = AIModerator(Settings(openai_api_key="sk-test", bot_token="1:x"))
    ai.client = _mock_client(lambda request: httpx.Response(500, json={"error": {"message": "boom"}}))
    for _ in range(5):
        assert not (await ai.moderate("hi", [])).ok
    assert ai.moderation_breaker.is_open
    assert (await ai.moderate("hi", [])).error == "circuit-open"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Спасибо!", True),
        ("рахмат брат", True),
        ("Sag boluň", True),
        ("/thanks", True),
        ("Миннетдар", True),
        ("Подскажите адрес консульства", False),
    ],
)
def test_thanks_detection(text, expected):
    from app.services.karma import is_thanks

    assert is_thanks(text) is expected
