"""Kural motoru (Bölüm 8): data/taxonomy.json ile puanlama, güven, halka ve kıdem.

TitleLabelCache isabeti crawl katmanında kontrol edilir (ClassResult.from_json ile).
"""

import json
import re
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from jobwatch.config import DATA_DIR
from jobwatch.core.text import contains_word, fold

TAXONOMY_PATH = DATA_DIR / "taxonomy.json"
DESCRIPTION_CHARS = 1500
# Başlıkta birden çok kıdem sözcüğü varsa öncelik sırası.
SENIORITY_ORDER = ["intern", "management", "lead", "senior", "junior", "mid"]


@dataclass
class ClassResult:
    is_software: bool
    ring: str  # core | it_adjacent | none
    category: str
    seniority: str = "unknown"
    method: str = "rule"  # cache | rule | llm | manual
    score: float = 0.0
    confidence: float = 0.0
    matched_keywords: list[str] = field(default_factory=list)

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def from_json(cls, text: str, method: str = "cache") -> "ClassResult":
        data = json.loads(text)
        names = {f.name for f in fields(cls)}
        data = {k: v for k, v in data.items() if k in names}
        data["method"] = method
        return cls(**data)


def _folded(keywords: list[str]) -> list[str]:
    """Katlar ve tekilleştirir (taxonomy'de Türkçe + ASCII çiftleri aynı anahtara iner)."""
    return list(dict.fromkeys(fold(k) for k in keywords if fold(k)))


class Taxonomy:
    def __init__(self, data: dict):
        self.version = data.get("version")
        self.categories = [
            {
                "key": c["key"],
                "ring": c.get("ring", "core"),
                "title": _folded(c.get("title_keywords", [])),
                "description": _folded(c.get("description_keywords", [])),
            }
            for c in data.get("categories", [])
        ]
        negative = data.get("negative", {})
        self.negative_title = _folded(negative.get("title", []))
        self.negative_description = _folded(negative.get("description", []))
        self.seniority = {
            level: _folded(keywords) for level, keywords in data.get("seniority", {}).items()
        }
        weights = data.get("weights", {})
        self.w_title = weights.get("title", 3)
        self.w_description = weights.get("description", 1)
        self.w_description_cap = weights.get("description_cap", 2)
        self.w_neg_title = weights.get("neg_title", -3)
        self.w_neg_description = weights.get("neg_description", -1)
        self.w_hint = weights.get("category_hint", 2)
        thresholds = data.get("thresholds", {})
        self.accept = thresholds.get("accept", 0.75)
        self.review = thresholds.get("review", 0.5)
        s2c = data.get("score_to_confidence", {})
        self.conf_ge3 = s2c.get("ge3", 0.9)
        self.conf_le0 = s2c.get("le0", 0.1)
        self.conf_mid = s2c.get("mid", 0.55)
        self.sector_words = [fold(w) for w in data.get("sector_words", [])]
        self.tech_patterns = {
            tag: [re.compile(p, re.IGNORECASE) for p in patterns]
            for tag, patterns in data.get("tech_tags", {}).items()
        }
        # Şemanın üstündeki isteğe bağlı alanlar (yoksa kod varsayılanı kullanılır).
        young_rule = data.get("young_talent_rule", {})
        self.young_requires_technical = bool(young_rule.get("requires_technical_keyword", False))
        self.young_technical = _folded(young_rule.get("technical_keywords", []))
        self.negative_exceptions = _folded(data.get("negative_exceptions", []))
        self.aggregator_connector_types = set(data.get("aggregator_connector_types", []))
        self.aggregator_cap = data.get("aggregator_confidence_cap", 0.75)
        self.description_only_min = data.get("description_only_min_score", 1)
        self.city_aliases = {
            fold(alias): canonical
            for canonical, aliases in data.get("city_aliases", {}).items()
            for alias in aliases
        }
        self.workplace_regex = {
            workplace: [re.compile(p, re.IGNORECASE) for p in patterns]
            for workplace, patterns in data.get("workplace_regex", {}).items()
        }
        self.workplace_priority = data.get("workplace_priority", ["hybrid", "remote", "onsite"])
        context_rule = data.get("context_title_rule", {})
        self.context_title = set(_folded(context_rule.get("keywords", [])))
        self.context_words = _folded(context_rule.get("context_keywords", []))
        self.context_title_words = _folded(context_rule.get("title_context_keywords", []))


def load_taxonomy(path: Path = TAXONOMY_PATH) -> Taxonomy:
    if not path.exists():
        raise FileNotFoundError(f"Taksonomi dosyası bulunamadı: {path} (data/taxonomy.json)")
    with path.open(encoding="utf-8") as f:
        return Taxonomy(json.load(f))


_taxonomy: Taxonomy | None = None


def get_taxonomy() -> Taxonomy:
    global _taxonomy
    if _taxonomy is None:
        _taxonomy = load_taxonomy()
    return _taxonomy


def score_to_confidence(score: float, tx: Taxonomy) -> float:
    if score >= 3:
        return tx.conf_ge3
    if score <= 0:
        return tx.conf_le0
    return tx.conf_mid


