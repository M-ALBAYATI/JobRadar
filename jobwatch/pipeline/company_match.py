"""Toplayıcı ilanlarında şirket adı -> 79 şirketlik liste (Bölüm 7.2): yasal ek ayıklanmış katlanmış ad,
takma ad tablosu, en uzun önek eşleşmesi, yoksa rapidfuzz; listede yoksa sektör sözcükleri."""

import json
import re
from functools import lru_cache

from rapidfuzz import fuzz

from jobwatch.config import DATA_DIR
from jobwatch.core.text import contains_word, fold
from jobwatch.pipeline.dedup import canonical_company

FUZZY_THRESHOLD = 92
# Kariyer.net / Jooble'da görülen resmi unvan -> canonical_name
ALIASES = {
    "turk ekonomi bankasi": "teb",
    "qnb finansbank": "qnb",
    "finansbank": "qnb",
    "enpara bank": "enpara",
    "is bankasi": "turkiye-is-bankasi",
    "t c ziraat bankasi": "ziraat-bankasi",
    "turkiye cumhuriyeti ziraat bankasi": "ziraat-bankasi",
    "turkiye vakiflar bankasi": "vakifbank",
    "turkiye halk bankasi": "halkbank",
    "ing bank": "ing-turkiye",
    "hsbc bank": "hsbc-turkiye",
    "citibank": "citi-turkiye",
    "odea bank": "odeabank",
    "yapi ve kredi bankasi": "yapi-kredi",
    "kuveyt turk katilim bankasi": "kuveyt-turk",
    "garanti emeklilik ve hayat": "garanti-bbva-emeklilik",
    "anadolu anonim turk sigorta sirketi": "anadolu-sigorta",
    "metlife emeklilik": "metlife-emeklilik-ve-hayat",
    "agesa hayat ve emeklilik": "agesa",
    "tusas": "tusas",
    "turk havacilik ve uzay sanayii": "tusas",
    "epam": "epam-turkiye",
    "d market elektronik": "hepsiburada",
    "delivery hero": "yemeksepeti",
}


def _company_key(name: str) -> str:
    return canonical_company(re.sub(r"\(.*?\)", " ", name or ""))


@lru_cache
def _companies() -> list[tuple[str, str, str]]:
    """(anahtar, canonical_name, görünen ad), uzun anahtar önce."""
    with (DATA_DIR / "companies.json").open(encoding="utf-8") as f:
        data = json.load(f)
    rows = [(_company_key(c["name"]), c["canonical_name"], c["name"]) for c in data]
    return sorted(rows, key=lambda r: len(r[0]), reverse=True)


def match_company(name: str | None) -> tuple[str, str] | None:
    """(canonical_name, görünen ad) ya da None."""
    key = _company_key(name or "")
    if not key:
        return None
    companies = _companies()
    by_canonical = {c[1]: c for c in companies}
    for alias, canonical in ALIASES.items():
        if key == alias or key.startswith(alias + " "):
            row = by_canonical.get(canonical)
            if row:
                return row[1], row[2]
    for company_key, canonical, display in companies:
        if key == company_key or key.startswith(company_key + " "):
            return canonical, display
    best = max(companies, key=lambda c: fuzz.ratio(key, c[0]))
    if fuzz.ratio(key, best[0]) >= FUZZY_THRESHOLD:
        return best[1], best[2]
    return None


def has_sector_word(name: str | None, sector_words: list[str]) -> bool:
    folded = fold(name or "")
    return any(contains_word(folded, w) for w in sector_words if w)
