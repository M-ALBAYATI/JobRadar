import json
import re
import shutil
import statistics
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from jobwatch.apply import portal_of
from jobwatch.config import PROJECT_ROOT
from jobwatch.core.clock import now
from jobwatch.db.models import (
    Classification,
    Company,
    CrawlRun,
    JobPosting,
    JobPostingSource,
    Source,
    SourceHealthDaily,
)
from jobwatch.pipeline.classify import get_taxonomy
from jobwatch.pipeline.profile import fits_fullstack, is_ai, stack_label
from jobwatch.report import (
    company_report,
    distribution_report,
    lifetime_report,
    load_software,
    tech_report,
)
from jobwatch.ui.common import CATEGORY_LABEL, RING_LABEL, SENIORITY_LABEL
from jobwatch.ui.views.exams import (
    EXAM_STATUS,
    EXAMS_PATH,
    day_text,
    exam_card,
    exam_day,
    exam_status,
)
from jobwatch.ui.views.listings import (
    SECTOR_LABEL,
    SECTOR_OF_CATEGORY,
    SITE_LABEL,
    WORKPLACE_LABEL,
    city_label,
    list_options,
    posting_rows,
)

SITE_DIR = PROJECT_ROOT / "docs" / "ilanlar"
TEMPLATE = Path(__file__).parent / "live_site.html"
REPORT_DAYS = 90


def career_urls(session: Session) -> dict[int, str]:
    urls = {}
    for posting_id, key, url in session.execute(
        select(JobPostingSource.job_posting_id, Source.key, JobPostingSource.url)
        .join(Source, Source.id == JobPostingSource.source_id)
    ):
        if key.split(":")[0] not in SITE_LABEL:
            urls.setdefault(posting_id, url)
    return urls


def build_listings(session: Session, include_boards: bool) -> list[dict]:
    opts = list_options(session)
    urls = career_urls(session)
    rows = posting_rows(session, JobPosting.status.in_(["new", "active"]) & (Classification.ring == "core"))
    new_since = now() - timedelta(hours=24)
    listings = []
    for posting, company_name, cls in rows:
        if posting.id not in urls and not include_boards:
            continue
        sector = opts["sectors"].get(posting.company_id, "diger")
        posted = posting.posted_at or posting.first_seen_at
        url = urls.get(posting.id) or posting.url
        listings.append({
            "id": posting.id,
            "title": posting.title,
            "company": company_name or posting.company_name or "",
            "domain": opts["domains"].get(posting.company_id),
            "sector": SECTOR_LABEL[sector] if sector != "diger" else "",
            "city": city_label(posting.city_norm or ""),
            "workplace": WORKPLACE_LABEL.get(posting.workplace_type, ""),
            "date": posted.date().isoformat(),
            "posted": posting.posted_at is not None,
            "first_seen": posting.first_seen_at.isoformat(timespec="minutes"),
            "last_seen": posting.last_seen_at.isoformat(timespec="minutes"),
            "deadline": posting.valid_through.date().isoformat() if posting.valid_through else "",
            "new": posting.first_seen_at >= new_since,
            "category": CATEGORY_LABEL.get(cls.category, cls.category),
            "seniority": SENIORITY_LABEL.get(cls.seniority, cls.seniority) if cls.seniority != "unknown" else "",
            "stack": stack_label(cls, posting.tech_tags_json),
            "tech": json.loads(posting.tech_tags_json or "[]"),
            "ai": is_ai(cls, posting.title_norm, posting.tech_tags_json),
            "fullstack": fits_fullstack(cls, posting.tech_tags_json),
            "confidence": round(cls.confidence, 2),
            "method": cls.method,
            "portal": portal_of(url),
            "url": url,
        })
    return sorted(listings, key=lambda item: item["date"], reverse=True)


