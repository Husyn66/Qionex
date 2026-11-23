import pytest

from app.moderation.entities import Category
from app.moderation.normalize import normalize
from app.moderation.prefilter import run_prefilter


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("ПОРНО", "porno"),
        ("p0rn0", "porno"),
        ("п.о.р.н.о", "porno"),
        ("пoрно", "porno"),  # Latin "o" inside a Cyrillic word
        ("poooorno", "porno"),
        ("Сдаю комнату 500$", "sdayu komnatu 500"),
        ("Türkmenistan", "turkmenistan"),
    ],
)
def test_normalize(raw, expected):
    assert normalize(raw) == expected


@pytest.mark.parametrize(
    ("text", "category"),
    [
        ("п.о.р.н.о бесплатно", Category.SEXUAL),
        ("Интим-услуги недорого, пишите", Category.SEXUAL),
        ("Продам мефедрон, закладки по городу", Category.DRUGS),
        ("Заработок БЕЗ вложений от 1000$ в день", Category.SCAM),
        ("Купить диплом любого вуза", Category.SCAM),
        ("Все на митинг завтра у посольства!", Category.POLITICS),
        ("Подписывайтесь t.me/+AbCdEf123", Category.LINKS),
        ("Вот ссылка https://bit.ly/abc", Category.LINKS),
        ("seni öldürerin", Category.VIOLENCE),
        ("@a1111 @b2222 @c3333 @d4444 @e5555 заходите", Category.SPAM),
    ],
)
def test_hard_block(text, category):
    result = run_prefilter(text)
    assert result.blocked
    assert category in result.categories


@pytest.mark.parametrize(
    "text",
    [
        "Ребята, кто знает хорошего юриста в Дубае?",
        "Сдаю комнату в Стамбуле, 500$ в месяц, район Фатих",
        "Men size minnetdar! Sag boluň",
        "Миннетдар, доган, очень помог",
        "Хачапури в Стамбуле где вкусные?",
        "Нужен попутчик Ларнака — Стамбул 12 декабря, документы",
        "Подскажите, как продлить ikamet в Анкаре?",
        "Спасибо большое за помощь с переводом!",
    ],
)
def test_clean_messages_pass(text):
    result = run_prefilter(text)
    assert not result.blocked, result.matches


def test_soft_words_are_hints_not_blocks():
    result = run_prefilter("Президент подписал указ о новых визах")
    assert not result.blocked
    assert Category.POLITICS in result.suspicious


def test_links_forbidden_in_strict_mode_but_allowlist_works():
    assert run_prefilter("см. https://example.org/page", allow_links=False).blocked
    assert not run_prefilter("см. www.google.com/maps", allow_links=False, allowed_domains=["google.com"]).blocked
    assert not run_prefilter("см. https://example.org/page", allow_links=True).blocked


def test_hidden_text_link_is_checked():
    result = run_prefilter("нажмите сюда", extra_links=["https://t.me/+secretinvite"])
    assert result.blocked and Category.LINKS in result.categories


def test_domain_blacklist_has_no_substring_false_positives():
    assert not run_prefilter("https://alphabet.com and https://sussex.ac.uk").blocked
    assert run_prefilter("https://bestcasino777.com").blocked
