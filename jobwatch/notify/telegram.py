"""Telegram Bot API sendMessage (Bölüm 11, Faz 3): ayrı bot süreci yok, httpx ile POST. Ayarlar boşsa loglar ve geçer.
Tur sonunda yeni çekirdek ilanlar (güven >= accept) anlık mesaj olarak gider; kuyruk 1 mesaj/sn, 429'da retry_after."""

import asyncio
import ssl
from datetime import timedelta
from html import escape

import httpx
from loguru import logger
from sqlalchemy import select
from sqlalchemy.orm import Session

from jobwatch.config import Settings, get_settings
from jobwatch.core.clock import now
from jobwatch.db.models import Classification, JobChange, JobPosting

MAX_INSTANT_PER_TOUR = 30


def configured(settings: Settings | None = None) -> bool:
    s = settings or get_settings()
    return bool(s.telegram_bot_token and s.telegram_chat_id)


async def send_message(text: str, settings: Settings | None = None, parse_mode: str = "HTML") -> bool:
    s = settings or get_settings()
    if not configured(s):
        logger.info("Telegram ayarı boş, mesaj atlandı")
        return False
    url = f"https://api.telegram.org/bot{s.telegram_bot_token}/sendMessage"
    payload = {
        "chat_id": s.telegram_chat_id,
        "text": text,
        "parse_mode": parse_mode,
        "disable_web_page_preview": True,
    }
    async with httpx.AsyncClient(timeout=30, verify=ssl.create_default_context()) as client:
        for _ in range(3):
            try:
                response = await client.post(url, json=payload)
            except httpx.HTTPError as exc:
                logger.error("Telegram bağlantı hatası: {}", exc)
                return False
            if response.status_code == 429:
                retry_after = response.json().get("parameters", {}).get("retry_after", 1)
                logger.warning("Telegram 429, {} sn bekleniyor", retry_after)
                await asyncio.sleep(float(retry_after))
                continue
            if response.is_success:
                return True
            logger.error("Telegram hata {}: {}", response.status_code, response.text[:200])
            return False
    return False


def send_message_sync(text: str) -> bool:
    return asyncio.run(send_message(text))


def job_text(posting: JobPosting, company: str, cls: Classification) -> str:
    bits = [escape(company or "?"), escape(posting.city or ""), escape(cls.category), escape(cls.seniority)]
    return (
        f"🆕 <b>{escape(posting.title)}</b>\n{' · '.join(b for b in bits if b)}\n"
        f"<a href=\"{escape(posting.url)}\">İlana git</a> · "
        f"<a href=\"http://localhost:8501/ilan?id={posting.id}\">Panel / yanlış sınıflandırma</a>"
    )


async def notify_new_core(session: Session, accept: float) -> int:
    """Bildirilmemiş 'created/reopened' değişikliklerinden çekirdek ve güveni yüksek olanlar; gönderilen sayı."""
    if not configured():
        return 0
    from jobwatch.db.models import Company

    rows = session.execute(
        select(JobChange, JobPosting, Classification)
        .join(JobPosting, JobPosting.id == JobChange.job_posting_id)
        .join(Classification, (Classification.job_posting_id == JobPosting.id) & Classification.is_current.is_(True))
        .where(
            JobChange.change_type.in_(["created", "reopened"]),
            JobChange.notified_at.is_(None),
            JobChange.occurred_at >= now() - timedelta(hours=24),
            Classification.is_software.is_(True),
            Classification.ring == "core",
            Classification.confidence >= accept,
            JobPosting.duplicate_candidate_of_id.is_(None),
            JobPosting.user_mark != "not_interested",
        )
        .order_by(JobChange.occurred_at)
        .limit(MAX_INSTANT_PER_TOUR)
    ).all()
    sent = 0
    for change, posting, cls in rows:
        company = session.get(Company, posting.company_id) if posting.company_id else None
        if not await send_message(job_text(posting, company.name if company else posting.company_name, cls)):
            break
        change.notified_at = now()
        sent += 1
        await asyncio.sleep(1)  # Telegram: sohbet başına ~1 mesaj/sn
    session.commit()
    return sent
