"""Text normalisation that defeats common obfuscation tricks.

Everything (Russian Cyrillic, Turkmen Latin/Cyrillic, English) is folded into a single
lower-case Latin "skeleton" so one stem list catches «порно», «p0rn0», «п.о.р.н.о», «пoрно»
(with Latin 'o'), «PORNO», «poooorno» and so on.
"""

from __future__ import annotations

import re
import unicodedata

ZERO_WIDTH_RE = re.compile("[­͏؜ᅟᅠ឴឵᠎​-‏‪-‮⁠-⁯﻿]")
TOKEN_RE = re.compile(r"[a-z0-9]+")

TURKMEN_LATIN = {"ä": "a", "ç": "ch", "ň": "n", "ö": "o", "ş": "sh", "ü": "u", "ý": "y", "ž": "zh", "ı": "i", "ğ": "g"}

CYRILLIC = {
    "а": "a",
    "б": "b",
    "в": "v",
    "г": "g",
    "д": "d",
    "е": "e",
    "ё": "e",
    "ж": "zh",
    "з": "z",
    "и": "i",
    "й": "y",
    "к": "k",
    "л": "l",
    "м": "m",
    "н": "n",
    "о": "o",
    "п": "p",
    "р": "r",
    "с": "s",
    "т": "t",
    "у": "u",
    "ф": "f",
    "х": "h",
    "ц": "ts",
    "ч": "ch",
    "ш": "sh",
    "щ": "sch",
    "ъ": "",
    "ы": "y",
    "ь": "",
    "э": "e",
    "ю": "yu",
    "я": "ya",
    "і": "i",
    "ї": "i",
    "є": "e",
    "ґ": "g",
    # Turkmen / Kazakh Cyrillic extras
    "ә": "a",
    "ң": "n",
    "ө": "o",
    "ү": "u",
    "җ": "zh",
    "ұ": "u",
    "қ": "k",
    "ғ": "g",
    "һ": "h",
}

# Latin letters that look like Cyrillic ones; used only inside mixed-script tokens.
LATIN_TO_CYRILLIC_HOMOGLYPH = {
    "a": "а",
    "b": "в",
    "c": "с",
    "e": "е",
    "h": "н",
    "k": "к",
    "m": "м",
    "o": "о",
    "p": "р",
    "t": "т",
    "x": "х",
    "y": "у",
    "u": "и",
    "n": "п",
    "r": "г",
}

LEET = {"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s", "€": "e", "|": "i", "!": "i"}

_CYR_RE = re.compile("[Ѐ-ӿ]")
_LAT_RE = re.compile("[a-z]")
_RAW_TOKEN_RE = re.compile(r"[\w@$€|!]+", re.UNICODE)
_LEET_RUN_RE = re.compile(r"[0-9@$€|!]+")
_EDGE_PUNCT_RE = re.compile(r"^[@$€|!]+|[@$€|!]+$")


def _strip_marks(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


def _fold_token(token: str) -> str:
    has_cyr = bool(_CYR_RE.search(token))
    has_lat = bool(_LAT_RE.search(token))
    if has_cyr and has_lat:
        # Mixed script — attacker substituted lookalikes; map Latin glyphs to Cyrillic first.
        token = "".join(LATIN_TO_CYRILLIC_HOMOGLYPH.get(ch, ch) for ch in token)
    if any(ch.isalpha() for ch in token):
        token = _LEET_RUN_RE.sub(_leet_run, token)
    out: list[str] = []
    for ch in token:
        if ch in TURKMEN_LATIN:
            out.append(TURKMEN_LATIN[ch])
        elif ch in CYRILLIC:
            out.append(CYRILLIC[ch])
        else:
            out.append(ch)
    folded = _strip_marks("".join(out))
    return re.sub(r"[^a-z0-9]", "", folded)


def _leet_run(match: re.Match[str]) -> str:
    run, start, end, src = match.group(0), match.start(), match.end(), match.string
    touches_letter = (start > 0 and src[start - 1].isalpha()) or (end < len(src) and src[end].isalpha())
    if len(run) <= 2 and touches_letter:
        return "".join(LEET.get(ch, ch) for ch in run)
    return run


def _collapse_repeats(token: str) -> str:
    return re.sub(r"([a-z])\1+", r"\1", token)


def normalize(text: str) -> str:
    """Return a space separated Latin skeleton of the text."""
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", text)
    text = ZERO_WIDTH_RE.sub("", text).lower()
    raw = (_EDGE_PUNCT_RE.sub("", t) for t in _RAW_TOKEN_RE.findall(text))
    tokens = [_collapse_repeats(_fold_token(t)) for t in raw if t]
    tokens = [t for t in tokens if t]
    # Re-join obfuscations like "п о р н о" / "p.o.r.n.o" (runs of single characters).
    merged: list[str] = []
    run: list[str] = []
    for tok in tokens:
        if len(tok) == 1:
            run.append(tok)
            continue
        if len(run) >= 3:
            merged.append(_collapse_repeats("".join(run)))
        else:
            merged.extend(run)
        run = []
        merged.append(tok)
    if len(run) >= 3:
        merged.append(_collapse_repeats("".join(run)))
    else:
        merged.extend(run)
    return " ".join(merged)


def tokens(normalized: str) -> list[str]:
    return TOKEN_RE.findall(normalized)
