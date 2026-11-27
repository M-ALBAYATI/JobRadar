"""Türkçe metin katlama (Bölüm 8). casefold/unidecode kullanılmaz: İ/ı tuzağı."""

import re

_TR_UPPER = str.maketrans({"İ": "i", "I": "ı"})
_DIACRITICS = str.maketrans(
    {
        "ş": "s",
        "ğ": "g",
        "ı": "i",
        "ö": "o",
        "ü": "u",
        "ç": "c",
        "â": "a",
        "î": "i",
        "û": "u",
    }
)
# Harf, rakam, boşluk, '#', '+' kalır (c#, c++); gerisi boşluk olur.
_PUNCT_RE = re.compile(r"[^\w\s#+]", re.UNICODE)
_WS_RE = re.compile(r"\s+")


def tr_lower(s: str) -> str:
    return s.translate(_TR_UPPER).lower()


def fold(s: str) -> str:
    if not s:
        return ""
    s = tr_lower(s).translate(_DIACRITICS)
    s = _PUNCT_RE.sub(" ", s)
    return _WS_RE.sub(" ", s).strip()


def contains_word(haystack_folded: str, needle_folded: str) -> bool:
    """Katlanmış metinde katlanmış anahtar kelimeyi sözcük sınırlarıyla arar.

    4+ harfli anahtarda sondaki Türkçe ek (stajyer-i, gelistirici-si, uzman-lari) tolere edilir;
    kısa anahtarlarda ("go", "bt") tam sözcük aranır.
    """
    if not needle_folded:
        return False
    suffix = r"\w{0,4}" if len(needle_folded) >= 4 else ""
    pattern = r"(?<![\w#+])" + re.escape(needle_folded) + suffix + r"(?![\w#+])"
    return re.search(pattern, haystack_folded) is not None
