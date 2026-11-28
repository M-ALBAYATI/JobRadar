"""RawJob -> normalize edilmiş alanlar (Bölüm 8 normalize, Bölüm 9 ContentHash/CrossKey)."""

import hashlib
import re
from dataclasses import dataclass, field

from selectolax.lexbor import LexborHTMLParser as HTMLParser

from jobwatch.core.models import RawJob
from jobwatch.core.text import fold
from jobwatch.pipeline.classify import Taxonomy
from jobwatch.pipeline.dedup import make_cross_key


@dataclass
class NormalizedJob:
    title: str
    title_norm: str
    description: str
    description_norm: str
    summary: str
    city: str | None
    city_norm: str
    workplace_type: str
    salary_min: float | None
    salary_max: float | None
    salary_currency: str | None
    tech_tags: list[str] = field(default_factory=list)
    content_hash: str = ""
    cross_key: str = ""


# (katlanmış metinde aranan parça, kanonik şehir); sıra önemli
CITY_RULES = [
    ("istanbul", "istanbul"),
    ("ankara", "ankara"),
    ("izmir", "izmir"),
    ("gebze", "kocaeli"),
    ("kocaeli", "kocaeli"),
    ("bursa", "bursa"),
    ("antalya", "antalya"),
    ("turkiye geneli", "remote"),
    ("tum turkiye", "remote"),
    ("uzaktan", "remote"),
    ("remote", "remote"),
]

WORKPLACE_HINTS = [
    ("remote", "remote"),
    ("uzaktan", "remote"),
    ("hybrid", "hybrid"),
    ("hibrit", "hybrid"),
    ("onsite", "onsite"),
    ("on site", "onsite"),
    ("office", "onsite"),
    ("ofis", "onsite"),
]
_REMOTE_RE = re.compile(r"(?<!\w)(uzaktan calisma|remote)(?!\w)")
_HYBRID_RE = re.compile(r"(?<!\w)(hibrit|hybrid)(?!\w)")

_AMOUNT = r"(\d{1,3}(?:[.,]\d{3})+|\d{4,7})"
_CURRENCY = r"(₺|tl|try|usd|\$|eur|€)"
SALARY_RANGE_RE = re.compile(_AMOUNT + r"\s*(?:-|–|—|ile)\s*" + _AMOUNT + r"\s*" + _CURRENCY, re.IGNORECASE)
SALARY_SINGLE_RE = re.compile(_AMOUNT + r"\s*" + _CURRENCY, re.IGNORECASE)
CURRENCY_MAP = {"₺": "TRY", "tl": "TRY", "try": "TRY", "usd": "USD", "$": "USD", "eur": "EUR", "€": "EUR"}
_WS_RE = re.compile(r"\s+")
_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")


def html_to_text(html: str | None) -> str:
    if not html:
        return ""
    text = HTMLParser(html).text(separator=" ")
    return _WS_RE.sub(" ", text).strip()


def canonical_city(city: str | None, taxonomy: Taxonomy | None = None) -> str:
    folded = fold(city or "")
    if not folded:
        return ""
    if taxonomy is not None and folded in taxonomy.city_aliases:
        return taxonomy.city_aliases[folded]
    for needle, canonical in CITY_RULES:
        if needle in folded:
            return canonical
    return folded


def detect_workplace(hint: str | None, description_norm: str, taxonomy: Taxonomy | None = None) -> str:
    """ATS alanı (hint) önce; yoksa taxonomy.workplace_regex, o da yoksa yerleşik regex."""
    hint_f = fold(hint or "")
    if hint_f:
        for needle, value in WORKPLACE_HINTS:
            if needle in hint_f:
                return value
    if taxonomy is not None and taxonomy.workplace_regex:
        for workplace in taxonomy.workplace_priority:
            if any(r.search(description_norm) for r in taxonomy.workplace_regex.get(workplace, [])):
                return workplace
        return "unknown"
    if _REMOTE_RE.search(description_norm):
        return "remote"
    if _HYBRID_RE.search(description_norm):
        return "hybrid"
    return "unknown"


def _amount(text: str) -> float:
    return float(re.sub(r"[.,]", "", text))


def extract_salary(hint: str | None, description: str) -> tuple[float | None, float | None, str | None]:
    for text in (hint or "", description[:3000]):
        if not text:
            continue
        m = SALARY_RANGE_RE.search(text)
        if m:
            return _amount(m.group(1)), _amount(m.group(2)), CURRENCY_MAP[m.group(3).lower()]
        m = SALARY_SINGLE_RE.search(text)
        if m:
            amount = _amount(m.group(1))
            return amount, amount, CURRENCY_MAP[m.group(2).lower()]
    return None, None, None


def extract_tech_tags(text: str, patterns: dict[str, list[re.Pattern]] | None) -> list[str]:
    if not patterns or not text:
        return []
    return [tag for tag, regexes in patterns.items() if any(r.search(text) for r in regexes)]


def summarize(description: str, max_chars: int = 300) -> str:
    sentences = _SENTENCE_RE.split(description.strip())
    summary = " ".join(s for s in sentences[:2] if s)
    return summary[:max_chars].strip()


def content_hash(norm: "NormalizedJob") -> str:
    salary = f"{norm.salary_min}|{norm.salary_max}|{norm.salary_currency}"
    raw = "|".join([norm.title_norm, norm.description_norm, norm.city_norm, norm.workplace_type, salary])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def normalize(raw: RawJob, company_canonical: str, taxonomy: Taxonomy | None = None) -> NormalizedJob:
    title = _WS_RE.sub(" ", raw.title).strip()
    description = html_to_text(raw.description_html)
    description_norm = fold(description)
    city = raw.city.strip() if raw.city else None
    salary_min, salary_max, currency = extract_salary(raw.salary_hint, description)
    norm = NormalizedJob(
        title=title,
        title_norm=fold(title),
        description=description,
        description_norm=description_norm,
        summary=summarize(description),
        city=city,
        city_norm=canonical_city(city, taxonomy),
        workplace_type=detect_workplace(raw.workplace_hint, description_norm, taxonomy),
        salary_min=salary_min,
        salary_max=salary_max,
        salary_currency=currency,
        tech_tags=extract_tech_tags(f"{title} {description}", taxonomy.tech_patterns if taxonomy else None),
    )
    norm.content_hash = content_hash(norm)
    norm.cross_key = make_cross_key(company_canonical or raw.company_name or "", norm.title_norm, norm.city_norm)
    return norm
