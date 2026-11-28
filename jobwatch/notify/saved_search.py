"""Kaydedilmiş aramalar (Bölüm 11, Faz 3): filtre -> kanal (e-posta / Telegram) + sıklık (günlük / haftalık).
Sabah özeti görevinde (`jobwatch digest --send`) zamanı gelenler gönderilir; kurulumla 4 varsayılan arama gelir."""

import asyncio
import json
from datetime import timedelta
from html import escape

from loguru import logger
from sqlalchemy import select
from sqlalchemy.orm import Session

from jobwatch.core.clock import now
from jobwatch.db.fts import search as fts_search
from jobwatch.db.models import Classification, Company, JobChange, JobPosting, SavedSearch
from jobwatch.pipeline.profile import fits_fullstack

DEFAULTS = [
    {"name": ".NET backend, İstanbul/uzaktan, senior+", "filter": {
        "tech": ".NET", "categories": ["backend", "fullstack", "developer_general", "architect_techlead"],
        "cities": ["istanbul", "remote"], "seniority": ["senior", "lead", "management"]}},
    {"name": "Full stack (back/front/db)", "filter": {"profile": "fullstack"}},
    {"name": "Tüm çekirdek yazılım ilanları", "filter": {"rings": ["core"]}},
    {"name": "DevOps/Bulut", "filter": {"categories": ["devops_sre", "cloud"]}},
    {"name": "Genç yetenek programları", "filter": {"categories": ["young_talent"]}},
]
DUE_AFTER = {"daily": timedelta(hours=20), "weekly": timedelta(days=6, hours=12)}
WINDOW = {"daily": timedelta(days=1), "weekly": timedelta(days=7)}


def seed_defaults(session: Session) -> int:
    if session.scalar(select(SavedSearch.id).limit(1)) is not None:
        return 0
    for item in DEFAULTS:
        session.add(SavedSearch(name=item["name"], filter_json=json.dumps(item["filter"], ensure_ascii=False),
                                channel="email", frequency="daily", is_default=True))
    session.commit()
    return len(DEFAULTS)


def matches(posting: JobPosting, cls: Classification | None, company_name: str | None, f: dict) -> bool:
    if cls is None or not cls.is_software:
        return False
    if f.get("rings") and cls.ring not in f["rings"]:
        return False
    if f.get("categories") and cls.category not in f["categories"]:
        return False
    if f.get("seniority") and cls.seniority not in f["seniority"]:
        return False
    if f.get("companies") and company_name not in f["companies"]:
        return False
    if f.get("cities"):
        remote_ok = "remote" in f["cities"] and posting.workplace_type == "remote"
        if posting.city_norm not in f["cities"] and not remote_ok:
            return False
    if f.get("remote_only") and posting.workplace_type not in ("remote", "hybrid"):
        return False
    if f.get("tech") and f["tech"].lower() not in (posting.tech_tags_json or "").lower():
        return False
    if f.get("profile") == "fullstack" and not fits_fullstack(cls, posting.tech_tags_json):
        return False
    return not (f.get("min_confidence") and cls.confidence < f["min_confidence"])


def find_matches(session: Session, search: SavedSearch, since) -> list[tuple[JobPosting, str | None, Classification]]:
    f = json.loads(search.filter_json or "{}")
    changed = select(JobChange.job_posting_id).where(
        JobChange.occurred_at >= since, JobChange.change_type.in_(["created", "reopened"])
    )
    rows = session.execute(
        select(JobPosting, Company.name, Classification)
        .join(Company, JobPosting.company_id == Company.id, isouter=True)
        .join(Classification, (Classification.job_posting_id == JobPosting.id) & Classification.is_current.is_(True),
              isouter=True)
        .where(JobPosting.id.in_(changed), JobPosting.status != "closed", JobPosting.user_mark != "not_interested")
        .order_by(JobPosting.first_seen_at.desc())
    ).all()
    allowed = None
    if f.get("query"):
        allowed = set(fts_search(session.get_bind(), f["query"], limit=1000))
    return [
        (p, name or p.company_name, c) for p, name, c in rows
        if (allowed is None or p.id in allowed) and matches(p, c, name or p.company_name, f)
    ]


def render_html(search: SavedSearch, items) -> str:
    lis = "".join(
        f'<li><a href="{escape(p.url)}">{escape(p.title)}</a><br>'
        f'<span style="color:#666;font-size:13px">{escape(company or "?")} · {escape(p.city or "")} · '
        f"{escape(c.category)} / {escape(c.seniority)}</span></li>"
        for p, company, c in items
    )
    return (f"<div style='font-family:Segoe UI,Arial,sans-serif;max-width:720px'><h3>{escape(search.name)} "
            f"({len(items)})</h3><ul>{lis}</ul></div>")


def render_telegram(search: SavedSearch, items) -> str:
    lines = [f"🔎 <b>{escape(search.name)}</b> ({len(items)})"]
    lines += [f"• <a href=\"{escape(p.url)}\">{escape(p.title)}</a> — {escape(company or '?')}" for p, company, _ in items[:20]]
    return "\n".join(lines)


def send(search: SavedSearch, items) -> bool:
    if search.channel == "telegram":
        from jobwatch.notify.telegram import send_message

        return asyncio.run(send_message(render_telegram(search, items)))
    from jobwatch.notify.email import send_summary

    return send_summary(f"JobWatch arama: {search.name} ({len(items)})", render_html(search, items))


def run_due(session: Session, force: bool = False) -> list[tuple[str, int, bool]]:
    """Zamanı gelen aramaları gönderir; (ad, ilan sayısı, gönderildi mi). Eşleşme yoksa mesaj gitmez."""
    current = now()
    results = []
    for search in session.scalars(select(SavedSearch).order_by(SavedSearch.id)):
        due_after = DUE_AFTER.get(search.frequency, DUE_AFTER["daily"])
        if not force and search.last_run_at is not None and current - search.last_run_at < due_after:
            continue
        since = search.last_run_at or current - WINDOW.get(search.frequency, WINDOW["daily"])
        items = find_matches(session, search, since)
        sent = send(search, items) if items else False
        search.last_run_at = current
        results.append((search.name, len(items), sent))
        logger.info("Kaydedilmiş arama '{}': {} ilan, gönderildi={}", search.name, len(items), sent)
    session.commit()
    return results
