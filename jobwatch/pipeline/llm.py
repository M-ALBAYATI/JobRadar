"""Claude Haiku ikinci görüş (Bölüm 8, Faz 3): kural motorunun "emin değilim" bandındaki (review <= güven < accept)
ilanları tur sonunda Claude'a sorar. ANTHROPIC_API_KEY boşsa hiçbir şey yapmaz. Sonuç Classification(method="llm")
olarak yazılır ve aynı başlık bir daha geldiğinde API'ye gitmemek için TitleLabelCache'e konur."""

import json

from loguru import logger
from sqlalchemy import select
from sqlalchemy.orm import Session

from jobwatch.config import get_settings
from jobwatch.core.clock import now
from jobwatch.db.models import Classification, Company, JobPosting, TitleLabelCache
from jobwatch.pipeline.classify import Taxonomy, get_taxonomy

MODEL = "claude-haiku-5-5"
PROMPT_VERSION = "llm-v1-2026-11-28"
MAX_CALLS_PER_TOUR = 40
DESCRIPTION_CHARS = 3000
SENIORITY = ["intern", "junior", "mid", "senior", "lead", "management", "unknown"]

SYSTEM = """Türk banka ve sigorta şirketlerinin iş ilanlarını sınıflandırıyorsun. Kullanıcı yazılım geliştirme ve
BT işleriyle ilgilenen bir yazılımcı. Bir ilanın onun için ilgili olup olmadığına karar ver.

- is_software: ilanın asıl işi yazılım geliştirme, veri/ML mühendisliği, test, DevOps/SRE, bulut, güvenlik
  mühendisliği, veritabanı, sistem/ağ yönetimi, BT iş analizi, teknik ürün sahipliği gibi BT işi ise true.
  Satış, şube, çağrı merkezi, operasyon, hasar, aktüerya, iç denetim (BT denetimi hariç), pazarlama ilanları false.
  Açıklamada "takım", "analitik", "dijital" geçmesi tek başına BT işi yapmaz.
- ring: "core" doğrudan yazılım/veri/altyapı mühendisliği; "it_adjacent" BT iş analisti, sistem/ağ yöneticisi,
  BT denetimi, teknik ürün, çevik koçluk; is_software false ise "none".
- category: verilen listeden tek anahtar; is_software false ise "other".
- seniority: başlık ve açıklamaya göre kıdem.
- confidence: 0-1 arası kendi güvenin.
- reason: Türkçe, en fazla bir cümle."""


def output_schema(tx: Taxonomy) -> dict:
    categories = [c["key"] for c in tx.categories] + ["other"]
    return {
        "type": "object",
        "properties": {
            "is_software": {"type": "boolean"},
            "ring": {"type": "string", "enum": ["core", "it_adjacent", "none"]},
            "category": {"type": "string", "enum": categories},
            "seniority": {"type": "string", "enum": SENIORITY},
            "confidence": {"type": "number"},
            "reason": {"type": "string"},
        },
        "required": ["is_software", "ring", "category", "seniority", "confidence", "reason"],
        "additionalProperties": False,
    }


