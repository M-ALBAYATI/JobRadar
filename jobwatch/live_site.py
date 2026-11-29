import json
import shutil
from datetime import timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from jobwatch.config import PROJECT_ROOT
from jobwatch.core.clock import now
from jobwatch.db.models import Classification, JobPosting, JobPostingSource, Source
from jobwatch.pipeline.profile import fits_fullstack, is_ai, stack_label
from jobwatch.ui.common import CATEGORY_LABEL, SENIORITY_LABEL
from jobwatch.ui.views.listings import (
    SECTOR_LABEL,
    SITE_LABEL,
    WORKPLACE_LABEL,
    city_label,
    list_options,
    posting_rows,
)

SITE_DIR = PROJECT_ROOT / "docs" / "ilanlar"
TEMPLATE = Path(__file__).parent / "live_site.html"


def build_listings(session: Session, include_boards: bool) -> list[dict]:
    opts = list_options(session)
    career_urls = {}
    for posting_id, key, url in session.execute(
        select(JobPostingSource.job_posting_id, Source.key, JobPostingSource.url)
        .join(Source, Source.id == JobPostingSource.source_id)
    ):
        if key.split(":")[0] not in SITE_LABEL:
            career_urls.setdefault(posting_id, url)
    rows = posting_rows(session, JobPosting.status.in_(["new", "active"]) & (Classification.ring == "core"))
    new_since = now() - timedelta(hours=24)
    listings = []
    for posting, company_name, cls in rows:
        if posting.id not in career_urls and not include_boards:
            continue
        sector = opts["sectors"].get(posting.company_id, "diger")
        posted = posting.posted_at or posting.first_seen_at
        listings.append({
            "title": posting.title,
            "company": company_name or posting.company_name or "",
            "domain": opts["domains"].get(posting.company_id),
            "sector": SECTOR_LABEL[sector] if sector != "diger" else "",
            "city": city_label(posting.city_norm or ""),
            "workplace": WORKPLACE_LABEL.get(posting.workplace_type, ""),
            "date": posted.date().isoformat(),
            "new": posting.first_seen_at >= new_since,
            "category": CATEGORY_LABEL.get(cls.category, cls.category),
            "seniority": SENIORITY_LABEL.get(cls.seniority, cls.seniority) if cls.seniority != "unknown" else "",
            "stack": stack_label(cls, posting.tech_tags_json),
            "tech": json.loads(posting.tech_tags_json or "[]"),
            "ai": is_ai(cls, posting.title_norm, posting.tech_tags_json),
            "fullstack": fits_fullstack(cls, posting.tech_tags_json),
            "url": career_urls.get(posting.id) or posting.url,
        })
    return sorted(listings, key=lambda item: item["date"], reverse=True)


def export_site(session: Session, out_dir: Path, include_boards: bool) -> int:
    listings = build_listings(session, include_boards)
    data = {"generated_at": now().isoformat(timespec="minutes"), "listings": listings}
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "listings.json").write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    shutil.copyfile(TEMPLATE, out_dir / "index.html")
    return len(listings)
