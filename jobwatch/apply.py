"""Başvuru asistanı. Profil, CV ve başvuru paketleri data/ altında yereldir (.gitignore); kişisel bilgiler yalnız
taslak için Claude'a ve başvurulan şirketin kendi formuna gider."""

import base64
import json
import shutil
import subprocess
from urllib.parse import urlparse

from sqlalchemy.orm import Session

from jobwatch.config import DATA_DIR
from jobwatch.core.clock import now
from jobwatch.db.models import JobPosting

PROFILE_PATH = DATA_DIR / "profile.json"
CV_DIR = DATA_DIR / "cv"
APPLY_DIR = DATA_DIR / "applications"
ACCOUNTS_PATH = DATA_DIR / "portal_accounts.json"
BROWSER_PROFILE_DIR = DATA_DIR / "browser-profile"
PROFILE_FIELDS = {
    "first_name": "Ad", "last_name": "Soyad", "email": "E-posta", "phone": "Telefon", "city": "Şehir",
    "linkedin": "LinkedIn", "github": "GitHub", "website": "Portföy / web sitesi", "salary": "Maaş beklentisi",
    "experience": "Deneyim özeti", "education": "Eğitim özeti", "intro": "Kısa tanıtım", "cv_file": "CV (TR)",
    "cv_file_en": "CV (EN)",
}
STATUSES = ["draft", "approved", "filled", "submitted"]
PORTALS = {
    "linkedin.": "LinkedIn", "myworkdayjobs.": "Workday", "workday.": "Workday", "successfactors.": "SuccessFactors",
    "sapsf.": "SuccessFactors", "hrpeak.": "HRPeak", "lever.co": "Lever", "oraclecloud.": "Oracle HCM",
    "icims.": "iCIMS", "kariyer.net": "Kariyer.net", "secretcv.": "Secretcv", "phenom": "Phenom",
}
MODEL = "claude-opus-5-5"
DESCRIPTION_CHARS = 8000
CLI_TIMEOUT = 300

SYSTEM = """Bir yazılımcının iş başvurusu için taslak hazırlıyorsun. Kullanıcı taslağı okuyup düzenleyecek, sonra
başvuracak.

Yalnız profilde ve CV'de yazanları kullan: deneyim, proje, sertifika, rakam ya da teknoloji uydurma. Gereken bir bilgi
profilde yoksa köşeli parantezle yer bırak, ör. [ihbar süresi]. İlanın istediği ama profilde olmayan bir teknolojiyi
biliyormuş gibi yazma; varsa yakın deneyimi dürüstçe öne çıkar.

- cover_letter_tr: Türkçe ön yazı, 150-220 kelime. İlanın istediği işlerle kullanıcının deneyimini somut olarak
  eşleştir; resmi ama sıcak bir dil; "Sayın İşe Alım Ekibi," ile başla, kullanıcının adıyla bitir.
- cover_letter_en: aynı ön yazının doğal İngilizcesi (çeviri kokmasın).
- answers: başvuru formlarında sık çıkan 5-8 soru ve bu ilana göre cevap taslağı: kendinizi kısaca tanıtın, neden bu
  pozisyon ve şirket, en güçlü teknik deneyiminiz, ilanın öne çıkan gereksinimi, maaş beklentisi (profilde varsa),
  ne zaman başlayabilirsiniz, çalışma şekli tercihi. Cevaplar 1-4 cümle; ilan İngilizceyse soru ve cevap İngilizce."""

SUMMARY_SYSTEM = """Bir yazılımcı için iş ilanını özetliyorsun. Yalnız onu ilgilendiren kısımları Türkçe, kısa ve
madde madde yaz; şirket tanıtımını, kültür ve pazarlama cümlelerini at. İlanda olmayan bilgiyi uydurma, olmayan
satırı hiç yazma. Yalnız şu Markdown biçimini döndür, başına ya da sonuna başka bir şey ekleme:

- **Pozisyon:** rol ve ekip, ne iş yapılacağı (1-2 cümle)
- **Deneyim:** istenen yıl ve seviye
- **Teknolojiler:**
  - ✅ kullanıcının bildiği ya da profilinde geçen teknoloji / beceri
  - ❌ kullanıcıda olmayan teknoloji / beceri
- **Çalışma şekli:** uzaktan / hibrit / ofis · şehir
- **Yan haklar:** yalnız somut olanlar (ücret, prim, sigorta, yemek, eğitim bütçesi vb.)

Teknolojilerde önce zorunluları, sonra "tercih sebebi" olanları "(tercih)" notuyla yaz."""


