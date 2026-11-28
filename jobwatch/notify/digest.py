"""Sabah özeti (Bölüm 11): son 24 saatin yeni / emin değilim / güncellenen / kaldırılan ilanları + operasyon."""

from datetime import timedelta
from html import escape

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from jobwatch.config import PROJECT_ROOT
from jobwatch.core.clock import now
from jobwatch.db.models import (
    Classification,
    Company,
    CrawlError,
    CrawlRun,
    JobChange,
    JobPosting,
    Source,
)

RING_LABEL = {"core": "Yazılım", "it_adjacent": "BT-yakın"}
WORKPLACE_LABEL = {"remote": "Uzaktan", "hybrid": "Hibrit", "onsite": "Ofis"}


def _rows(session: Session, change_types: list[str], since):
    ids = select(JobChange.job_posting_id).where(
        JobChange.occurred_at >= since, JobChange.change_type.in_(change_types)
    )
    stmt = (
        select(JobPosting, Company.name, Classification)
        .join(Company, JobPosting.company_id == Company.id, isouter=True)
        .join(
            Classification,
            (Classification.job_posting_id == JobPosting.id) & Classification.is_current.is_(True),
            isouter=True,
        )
        .where(JobPosting.id.in_(ids))
        .order_by(Company.name, JobPosting.title)
    )
    return list(session.execute(stmt))


def _item(posting: JobPosting, company: str | None, cls: Classification | None) -> str:
    bits = [escape(company or posting.company_name or "?"), escape(posting.city or "")]
    if posting.workplace_type in WORKPLACE_LABEL:
        bits.append(WORKPLACE_LABEL[posting.workplace_type])
    if cls is not None:
        bits.append(f"{RING_LABEL.get(cls.ring, cls.ring)} / {escape(cls.category)} / {escape(cls.seniority)}")
    meta = " · ".join(b for b in bits if b)
    return (
        f'<li><a href="{escape(posting.url)}">{escape(posting.title)}</a>'
        f'<br><span style="color:#666;font-size:13px">{meta}</span></li>'
    )


def _section(title: str, items: list[str], empty: str = "Yok.") -> str:
    body = "<ul>" + "".join(items) + "</ul>" if items else f"<p style='color:#666'>{empty}</p>"
    return f"<h3>{escape(title)} ({len(items)})</h3>{body}"


def build_digest(session: Session, hours: int = 24, accept: float = 0.75, review: float = 0.5) -> tuple[str, str, int]:
    """(konu, html, yeni yazılım ilanı sayısı)."""
    since = now() - timedelta(hours=hours)
    new_rows = _rows(session, ["created", "reopened"], since)
    software = [r for r in new_rows if r[2] is not None and r[2].is_software]
    new_core = [r for r in software if r[2].ring == "core" and r[2].confidence >= accept]
    new_adjacent = [r for r in software if r[2].ring == "it_adjacent" and r[2].confidence >= accept]
    unsure = [r for r in software if review <= r[2].confidence < accept]
    updated = [r for r in _rows(session, ["updated"], since) if r[2] is not None and r[2].is_software]
    closed = [r for r in _rows(session, ["closed"], since) if r[2] is not None and r[2].is_software]

    last_run = session.scalar(select(CrawlRun).order_by(CrawlRun.id.desc()).limit(1))
    errors = session.execute(
        select(Source.key, func.count())
        .join(CrawlError, CrawlError.source_id == Source.id)
        .where(CrawlError.occurred_at >= since)
        .group_by(Source.key)
    ).all()
    open_circuits = session.scalars(select(Source.key).where(Source.circuit_state == "open")).all()
    ops = []
    if last_run is not None:
        ops.append(
            f"<li>Son tur #{last_run.id}: {escape(last_run.status)}, {last_run.fetched or 0} ilan tarandı, "
            f"{last_run.new_count or 0} yeni, {last_run.sources_failed or 0}/{last_run.sources_total or 0} kaynak hatalı</li>"
        )
    ops += [f"<li>{escape(k)}: {n} hata</li>" for k, n in errors]
    ops += [f"<li>{escape(k)}: devre açık (24 saat beklemede)</li>" for k in open_circuits]
    changed_pages = session.execute(
        select(Source.key, Source.base_url).where(Source.page_changed_at >= since)
    ).all()
    ops += [f'<li>Duyuru sayfası değişti: <a href="{escape(url or "")}">{escape(k)}</a></li>' for k, url in changed_pages]
    if now().weekday() == 0:
        week_ago = now() - timedelta(days=7)
        due = session.scalars(
            select(Company.name).where(
                Company.is_watch_only.is_(True),
                (Company.last_manual_check_at.is_(None)) | (Company.last_manual_check_at < week_ago),
            ).order_by(Company.name)
        ).all()
        if due:
            ops.append(
                f"<li>İzleme listesi haftalık kontrol ({len(due)}): {escape(', '.join(due))} — "
                "panel › Şirketler</li>"
            )

    html = (
        "<div style='font-family:Segoe UI,Arial,sans-serif;max-width:720px'>"
        f"<h2>JobWatch sabah özeti — {now():%d.%m.%Y}</h2>"
        + _section("Yeni yazılım ilanları", [_item(*r) for r in new_core])
        + _section("Yeni BT-yakın ilanlar", [_item(*r) for r in new_adjacent])
        + _section("Emin değilim (gözden geçir)", [_item(*r) for r in unsure])
        + _section("Güncellenen", [_item(*r) for r in updated])
        + _section("Kaldırılan", [_item(*r) for r in closed])
        + _section("Operasyon", ops, "Sorun yok.")
        + "<p style='color:#999;font-size:12px'>Panel: http://localhost:8501</p></div>"
    )
    subject = f"JobWatch: {len(new_core)} yeni yazılım ilanı" + (f", {len(unsure)} emin değilim" if unsure else "")
    return subject, html, len(new_core)


def save_digest(html: str) -> str:
    folder = PROJECT_ROOT / "reports"
    folder.mkdir(exist_ok=True)
    path = folder / f"ozet-{now():%Y%m%d}.html"
    path.write_text(f"<!doctype html><meta charset='utf-8'><title>JobWatch özeti</title>{html}", encoding="utf-8")
    return str(path)
