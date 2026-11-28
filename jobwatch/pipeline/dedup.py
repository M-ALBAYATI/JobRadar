"""Tekilleştirme yardımcıları (Bölüm 9). Otomatik birleştirme yok; yalnızca anahtar ve benzerlik."""

import hashlib
import re
from datetime import datetime

from rapidfuzz.distance import JaroWinkler

from jobwatch.core.text import fold

# Katlanmış şirket adından yasal ekler ayıklanır ("a.ş." -> "a s", "anonim şirketi").
_LEGAL_SUFFIX_RE = re.compile(r"(?<!\w)(t\s+)?a\s*s(?!\w)|(?<!\w)anonim sirketi(?!\w)|(?<!\w)(ltd|sti|limited)(?!\w)")
_WS_RE = re.compile(r"\s+")

JARO_WINKLER_THRESHOLD = 0.92


def canonical_company(name: str) -> str:
    folded = fold(name)
    folded = _LEGAL_SUFFIX_RE.sub(" ", folded)
    return _WS_RE.sub(" ", folded).strip()


def make_cross_key(company: str, title_norm: str, city_norm: str) -> str:
    raw = "|".join([canonical_company(company), title_norm, city_norm])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def title_similarity(title_norm_a: str, title_norm_b: str) -> float:
    return JaroWinkler.normalized_similarity(title_norm_a, title_norm_b)


SIMHASH_MAX_DISTANCE = 3
# Açıklaması olmayan (toplayıcı) ilanda yalnızca başlıkla karar verilir; eşik daha sıkı.
TITLE_ONLY_THRESHOLD = 0.96


def simhash64(description_norm: str | None) -> str | None:
    """Katlanmış açıklamanın 64 bit SimHash'i (16 hex); açıklama yoksa None."""
    tokens = (description_norm or "").split()
    if len(tokens) < 20:
        return None
    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        from simhash import Simhash
    return f"{Simhash(tokens).value:016x}"


def hamming(hex_a: str, hex_b: str) -> int:
    return bin(int(hex_a, 16) ^ int(hex_b, 16)).count("1")


def repost_counts(
    items: list[tuple[int, str, datetime]], reopened: dict[int, int] | None = None,
) -> dict[int, tuple[int, list[datetime]]]:
    """Her ilan için bundan önceki yayın sayısı ve önceki yayın tarihleri. items: (ilan no, grup anahtarı, yayın anı).
    Aynı gruptaki (şirket + başlık + şehir) daha önceki bir günde yayınlanmış kayıtlar ve ilanın kaldırılıp yeniden
    açılması tekrar sayılır; aynı gün açılan aynı başlıklı ilanlar ayrı pozisyon sayılır."""
    groups: dict[str, list[tuple[int, datetime]]] = {}
    for posting_id, key, moment in items:
        groups.setdefault(key, []).append((posting_id, moment))
    result = {}
    for members in groups.values():
        for posting_id, moment in members:
            earlier = sorted(m for other, m in members if other != posting_id and m.date() < moment.date())
            result[posting_id] = (len(earlier) + (reopened or {}).get(posting_id, 0), earlier)
    return result


def is_probable_duplicate(
    title_norm_a: str, title_norm_b: str, simhash_a: str | None = None, simhash_b: str | None = None,
    threshold: float = JARO_WINKLER_THRESHOLD,
) -> bool:
    """"Muhtemel kopya" (Bölüm 9 fuzzy): başlık Jaro-Winkler >= 0.92 ve açıklama SimHash Hamming <= 3;
    aynı şirket + şehir + 30 gün penceresi crawl katmanında kontrol edilir. Otomatik birleştirme yok."""
    similarity = title_similarity(title_norm_a, title_norm_b)
    if simhash_a and simhash_b:
        return similarity >= threshold and hamming(simhash_a, simhash_b) <= SIMHASH_MAX_DISTANCE
    return similarity >= TITLE_ONLY_THRESHOLD