DRAFT_SCHEMA = {
    "type": "object",
    "properties": {
        "cover_letter_tr": {"type": "string"},
        "cover_letter_en": {"type": "string"},
        "answers": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"question": {"type": "string"}, "answer": {"type": "string"}},
                "required": ["question", "answer"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["cover_letter_tr", "cover_letter_en", "answers"],
    "additionalProperties": False,
}


def load_profile() -> dict:
    try:
        return json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_profile(profile: dict) -> None:
    PROFILE_PATH.write_text(json.dumps(profile, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def save_cv(name: str, data: bytes, old: str = "") -> str:
    CV_DIR.mkdir(parents=True, exist_ok=True)
    if old and old != name:
        (CV_DIR / old).unlink(missing_ok=True)
    (CV_DIR / name).write_bytes(data)
    return name


def load_accounts() -> dict:
    try:
        return json.loads(ACCOUNTS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_account(url: str, status: str, email: str = "", logged_in: bool = False) -> dict:
    """Portal hesabının yalnız var/yok bilgisini, e-postasını ve son giriş zamanını tutar; şifre hiç tutulmaz."""
    if status not in ("var", "yok"):
        raise ValueError(f"Geçersiz hesap durumu: {status} (var | yok)")
    host = urlparse(url).netloc.lower() or url.lower()
    accounts = load_accounts()
    account = accounts.get(host, {})
    account["status"] = status
    if email:
        account["email"] = email
    if logged_in:
        account["last_login"] = now().isoformat(timespec="seconds")
    accounts[host] = account
    ACCOUNTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    ACCOUNTS_PATH.write_text(json.dumps(accounts, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return account


def portal_of(url: str | None) -> str:
    host = urlparse(url or "").netloc.lower()
    return next((name for key, name in PORTALS.items() if key in host), host.removeprefix("www.") or "-")


def load_application(posting_id: int) -> dict | None:
    try:
        return json.loads((APPLY_DIR / f"{posting_id}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def save_application(application: dict) -> None:
    APPLY_DIR.mkdir(parents=True, exist_ok=True)
    application["updated_at"] = now().isoformat(timespec="seconds")
    (APPLY_DIR / f"{application['posting_id']}.json").write_text(
        json.dumps(application, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def set_status(session: Session, posting_id: int, status: str, note: str = "") -> dict:
    if status not in STATUSES:
        raise ValueError(f"durum {', '.join(STATUSES)} olmalı")
    application = load_application(posting_id)
    if application is None:
        raise ValueError(f"#{posting_id} için başvuru paketi yok; önce panelde taslak hazırlayın")
    application["status"] = status
    application[f"{status}_at"] = now().isoformat(timespec="seconds")
    if note:
        application["note"] = note
    save_application(application)
    if status == "submitted":
        posting = session.get(JobPosting, posting_id)
        if posting is not None:
            posting.user_mark = "applied"
            posting.is_seen_by_user = True
            session.commit()
    return application


def draft_text(title: str, company: str, description: str, profile: dict, known: list[str]) -> str:
    fields = {label: profile.get(key) for key, label in PROFILE_FIELDS.items()
              if not key.startswith("cv_file") and profile.get(key)}
    return (
        f"Profil:\n{json.dumps(fields, ensure_ascii=False, indent=2)}\n"
        f"Bildiği teknolojiler: {', '.join(known) or '-'}\n\n"
        f"Şirket: {company}\nİlan başlığı: {title}\n\nİlan metni:\n{(description or '(yok)')[:DESCRIPTION_CHARS]}"
    )


def cv_path(profile: dict):
    name = profile.get("cv_file") or profile.get("cv_file_en")
    cv = CV_DIR / name if name else None
    return cv if cv is not None and cv.is_file() else None


def draft_with_claude_code(title: str, company: str, description: str, profile: dict, known: list[str]) -> dict:
    """ANTHROPIC_API_KEY yoksa taslağı yerel Claude Code'a (claude -p) yazdırır; MCP kapalı, yalnız CV için Read açık."""
    exe = shutil.which("claude")
    if exe is None:
        raise ValueError("claude komutu bulunamadı: Claude Code kurulu değil ya da PATH'te yok")
    text = draft_text(title, company, description, profile, known)
    cv = cv_path(profile)
    if cv is not None:
        text = f"Kullanıcının CV'si bu klasördeki {cv.name} dosyası; Read aracıyla oku.\n\n{text}"
    result = subprocess.run(
        [exe, "-p", "--output-format", "json", "--model", MODEL, "--effort", "medium", "--system-prompt", SYSTEM,
         "--json-schema", json.dumps(DRAFT_SCHEMA), "--tools", "Read" if cv else "", "--strict-mcp-config",
         "--no-session-persistence"],
        check=False, input=text, capture_output=True, text=True, encoding="utf-8", timeout=CLI_TIMEOUT,
        cwd=CV_DIR if cv else DATA_DIR, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    try:
        output = json.loads(result.stdout)
    except ValueError:
        raise ValueError(f"claude -p yanıtı okunamadı: {(result.stderr or result.stdout)[:300]}") from None
    if output.get("is_error") or not output.get("structured_output"):
        raise ValueError(f"claude -p taslak vermedi: {str(output.get('result'))[:300]}")
    return output["structured_output"]


def draft_application(client, title: str, company: str, description: str, profile: dict, known: list[str]) -> dict:
    content = [{"type": "text", "text": draft_text(title, company, description, profile, known)}]
    cv = cv_path(profile)
    if cv is not None:
        content.insert(0, {
            "type": "document", "title": "CV",
            "source": {"type": "base64", "media_type": "application/pdf",
                       "data": base64.standard_b64encode(cv.read_bytes()).decode()},
        })
    response = client.beta.messages.create(
        model=MODEL,
        max_tokens=16000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        system=SYSTEM,
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": DRAFT_SCHEMA}},
        messages=[{"role": "user", "content": content}],
    )
    if response.stop_reason == "refusal":
        raise ValueError("Claude taslağı yazmayı reddetti")
    text = next((b.text for b in response.content if b.type == "text"), None)
    if text is None:
        raise ValueError(f"metin yanıtı yok (stop_reason={response.stop_reason})")
    return json.loads(text)


def summary_text(title: str, company: str, description: str, profile: dict, known: list[str]) -> str:
    return (
        f"Kullanıcının deneyimi: {profile.get('experience') or '-'}\n"
        f"Kısa tanıtımı: {profile.get('intro') or '-'}\n"
        f"Bildiği teknolojiler: {', '.join(known) or '-'}\n\n"
        f"Şirket: {company}\nİlan başlığı: {title}\n\nİlan metni:\n{description[:DESCRIPTION_CHARS]}"
    )


def summarize_with_claude_code(title: str, company: str, description: str, profile: dict, known: list[str]) -> str:
    exe = shutil.which("claude")
    if exe is None:
        raise ValueError("claude komutu bulunamadı: Claude Code kurulu değil ya da PATH'te yok")
    result = subprocess.run(
        [exe, "-p", "--output-format", "json", "--model", MODEL, "--effort", "low", "--system-prompt", SUMMARY_SYSTEM,
         "--tools", "", "--strict-mcp-config", "--no-session-persistence"],
        check=False, input=summary_text(title, company, description, profile, known), capture_output=True,
        text=True, encoding="utf-8", timeout=CLI_TIMEOUT, cwd=DATA_DIR,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    try:
        output = json.loads(result.stdout)
    except ValueError:
        raise ValueError(f"claude -p yanıtı okunamadı: {(result.stderr or result.stdout)[:300]}") from None
    summary = str(output.get("result") or "").strip()
    if output.get("is_error") or not summary:
        raise ValueError(f"claude -p özet vermedi: {summary[:300]}")
    return summary


def summarize_posting(client, title: str, company: str, description: str, profile: dict, known: list[str]) -> str:
    text = summary_text(title, company, description, profile, known)
    response = client.beta.messages.create(
        model=MODEL,
        max_tokens=4000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        system=SUMMARY_SYSTEM,
        output_config={"effort": "low"},
        messages=[{"role": "user", "content": text}],
    )
    if response.stop_reason == "refusal":
        raise ValueError("Claude özeti reddetti")
    summary = next((b.text for b in response.content if b.type == "text"), "").strip()
    if not summary:
        raise ValueError(f"metin yanıtı yok (stop_reason={response.stop_reason})")
    return summary