def ask_claude(client, tx: Taxonomy, title: str, company: str, description: str) -> tuple[dict, dict]:
    """(etiket, kullanım). Hata durumunda anthropic istisnası yukarı çıkar."""
    content = (
        f"Kategori anahtarları: {', '.join(c['key'] for c in tx.categories)}\n\n"
        f"Şirket: {company}\nBaşlık: {title}\n\nAçıklama:\n{(description or '(yok)')[:DESCRIPTION_CHARS]}"
    )
    response = client.messages.create(
        model=MODEL,
        max_tokens=2048,
        system=[{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": output_schema(tx)}},
        messages=[{"role": "user", "content": content}],
    )
    usage = {
        "input": response.usage.input_tokens,
        "output": response.usage.output_tokens,
        "cache_read": response.usage.cache_read_input_tokens or 0,
    }
    if response.stop_reason == "refusal":
        raise ValueError("Claude ilanı sınıflandırmayı reddetti")
    text = next((b.text for b in response.content if b.type == "text"), None)
    if text is None:
        raise ValueError(f"metin yanıtı yok (stop_reason={response.stop_reason})")
    return json.loads(text), usage


def review_uncertain(session: Session, limit: int = MAX_CALLS_PER_TOUR) -> int:
    """Emin değilim bandındaki kural etiketlerine Claude ikinci görüşü; işlenen ilan sayısı."""
    settings = get_settings()
    if not settings.anthropic_api_key:
        return 0
    import anthropic

    tx = get_taxonomy()
    rows = session.execute(
        select(Classification, JobPosting)
        .join(JobPosting, JobPosting.id == Classification.job_posting_id)
        .where(
            Classification.is_current.is_(True),
            Classification.method.in_(["rule", "cache"]),
            Classification.confidence >= tx.review,
            Classification.confidence < tx.accept,
            JobPosting.status != "closed",
        )
        .order_by(JobPosting.first_seen_at.desc())
        .limit(limit)
    ).all()
    if not rows:
        return 0
    client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
    done = 0
    totals = {"input": 0, "output": 0, "cache_read": 0}
    for old, posting in rows:
        company = session.get(Company, posting.company_id) if posting.company_id else None
        try:
            label, usage = ask_claude(
                client, tx, posting.title, company.name if company else (posting.company_name or ""),
                posting.description or "",
            )
        except anthropic.AuthenticationError:
            logger.error("Claude API anahtarı geçersiz; LLM ikinci görüşü atlandı")
            break
        except anthropic.RateLimitError:
            logger.warning("Claude API hız sınırı; kalan ilanlar sonraki tura kaldı")
            break
        except (anthropic.APIStatusError, anthropic.APIConnectionError, ValueError) as exc:
            logger.warning("LLM sınıflandırma başarısız #{}: {}", posting.id, exc)
            continue
        for key in totals:
            totals[key] += usage[key]
        store_llm_label(session, old, posting, label)
        done += 1
    session.commit()
    if done:
        logger.info("Claude ikinci görüş: {} ilan, token girdi {} (önbellek {}), çıktı {}",
                    done, totals["input"], totals["cache_read"], totals["output"])
    return done


def store_llm_label(session: Session, old: Classification, posting: JobPosting, label: dict) -> None:
    current = now()
    is_software = bool(label["is_software"])
    ring = label["ring"] if is_software else "none"
    category = label["category"] if is_software else "other"
    confidence = max(0.0, min(1.0, float(label["confidence"])))
    old.is_current = False
    old.review_status = "done" if confidence >= get_taxonomy().accept else old.review_status
    session.add(Classification(
        job_posting_id=posting.id, is_software=is_software, ring=ring, category=category,
        seniority=label["seniority"], method="llm", score=old.score, confidence=confidence,
        matched_keywords_json=json.dumps(
            json.loads(old.matched_keywords_json or "[]") + [f"llm:{label.get('reason', '')}"], ensure_ascii=False
        ),
        llm_prompt_version=PROMPT_VERSION,
        review_status="none" if confidence >= get_taxonomy().accept else "pending",
        is_current=True, created_at=current,
    ))
    cache = session.get(TitleLabelCache, posting.title_norm)
    if cache is not None and cache.method == "manual":
        return  # elle verilen etiket LLM'den üstündür
    payload = {
        "is_software": is_software, "ring": ring, "category": category, "seniority": label["seniority"],
        "method": "llm", "score": old.score, "confidence": confidence, "matched_keywords": ["llm"],
    }
    if cache is None:
        cache = TitleLabelCache(title_norm=posting.title_norm, hit_count=0, manual_count=0)
        session.add(cache)
    cache.classification_json = json.dumps(payload, ensure_ascii=False)
    cache.method = "llm"
    cache.updated_at = current
