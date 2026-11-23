"""Stage 1: instant regex / blacklist / link / anti-obfuscation pre-filter (no I/O)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from urllib.parse import urlsplit

from app.moderation.entities import Category, sort_by_severity
from app.moderation.normalize import normalize, tokens
from app.moderation.wordlists import (
    BLACKLISTED_DOMAIN_KEYWORDS,
    HARD,
    INVITE_PATTERNS,
    SHORTENER_DOMAINS,
    SOFT,
    TELEGRAM_LINK_PATTERN,
)

URL_RE = re.compile(
    r"(?:(?:https?|ftp)://|www\.)[^\s<>\"']+"
    r"|\b(?:[a-z0-9-]+\.)+(?:com|ru|net|org|io|me|tm|tr|ae|de|us|uk|kr|cy|xyz|top|info|biz|cc|ly|gg|site|online|"
    r"shop|club|app|link|live|pro|store|vip|win|bet|su|ua|kz|uz|by|eu|co)\b(?:/[^\s<>\"']*)?",
    re.IGNORECASE,
)
INVITE_RE = re.compile("|".join(INVITE_PATTERNS), re.IGNORECASE)
TG_LINK_RE = re.compile(TELEGRAM_LINK_PATTERN, re.IGNORECASE)
MENTION_RE = re.compile(r"(?<![\w.])@([a-zA-Z][\w]{3,31})")
EMOJI_RE = re.compile("[\U0001f300-\U0001faff☀-➿]")
RAW_ADULT_RE = re.compile(r"(?<![\w])(?:x{3,}|18\s*\+|21\s*\+)(?![\w])", re.IGNORECASE)
PHONE_SPAM_RE = re.compile(r"(?:\+?\d[\d\s()-]{8,}\d.*){3,}", re.DOTALL)


@dataclass(slots=True)
class _Entry:
    value: str
    prefix: bool
    phrase: bool


@dataclass(slots=True)
class PrefilterResult:
    blocked: bool = False
    categories: list[str] = field(default_factory=list)
    suspicious: list[str] = field(default_factory=list)
    matches: list[str] = field(default_factory=list)
    links: list[str] = field(default_factory=list)
    reason: str = ""

    @property
    def has_links(self) -> bool:
        return bool(self.links)


def _compile(raw: list[str]) -> list[_Entry]:
    out: list[_Entry] = []
    for item in raw:
        prefix = item.endswith("*")
        norm = normalize(item.rstrip("*").replace("*", ""))
        if not norm:
            continue
        out.append(_Entry(value=norm, prefix=prefix, phrase=" " in norm))
    return out


@lru_cache(maxsize=1)
def _dictionaries() -> tuple[dict[str, list[_Entry]], dict[str, list[_Entry]]]:
    return (
        {cat: _compile(words) for cat, words in HARD.items()},
        {cat: _compile(words) for cat, words in SOFT.items()},
    )


def _match(entries: list[_Entry], norm_text: str, toks: list[str]) -> list[str]:
    hits: list[str] = []
    padded = f" {norm_text} "
    for entry in entries:
        if entry.phrase:
            if entry.prefix:
                # phrase with prefix stems: every word must prefix-match consecutive tokens
                words = entry.value.split()
                for i in range(len(toks) - len(words) + 1):
                    if all(toks[i + j].startswith(w) for j, w in enumerate(words)):
                        hits.append(entry.value)
                        break
            elif f" {entry.value} " in padded or f" {entry.value}" in padded:
                hits.append(entry.value)
        elif entry.prefix:
            if any(t.startswith(entry.value) for t in toks):
                hits.append(entry.value)
        elif entry.value in toks:
            hits.append(entry.value)
    return hits


def _domain(url: str) -> str:
    candidate = url if "://" in url else f"http://{url}"
    host = (urlsplit(candidate).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def _domain_allowed(host: str, allowed: list[str]) -> bool:
    return any(host == d or host.endswith("." + d) for d in allowed)


def _domain_blacklisted(host: str) -> bool:
    for label in host.replace("-", "").split("."):
        for keyword in BLACKLISTED_DOMAIN_KEYWORDS:
            if label.startswith(keyword) or (len(keyword) >= 5 and keyword in label):
                return True
    return False


def extract_links(text: str) -> list[str]:
    return [m.group(0) for m in URL_RE.finditer(text or "")]


def run_prefilter(
    text: str,
    *,
    allow_links: bool = True,
    allowed_domains: list[str] | None = None,
    extra_links: list[str] | None = None,
) -> PrefilterResult:
    """Analyse a text. `extra_links` are URLs hidden in Telegram entities (text_link)."""
    result = PrefilterResult()
    text = text or ""
    allowed = allowed_domains or []
    hard, soft = _dictionaries()
    norm = normalize(text)
    toks = tokens(norm)
    blocked: set[str] = set()
    suspicious: set[str] = set()

    for cat, entries in hard.items():
        hits = _match(entries, norm, toks)
        if hits:
            blocked.add(cat)
            result.matches.extend(hits)
    for cat, entries in soft.items():
        hits = _match(entries, norm, toks)
        if hits:
            suspicious.add(cat)
            result.matches.extend(f"~{h}" for h in hits)

    if RAW_ADULT_RE.search(text):
        suspicious.add(Category.SEXUAL)

    # ---- links ----
    links = extract_links(text) + list(extra_links or [])
    result.links = links
    if INVITE_RE.search(text) or any(INVITE_RE.search(link) for link in links):
        blocked.add(Category.LINKS)
        result.matches.append("invite-link")
    for link in links:
        host = _domain(link)
        if host in SHORTENER_DOMAINS:
            blocked.add(Category.LINKS)
            result.matches.append(f"shortener:{host}")
        elif _domain_blacklisted(host):
            blocked.add(Category.LINKS)
            result.matches.append(f"blacklisted-domain:{host}")
        elif TG_LINK_RE.match(link) or host in {"t.me", "telegram.me", "telegram.dog"}:
            blocked.add(Category.LINKS)  # channel/group promo
            result.matches.append("telegram-promo-link")
        elif not allow_links and not _domain_allowed(host, allowed):
            blocked.add(Category.LINKS)
            result.matches.append(f"link-not-allowed:{host}")

    # ---- spam heuristics ----
    mentions = MENTION_RE.findall(text)
    if len(mentions) >= 5:
        blocked.add(Category.SPAM)
        result.matches.append("mass-mentions")
    elif any(m.lower().endswith("bot") for m in mentions) or len(mentions) >= 3:
        suspicious.add(Category.SPAM)
    letters = [c for c in text if c.isalpha()]
    if len(letters) >= 30 and sum(c.isupper() for c in letters) / len(letters) > 0.75:
        suspicious.add(Category.SPAM)
        result.matches.append("caps")
    if len(EMOJI_RE.findall(text)) >= 20:
        suspicious.add(Category.SPAM)
        result.matches.append("emoji-flood")
    if PHONE_SPAM_RE.search(text):
        suspicious.add(Category.SPAM)
        result.matches.append("phone-list")
    if len(text) > 30 and len(set(norm.replace(" ", ""))) <= 3:
        blocked.add(Category.SPAM)
        result.matches.append("garbage")

    result.matches = list(dict.fromkeys(result.matches))
    result.categories = sort_by_severity(blocked)
    result.suspicious = sort_by_severity(suspicious - blocked)
    result.blocked = bool(blocked)
    if result.blocked:
        result.reason = "Сработал стоп-фильтр: " + ", ".join(result.categories)
    return result
