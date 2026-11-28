import json
import re

from jobwatch.db.models import Classification

BACK_TECH = {".NET", "Java", "Node", "Python", "Go"}
FRONT_TECH = {"React", "Angular", "Vue", "TypeScript", "JavaScript"}
DB_TECH = {"SQL Server", "Oracle", "PostgreSQL", "MongoDB"}
MOBILE_TECH = {"Swift", "Kotlin", "Flutter"}
STACK_CATEGORIES = {"fullstack", "backend", "frontend", "developer_general"}
PART_LABEL = {"back": "Back", "front": "Front", "db": "DB"}
AI_TECH = {"LLM", "ML"}
AI_TITLE_RE = re.compile(r"\b(ai|llm|llmops|genai|agentic|ml|mlops|nlp|yapay zeka|machine learning|makine ogrenmesi|"
                         r"deep learning|derin ogrenme|data scien\w*|veri bilim\w*|computer vision|prompt)\b")


def stack_parts(cls: Classification | None, tech_tags_json: str | None) -> set[str]:
    tags = set(json.loads(tech_tags_json or "[]"))
    category = cls.category if cls is not None else None
    parts = set()
    if category in ("backend", "fullstack") or tags & BACK_TECH:
        parts.add("back")
    if category in ("frontend", "fullstack") or tags & FRONT_TECH:
        parts.add("front")
    if category == "dba" or tags & DB_TECH:
        parts.add("db")
    return parts


def stack_label(cls: Classification | None, tech_tags_json: str | None) -> str:
    parts = stack_parts(cls, tech_tags_json)
    return " · ".join(PART_LABEL[p] for p in ("back", "front", "db") if p in parts)


FRAMEWORK_TECH = BACK_TECH | FRONT_TECH | MOBILE_TECH | {"jQuery", "Redux", "Entity Framework"}
LANGUAGE_TECH = BACK_TECH | MOBILE_TECH


def tech_hits(tech_tags_json: str | None, known: list[str]) -> list[str]:
    tags = set(json.loads(tech_tags_json or "[]"))
    return [t for t in known if t in tags]


def knows_main(tech_tags_json: str | None, known: list[str]) -> bool:
    return bool(set(tech_hits(tech_tags_json, known)) & FRAMEWORK_TECH)


# Bilinmeyen her backend ya da mobil dil 10 puan düşürür; böylece Java + Oracle + Docker isteyen ilan, .NET bilenin
# .NET ilanının altında kalır.
def fit_score(tech_tags_json: str | None, known: list[str]) -> int:
    tags = set(json.loads(tech_tags_json or "[]"))
    hits = tags & set(known)
    tools = hits - FRAMEWORK_TECH - DB_TECH
    unknown_languages = (tags & LANGUAGE_TECH) - set(known)
    return 10 * len(hits & FRAMEWORK_TECH) + 3 * len(hits & DB_TECH) + len(tools) - 10 * len(unknown_languages)


# Geliştirici kategorisi dışındaki ilan da etiketlerinde hem backend hem frontend varsa uyar
# (ör. ".NET + Angular" isteyen yazılım mimarı).
def fits_fullstack(cls: Classification | None, tech_tags_json: str | None) -> bool:
    if cls is None or not cls.is_software or cls.ring != "core":
        return False
    parts = stack_parts(cls, tech_tags_json)
    if cls.category in STACK_CATEGORIES:
        tags = set(json.loads(tech_tags_json or "[]"))
        return not (tags & MOBILE_TECH and not parts & {"back", "front"})
    return "back" in parts and "front" in parts


# Açıklamada geçen ML/LLM etiketi tek başına yetmez (ör. DBA ilanında "machine learning"); başlık ya da kategori gerekir.
def is_ai(cls: Classification | None, title_norm: str | None, tech_tags_json: str | None) -> bool:
    if AI_TITLE_RE.search(title_norm or ""):
        return True
    tags = set(json.loads(tech_tags_json or "[]"))
    return cls is not None and cls.category == "data_science_ml" and bool(tags & AI_TECH)
