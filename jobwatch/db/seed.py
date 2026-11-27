"""data/companies.json ve data/sources.json -> Company/Source (idempotent upsert)."""

import json
from pathlib import Path

from loguru import logger
from sqlalchemy import select
from sqlalchemy.orm import Session

from jobwatch.config import DATA_DIR
from jobwatch.db.models import Company, Source

COMPANIES_FILE = DATA_DIR / "companies.json"
SOURCES_FILE = DATA_DIR / "sources.json"


def load_seed_file(path: Path) -> list[dict]:
    if not path.exists():
        raise FileNotFoundError(
            f"Seed dosyası bulunamadı: {path}. data/companies.json, data/sources.json ve "
            "data/taxonomy.json proje kökündeki data/ klasöründe olmalı."
        )
    with path.open(encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, list):
        raise ValueError(f"{path.name} bir liste olmalı")
    return data


def _dump(value) -> str | None:
    if value is None:
        return None
    return json.dumps(value, ensure_ascii=False)


def seed_companies(session: Session, path: Path = COMPANIES_FILE) -> tuple[int, int]:
    rows = load_seed_file(path)
    created = updated = 0
    for row in rows:
        canonical = row["canonical_name"]
        company = session.scalar(select(Company).where(Company.canonical_name == canonical))
        if company is None:
            company = Company(canonical_name=canonical)
            company.is_watch_only = bool(row.get("is_watch_only", False))
            company.notes = row.get("notes")
            session.add(company)
            created += 1
        else:
            updated += 1
        company.name = row.get("name") or canonical
        company.group_name = row.get("group")
        company.category = row.get("category") or "other"
        company.career_url = row.get("career_url")
        company.platform = row.get("platform")
        company.linkedin_url = row.get("linkedin_url")
        company.kariyernet_profile_url = row.get("kariyernet_profile_url")
    session.flush()

    by_canonical = {c.canonical_name: c for c in session.scalars(select(Company))}
    for row in rows:
        company = by_canonical[row["canonical_name"]]
        parent = row.get("parent_canonical_name")
        if parent and parent in by_canonical:
            company.parent_company_id = by_canonical[parent].id
        else:
            if parent:
                logger.warning("companies.json: {} için üst şirket yok: {}", company.name, parent)
            company.parent_company_id = None
    session.commit()
    return created, updated


# Bölüm 9: ATS/JSON API N=2, HTML liste N=3, Jooble ve LinkedIn guest N=6 (Kariyer.net sayaç kullanmaz).
MISS_THRESHOLD_BY_KIND = {"JsonApi": 2, "EmbeddedJson": 2, "ServerHtml": 3, "JsonLd": 3, "SfSitemap": 3, "Rss": 3,
                          "Playwright": 3, "Aggregator": 6}


def seed_sources(session: Session, path: Path = SOURCES_FILE) -> tuple[int, int]:
    rows = load_seed_file(path)
    by_canonical = {c.canonical_name: c for c in session.scalars(select(Company))}
    created = updated = 0
    for row in rows:
        key = row["key"]
        canonical = row.get("company_canonical_name")
        company = by_canonical.get(canonical) if canonical else None
        if canonical and company is None:
            logger.warning("sources.json: {} için şirket bulunamadı, atlandı: {}", key, canonical)
            continue
        source = session.scalar(select(Source).where(Source.key == key))
        if source is None:
            source = Source(key=key)
            session.add(source)
            created += 1
        else:
            updated += 1
        source.company_id = company.id if company else None
        source.kind = row.get("kind") or "JsonApi"
        source.connector_type = row.get("connector_type") or "null"
        source.base_url = row.get("base_url")
        source.config_json = _dump(row.get("config") or {})
        source.schema_expectation_json = _dump(row.get("schema_expectation") or {})
        source.rate_limit_per_sec = float(row.get("rate_limit_per_sec") or 1.0)
        priority = row.get("priority")
        source.priority = int(priority) if priority is not None else 1
        source.confidence = row.get("confidence")
        source.is_active = bool(row.get("is_active", True))
        source.notes = row.get("notes")
        source.miss_threshold_n = int(row.get("miss_threshold_n") or MISS_THRESHOLD_BY_KIND.get(source.kind, 2))
    session.commit()
    return created, updated


def seed_all(session: Session) -> None:
    c_new, c_upd = seed_companies(session)
    s_new, s_upd = seed_sources(session)
    logger.info(
        "Seed: company {} yeni / {} güncel; source {} yeni / {} güncel", c_new, c_upd, s_new, s_upd
    )