def exams_data() -> dict:
    data = json.loads(EXAMS_PATH.read_text(encoding="utf-8"))
    today = now().date()
    order = list(EXAM_STATUS)
    items = sorted(data["ilanlar"], key=lambda i: (order.index(exam_status(i, today)[0]),
                                                  exam_status(i, today)[2] or datetime.max.date()))
    counts = Counter(exam_status(i, today)[0] for i in items)
    return {
        "updated": day_text(exam_day(data["guncelleme"])),
        "note": data["not"],
        "open": counts["acik"] + counts["yakinda"],
        "running": counts["sinav"],
        "past": counts["bitti"],
        "cards": [exam_card(item, today) for item in items],
    }


def companies_data(session: Session) -> dict:
    weeks = 13
    start = now() - timedelta(weeks=weeks)
    companies = list(session.scalars(select(Company).order_by(Company.name)))
    by_id = {c.id: c for c in companies}
    rows = session.execute(
        select(JobPosting.company_id, JobPosting.status, JobPosting.first_seen_at, JobPosting.closed_at,
               Classification.is_software)
        .join(Classification,
              (Classification.job_posting_id == JobPosting.id) & Classification.is_current.is_(True), isouter=True)
        .where(JobPosting.company_id.is_not(None), JobPosting.scope == "watch")
    ).all()
    own_source = set(session.scalars(select(Source.company_id).where(Source.is_active.is_(True))))
    per_company: dict[int, list] = {}
    for r in rows:
        per_company.setdefault(r.company_id, []).append(r)
    table = []
    for c in companies:
        items = per_company.get(c.id, [])
        active = [r for r in items if r.status != "closed"]
        trend = [0] * weeks
        for r in items:
            if r.first_seen_at >= start:
                trend[min((r.first_seen_at - start).days // 7, weeks - 1)] += 1
        lifetimes = [(r.closed_at - r.first_seen_at).days for r in items if r.closed_at]
        parent = by_id.get(c.parent_company_id)
        category = parent.category if c.category == "teknoloji_istiraki" and parent else c.category
        short_name = re.sub(r"\s*\(.*?\)", "", c.name)
        table.append({
            "name": c.name,
            "glassdoor": f"https://www.glassdoor.com/Search/results.htm?keyword={quote(short_name)}",
            "istemulakat": f"https://www.google.com/search?q={quote(f'site:istemulakat.com {short_name} maaş')}",
            "sector": SECTOR_LABEL[SECTOR_OF_CATEGORY.get(category, "diger")],
            "active": len(active),
            "software": sum(1 for r in active if r.is_software),
            "trend": trend,
            "lifetime": statistics.median(lifetimes) if lifetimes else None,
            "own_source": c.id in own_source,
        })
    table.sort(key=lambda t: (-t["software"], -t["active"], t["name"]))
    watch = [{"name": c.name, "url": c.linkedin_url or c.career_url} for c in companies if c.is_watch_only]
    return {"table": table, "watch": watch}


def sources_data(session: Session) -> dict:
    week_ago = now().date() - timedelta(days=6)
    sources = [s for s in session.scalars(select(Source).order_by(Source.is_active.desc(), Source.priority, Source.key))
               if s.key.split(":")[0] not in SITE_LABEL]
    health = session.execute(
        select(SourceHealthDaily.source_id, func.sum(SourceHealthDaily.runs), func.sum(SourceHealthDaily.successes))
        .where(SourceHealthDaily.date >= week_ago).group_by(SourceHealthDaily.source_id)
    ).all()
    rate = {sid: (ok or 0) / runs if runs else None for sid, runs, ok in health}
    trend: dict[int, list[float]] = {}
    for sid, _, avg in session.execute(
        select(SourceHealthDaily.source_id, SourceHealthDaily.date, SourceHealthDaily.avg_items)
        .where(SourceHealthDaily.date >= week_ago).order_by(SourceHealthDaily.date)
    ):
        trend.setdefault(sid, []).append(avg or 0)
    table = [{
        "key": s.key,
        "active": s.is_active,
        "circuit": s.circuit_state,
        "failures": s.consecutive_failures,
        "last_success": s.last_success_at.isoformat(timespec="minutes") if s.last_success_at else "",
        "last_count": s.last_item_count,
        "median": s.baseline_item_count_median_7d,
        "rate": rate.get(s.id),
        "trend": trend.get(s.id, []),
        "kind": s.kind,
    } for s in sources]
    last_ok = session.scalar(select(CrawlRun).where(CrawlRun.status == "ok").order_by(CrawlRun.finished_at.desc()))
    runs = [{
        "id": r.id, "started": r.started_at.isoformat(timespec="minutes"), "seconds": round((r.duration_ms or 0) / 1000),
        "status": r.status, "trigger": r.trigger, "failed": r.sources_failed, "total": r.sources_total,
        "fetched": r.fetched, "new": r.new_count, "updated": r.updated_count, "closed": r.closed_count,
        "errors": r.error_count,
    } for r in session.scalars(select(CrawlRun).order_by(CrawlRun.id.desc()).limit(10))]
    tx = get_taxonomy()
    current = session.execute(
        select(Classification.method, Classification.is_software, Classification.confidence)
        .join(JobPosting, JobPosting.id == Classification.job_posting_id)
        .where(Classification.is_current.is_(True), JobPosting.status != "closed", JobPosting.scope == "watch")
    ).all()
    software = [c for c in current if c.is_software]
    unsure = [c for c in software if tx.review <= c.confidence < tx.accept]
    return {
        "table": table,
        "last_ok": {"id": last_ok.id, "finished": last_ok.finished_at.isoformat(timespec="minutes"),
                    "new": last_ok.new_count, "updated": last_ok.updated_count, "closed": last_ok.closed_count,
                    "errors": last_ok.error_count} if last_ok and last_ok.finished_at else None,
        "runs": runs,
        "model": {"open": len(current), "software": len(software),
                  "unsure": round(100 * len(unsure) / len(software)) if software else 0,
                  "methods": dict(Counter(c.method for c in current))},
    }


def reports_data(session: Session, ids: set[int] | None) -> dict:
    rows = [r for r in load_software(session) if ids is None or r[0].id in ids]
    return {
        "days": REPORT_DAYS,
        "companies": company_report(rows, REPORT_DAYS),
        "tech": tech_report(rows, REPORT_DAYS),
        "lifetime": lifetime_report(rows),
        "distribution": distribution_report(rows, REPORT_DAYS),
    }


def review_data(session: Session, ids: set[int] | None, urls: dict[int, str]) -> list[dict]:
    tx = get_taxonomy()
    rows = posting_rows(session, (Classification.review_status == "pending") & (Classification.confidence >= tx.review)
                        & (Classification.confidence < tx.accept) & (JobPosting.status != "closed"))
    return [{
        "id": posting.id,
        "title": posting.title,
        "company": company_name or posting.company_name or "",
        "city": posting.city or "",
        "url": urls.get(posting.id) or posting.url,
        "ring": RING_LABEL.get(cls.ring, cls.ring),
        "category": cls.category,
        "seniority": cls.seniority,
        "confidence": round(cls.confidence, 2),
        "method": cls.method,
        "keywords": json.loads(cls.matched_keywords_json or "[]"),
    } for posting, company_name, cls in rows if ids is None or posting.id in ids]


def export_site(session: Session, out_dir: Path, include_boards: bool) -> int:
    listings = build_listings(session, include_boards)
    urls = career_urls(session)
    ids = None if include_boards else set(urls)
    generated = now().isoformat(timespec="minutes")
    panel = {
        "generated_at": generated,
        "categories": CATEGORY_LABEL,
        "seniorities": SENIORITY_LABEL,
        "exams": exams_data(),
        "companies": companies_data(session),
        "sources": sources_data(session),
        "reports": reports_data(session, ids),
        "review": review_data(session, ids, urls),
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "listings.json").write_text(
        json.dumps({"generated_at": generated, "listings": listings}, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8")
    (out_dir / "panel.json").write_text(json.dumps(panel, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    shutil.copyfile(TEMPLATE, out_dir / "index.html")
    return len(listings)
