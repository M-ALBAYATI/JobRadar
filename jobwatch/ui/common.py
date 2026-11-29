import json
from datetime import datetime, timedelta

import streamlit as st
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from jobwatch.core.clock import now
from jobwatch.core.text import fold
from jobwatch.db.engine import get_engine
from jobwatch.db.models import Classification, CrawlRun, JobChange, JobPosting, TitleLabelCache
from jobwatch.pipeline.dedup import repost_counts

PAGES = {}
STALE_RUN_AFTER = timedelta(hours=3)
STATUS_LABEL = {"new": "yeni", "active": "aktif", "suspected": "şüpheli", "closed": "kaldırıldı"}
MARK_LABEL = {"none": "", "seen": "Gördüm", "applied": "Başvurdum", "not_interested": "İlgilenmiyorum"}
RING_LABEL = {"core": "Yazılım", "it_adjacent": "BT-yakın", "none": "Kapsam dışı"}
CATEGORY_LABEL = {
    "developer_general": "Yazılım geliştirici", "backend": "Backend", "frontend": "Frontend", "fullstack": "Full stack",
    "mobile": "Mobil", "devops_sre": "DevOps / SRE", "cloud": "Bulut", "data_engineer": "Veri mühendisi",
    "data_science_ml": "Veri bilimi / AI", "qa": "Test / QA", "architect_techlead": "Mimar / Teknik lider",
    "security": "Güvenlik", "dba": "Veritabanı", "sysadmin_network": "Sistem / Ağ", "product_technical": "Ürün",
    "agile": "Agile", "ba_it": "İş analisti", "erp_bi_rpa": "ERP / BI", "management": "Yönetim",
    "young_talent": "Genç yetenek", "other": "Diğer",
}
SENIORITY_LABEL = {"intern": "Stajyer", "junior": "Junior", "mid": "Mid", "senior": "Senior", "lead": "Lead",
                   "management": "Yönetici", "unknown": "Belirsiz"}
MONTHS = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]


def open_run(session: Session) -> CrawlRun | None:
    cutoff = now() - STALE_RUN_AFTER
    return session.scalar(
        select(CrawlRun)
        .where(CrawlRun.finished_at.is_(None), CrawlRun.started_at >= cutoff)
        .order_by(CrawlRun.id.desc())
    )


def long_date(moment: datetime, with_time: bool = True) -> str:
    text = f"{moment.day} {MONTHS[moment.month - 1]} {moment.year}"
    if with_time and (moment.hour or moment.minute):
        text += f", {moment:%H:%M}"
    return text


def ago(moment: datetime) -> str:
    days = (now().date() - moment.date()).days
    if days <= 0:
        if not (moment.hour or moment.minute):
            return "bugün"
        minutes = int((now() - moment).total_seconds() // 60)
        return f"{max(minutes, 1)} dk önce" if minutes < 60 else f"{minutes // 60} saat önce"
    if days == 1:
        return "dün"
    if days < 14:
        return f"{days} gün önce"
    if days < 60:
        return f"{days // 7} hafta önce"
    return f"{days // 30} ay önce"


def icon(name: str) -> str:
    return f"<span class='jw-i'>{name}</span>"


def repost_info(session: Session) -> dict[int, tuple[int, list[datetime]]]:
    rows = session.execute(select(
        JobPosting.id, JobPosting.company_id, JobPosting.company_name, JobPosting.title_norm, JobPosting.city_norm,
        JobPosting.posted_at, JobPosting.first_seen_at, JobPosting.duplicate_candidate_of_id,
    )).all()
    keys = {r.id: f"{r.company_id or fold(r.company_name or '')}|{r.title_norm}|{r.city_norm or ''}" for r in rows}
    items = [(r.id, keys.get(r.duplicate_candidate_of_id, keys[r.id]), r.posted_at or r.first_seen_at) for r in rows]
    reopened = dict(session.execute(
        select(JobChange.job_posting_id, func.count())
        .where(JobChange.change_type == "reopened").group_by(JobChange.job_posting_id)
    ).all())
    return repost_counts(items, reopened)


def set_mark(posting_ids: list[int], mark: str) -> None:
    with Session(get_engine()) as session:
        for posting in session.scalars(select(JobPosting).where(JobPosting.id.in_(posting_ids))):
            posting.user_mark = mark
            posting.is_seen_by_user = mark != "none" or posting.is_seen_by_user
        session.commit()


def page_head(title: str, subtitle: str) -> None:
    st.html(f"<div class='jw-head'><div class='jw-h1'>{title}</div><div class='jw-sub'>{subtitle}</div></div>")


def stat_tiles(items: list[tuple[str, int, str]]) -> None:
    tiles = "".join(f"<div class='jw-stat {tone}'><div class='n'>{value}</div><div class='l'>{label}</div></div>"
                    for label, value, tone in items)
    st.html(f"<div class='jw-stats'>{tiles}</div>")


def save_manual_label(posting_id: int, is_software: bool, ring: str, category: str, seniority: str) -> None:
    current = now()
    with Session(get_engine()) as session:
        posting = session.get(JobPosting, posting_id)
        for old in session.scalars(select(Classification).where(
            Classification.job_posting_id == posting_id, Classification.is_current.is_(True)
        )):
            old.is_current = False
            old.review_status = "done"
        label = {
            "is_software": is_software, "ring": ring if is_software else "none",
            "category": category if is_software else "other", "seniority": seniority, "method": "manual",
            "score": 0.0, "confidence": 1.0, "matched_keywords": ["manual"],
        }
        session.add(Classification(
            job_posting_id=posting_id, is_software=is_software, ring=label["ring"], category=label["category"],
            seniority=seniority, method="manual", score=0.0, confidence=1.0,
            matched_keywords_json='["manual"]', review_status="done", is_current=True, created_at=current,
        ))
        # Aynı başlık sonraki turlarda bu elle verilen etiketi alır.
        cache = session.get(TitleLabelCache, posting.title_norm)
        if cache is None:
            cache = TitleLabelCache(title_norm=posting.title_norm, hit_count=0, manual_count=0)
            session.add(cache)
        cache.classification_json = json.dumps(label, ensure_ascii=False)
        cache.method = "manual"
        cache.manual_count = (cache.manual_count or 0) + 1
        cache.updated_at = current
        session.commit()
