"""Teams Workflows (Bölüm 11, Faz 5, isteğe bağlı): Power Automate "Teams webhook isteği alındığında" akışının URL'sine
Adaptive Card POST edilir; Office 365 Connector kullanılmaz. TEAMS_WEBHOOK_URL boşsa hiçbir şey yapmaz.
Sabah özetiyle birlikte (digest --send) son 24 saatin yeni yazılım ilanları tek kart olarak gider."""

import ssl
from datetime import timedelta

import httpx
from loguru import logger
from sqlalchemy import select
from sqlalchemy.orm import Session

from jobwatch.config import get_settings
from jobwatch.core.clock import now
from jobwatch.db.models import Classification, Company, JobChange, JobPosting

MAX_ITEMS = 25


def configured() -> bool:
    return bool(get_settings().teams_webhook_url)


def new_core_rows(session: Session, accept: float, hours: int = 24) -> list[tuple]:
    since = now() - timedelta(hours=hours)
    ids = select(JobChange.job_posting_id).where(
        JobChange.occurred_at >= since, JobChange.change_type.in_(["created", "reopened"])
    )
    stmt = (
        select(JobPosting, Company.name, Classification)
        .join(Company, JobPosting.company_id == Company.id, isouter=True)
        .join(Classification,
              (Classification.job_posting_id == JobPosting.id) & Classification.is_current.is_(True))
        .where(
            JobPosting.id.in_(ids),
            Classification.is_software.is_(True),
            Classification.ring == "core",
            Classification.confidence >= accept,
            JobPosting.duplicate_candidate_of_id.is_(None),
        )
        .order_by(Company.name, JobPosting.title)
        .limit(MAX_ITEMS)
    )
    return list(session.execute(stmt))


def build_card(subject: str, rows: list[tuple]) -> dict:
    body = [{"type": "TextBlock", "text": subject, "weight": "Bolder", "size": "Medium", "wrap": True}]
    for posting, company, cls in rows:
        body.append({
            "type": "TextBlock",
            "wrap": True,
            "spacing": "Small",
            "text": f"[{posting.title}]({posting.url}) — {company or posting.company_name or '?'}"
                    f" · {posting.city or ''} · {cls.category} / {cls.seniority}",
        })
    if not rows:
        body.append({"type": "TextBlock", "text": "Yeni yazılım ilanı yok.", "isSubtle": True})
    body.append({"type": "TextBlock", "text": "Panel: http://localhost:8501", "isSubtle": True, "size": "Small"})
    card = {"$schema": "http://adaptivecards.io/schemas/adaptive-card.json", "type": "AdaptiveCard",
            "version": "1.4", "body": body}
    return {"type": "message",
            "attachments": [{"contentType": "application/vnd.microsoft.card.adaptive", "content": card}]}


def send_digest_card(session: Session, subject: str, accept: float) -> bool:
    url = get_settings().teams_webhook_url
    if not url:
        return False
    payload = build_card(subject, new_core_rows(session, accept))
    try:
        response = httpx.post(url, json=payload, timeout=30, verify=ssl.create_default_context())
    except httpx.HTTPError as exc:
        logger.error("Teams bağlantı hatası: {}", exc)
        return False
    if not response.is_success:
        logger.error("Teams hata {}: {}", response.status_code, response.text[:200])
        return False
    return True
