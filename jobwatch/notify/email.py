"""Sabah özeti e-postası (stdlib smtplib + email). Ayarlar boşsa loglar ve geçer."""

import re
import smtplib
from email.message import EmailMessage

from loguru import logger

from jobwatch.config import Settings, get_settings


def send_summary(subject: str, html: str, settings: Settings | None = None) -> bool:
    s = settings or get_settings()
    if not (s.smtp_host and s.mail_to):
        logger.info("SMTP ayarı boş (SMTP_HOST/MAIL_TO), e-posta atlandı: {}", subject)
        return False
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = s.smtp_user or s.mail_to
    msg["To"] = s.mail_to
    msg.set_content(re.sub(r"<[^>]+>", " ", html))
    msg.add_alternative(html, subtype="html")
    try:
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=30) as smtp:
            smtp.starttls()
            if s.smtp_user:
                smtp.login(s.smtp_user, s.smtp_password)
            smtp.send_message(msg)
    except (smtplib.SMTPException, OSError) as exc:
        logger.error("E-posta gönderilemedi: {}", exc)
        return False
    logger.info("E-posta gönderildi: {}", subject)
    return True