def detect_seniority(title_folded: str, tx: Taxonomy) -> str:
    for level in SENIORITY_ORDER:
        for keyword in tx.seniority.get(level, []):
            if contains_word(title_folded, keyword):
                return level
    return "unknown"


def _score_category(cat: dict, title_f: str, desc_f: str, tx: Taxonomy,
                    context_ok: bool = True) -> tuple[float, float, list[str]]:
    """(başlık puanı, açıklama puanı, eşleşen anahtarlar)."""
    score = 0.0
    matched: list[str] = []
    for keyword in cat["title"]:
        if keyword in tx.context_title and not context_ok:
            continue
        if contains_word(title_f, keyword):
            score += tx.w_title
            matched.append(f"title:{keyword}")
    desc_score = 0.0
    for keyword in cat["description"]:
        if desc_score >= tx.w_description_cap:
            break
        if contains_word(desc_f, keyword):
            desc_score += tx.w_description
            matched.append(f"desc:{keyword}")
    return score, desc_score, matched


SENIOR_LEVELS = {"senior", "lead", "management"}


def classify(
    title: str,
    description: str = "",
    category_hint: str | None = None,
    taxonomy: Taxonomy | None = None,
    confidence_cap: float | None = None,
) -> ClassResult:
    """confidence_cap: Jooble/LinkedIn guest gibi açıklaması kısa kaynaklarda 0.75 (Bölüm 8)."""
    tx = taxonomy or get_taxonomy()
    title_f = fold(title)
    desc_f = fold((description or "")[:DESCRIPTION_CHARS])

    seniority = detect_seniority(title_f, tx)
    context_ok = (any(contains_word(title_f, k) or contains_word(desc_f, k) for k in tx.context_words)
                  or any(contains_word(title_f, k) for k in tx.context_title_words)
                  or any(r.search(title) for regexes in tx.tech_patterns.values() for r in regexes))
    best_key, best_ring, best_score = "other", "core", 0.0
    best_rank: tuple[float, float] = (0.0, 0.0)
    best_matched: list[str] = []
    general: tuple[float, list[str]] | None = None
    young: tuple[float, list[str]] | None = None
    for cat in tx.categories:
        title_score, desc_score, matched = _score_category(cat, title_f, desc_f, tx, context_ok)
        score = title_score + desc_score
        if score <= 0:
            continue
        if cat["key"] == "young_talent" or cat["ring"] == "young_talent":
            if title_score > 0:  # açıklamadaki "mezun", "mentor" genç yetenek sayılmaz
                young = (title_score, [m for m in matched if m.startswith("title:")])
            continue
        if cat["key"] == "developer_general":
            general = (score, matched)  # yalnızca daha özel kategori yoksa
            continue
        # Başlık eşleşmesi açıklama eşleşmesinden önce gelir.
        if (title_score, score) > best_rank:
            best_rank = (title_score, score)
            best_key, best_ring, best_score, best_matched = cat["key"], cat["ring"], score, matched
    if best_rank[0] <= 0 and general is not None and general[0] >= best_score:
        best_key, best_ring, best_score, best_matched = "developer_general", "core", general[0], general[1]
    # Genç yetenek: başlıkta stajyer/yeni mezun/program adı + başlıkta teknik sinyal; kıdemli ilan olamaz.
    if young is not None and seniority in SENIOR_LEVELS:
        young = None
    if young is not None and tx.young_requires_technical and best_rank[0] <= 0:
        if not any(contains_word(title_f, k) for k in tx.young_technical):
            young = None
    if young is not None:
        best_key, best_ring = "young_talent", "core"
        best_score = max(best_score, young[0])
        best_matched = best_matched + young[1]

    negative = 0.0
    neg_matched: list[str] = []
    exempt = any(contains_word(title_f, k) for k in tx.negative_exceptions)
    for keyword in () if exempt else tx.negative_title:
        if contains_word(title_f, keyword):
            negative += tx.w_neg_title
            neg_matched.append(f"neg_title:{keyword}")
    neg_desc = 0.0
    for keyword in tx.negative_description:
        if neg_desc <= -tx.w_description_cap:
            break
        if contains_word(desc_f, keyword):
            neg_desc += tx.w_neg_description
            neg_matched.append(f"neg_desc:{keyword}")

    hint = tx.w_hint if category_hint else 0.0
    total = best_score + negative + neg_desc + hint
    confidence = score_to_confidence(total, tx)
    if confidence_cap is not None:
        confidence = min(confidence, confidence_cap)
    is_software = total >= 1
    if best_rank[0] <= 0 and young is None and not hint and total < tx.description_only_min:
        is_software = False  # başlıkta sinyal yok, açıklamada tek genel eşleşme
        confidence = min(confidence, tx.conf_le0)

    if is_software and best_key == "young_talent" and seniority == "unknown":
        seniority = "intern"
    return ClassResult(
        is_software=is_software,
        ring=best_ring if is_software else "none",
        category=best_key if is_software else "other",
        seniority=seniority,
        method="rule",
        score=total,
        confidence=confidence,
        matched_keywords=best_matched + neg_matched + (["hint"] if hint else []),
    )
