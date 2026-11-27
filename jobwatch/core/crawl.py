"""Tarama turu (Bölüm 4 veri akışı) ve Bölüm 9 durum makinesi: new -> active -> suspected -> closed / reopened."""

import json
import statistics
import time
from dataclasses import dataclass
from datetime import timedelta
from urllib.parse import urlsplit

from loguru import logger
from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from jobwatch.config import get_settings
from jobwatch.connectors import get_connector
from jobwatch.connectors.base import CrawlContext, source_expectation
from jobwatch.core.clock import now
from jobwatch.core.models import ConnectorResult, ProbeResult, RawJob, SchemaExpectation
from jobwatch.core.polite_client import (
    PoliteClient,
    circuit_after_failure,
    circuit_after_success,
    circuit_check,
)
from jobwatch.db.backup import backup_database
from jobwatch.db.engine import get_engine
from jobwatch.db.models import (
    Alert,
    Classification,
    Company,
    CrawlError,
    CrawlRun,
    JobChange,
    JobPosting,
    JobPostingSource,
    Source,
    SourceHealthDaily,
    TitleLabelCache,
)
from jobwatch.pipeline.classify import ClassResult, Taxonomy, classify, get_taxonomy
from jobwatch.pipeline.dedup import is_probable_duplicate, simhash64
from jobwatch.pipeline.normalize import NormalizedJob, normalize

STALE_RUN_AFTER = timedelta(hours=3)
ZERO_RESULTS_BASELINE = 5
CRAWL_ERROR_RETENTION = timedelta(days=90)
# Kariyer.net listesi tam değil (sektör sayfalarının ilk sayfaları): görülmeme sayılmaz, kapanış ValidThrough /
# haftalık kontrolle (Bölüm 9).
NO_MISS_CONNECTORS = {"kariyernet_sector"}
KARIYER_WEEKLY_CHECK_LIMIT = 10
# Sayfa açılıyor ama listede yok: SPA/ATS sayfaları kaldırılan ilanda da 200 dönebilir; eşikten bu kadar tur
# sonra da listede yoksa kapatılır.
EXTRA_MISSES_TO_CLOSE = 2
UPDATE_FIELDS = ["title", "city", "city_norm", "workplace_type", "salary_min", "salary_max", "salary_currency"]
PROBE_ERROR_TYPES = {
    "forbidden": "forbidden",
    "challenge": "forbidden",
    "schema_mismatch": "structure_changed",
    "network_error": "http",
}


@dataclass
class TourCounters:
    sources_total: int = 0
    sources_failed: int = 0
    fetched: int = 0
    new: int = 0
    updated: int = 0
    closed: int = 0
    errors: int = 0


# --- CrawlRun kilidi -------------------------------------------------------


def open_crawl_run(engine: Engine, trigger: str) -> int | None:
    """Kısa BEGIN IMMEDIATE: açık tur var mı (3 saatten yeni) -> None; eski açık tur -> aborted;
    sonra yeni CrawlRun satırı ve hemen commit."""
    with engine.connect() as conn:
        conn.exec_driver_sql("BEGIN IMMEDIATE")
        current = now()
        open_runs = conn.execute(
            select(CrawlRun.id, CrawlRun.started_at).where(CrawlRun.finished_at.is_(None))
        ).all()
        for run_id, started_at in open_runs:
            if current - started_at < STALE_RUN_AFTER:
                conn.rollback()
                logger.warning("Tur zaten çalışıyor: CrawlRun #{} ({})", run_id, started_at)
                return None
            conn.execute(
                update(CrawlRun)
                .where(CrawlRun.id == run_id)
                .values(
                    finished_at=current,
                    status="aborted",
                    duration_ms=int((current - started_at).total_seconds() * 1000),
                )
            )
            logger.warning("Yarım kalmış tur aborted olarak kapatıldı: CrawlRun #{}", run_id)
        result = conn.execute(
            insert(CrawlRun).values(started_at=current, trigger=trigger, status="running")
        )
        conn.commit()
        return int(result.inserted_primary_key[0])


def close_crawl_run(engine: Engine, run_id: int, status: str, c: TourCounters) -> None:
    with Session(engine) as session:
        run = session.get(CrawlRun, run_id)
        if run is None:
            return
        current = now()
        run.finished_at = current
        run.status = status
        run.sources_total = c.sources_total
        run.sources_failed = c.sources_failed
        run.fetched = c.fetched
        run.new_count = c.new
        run.updated_count = c.updated
        run.closed_count = c.closed
        run.error_count = c.errors
        run.duration_ms = int((current - run.started_at).total_seconds() * 1000)
        session.commit()


# --- Tur ---------------------------------------------------------------------


async def run_tour(source_key: str | None = None, kind: str | None = None, trigger: str = "cli") -> int:
    """Çıkış kodu: 0 tamam, 2 tur zaten çalışıyor."""
    settings = get_settings()
    engine = get_engine()
    run_id = open_crawl_run(engine, trigger)
    if run_id is None:
        return 2
    logger.info("CrawlRun #{} başladı (source={}, kind={})", run_id, source_key, kind)
    counters = TourCounters()
    status = "aborted"
    try:
        taxonomy = get_taxonomy()
        stmt = select(Source).where(Source.is_active.is_(True)).order_by(Source.priority, Source.key)
        if source_key:
            stmt = stmt.where(Source.key == source_key)
        if kind:
            stmt = stmt.where(func.lower(Source.kind) == kind.lower())
        with Session(engine, expire_on_commit=False) as session:
            sources = [s for s in session.scalars(stmt) if source_key or not skip_outside_morning(s)]
            counters.sources_total = len(sources)
            if not sources:
                logger.warning("Aktif kaynak bulunamadı (source={}, kind={})", source_key, kind)
            async with PoliteClient(settings) as client:
                ctx = CrawlContext(client=client, settings=settings, crawl_run_id=run_id)
                closable_ids: set[int] = set()
                for source in sources:
                    try:
                        if await crawl_source(session, source, ctx, taxonomy, counters):
                            closable_ids.add(source.id)
                        session.commit()
                    except Exception as exc:
                        session.rollback()
                        logger.exception("{}: beklenmeyen hata", source.key)
                        record_error(session, run_id, source.id, "list", "parse", repr(exc), url=source.base_url)
                        mark_failure(source)
                        counters.errors += 1
                        counters.sources_failed += 1
                        session.commit()
                try:
                    await verify_closures(session, ctx, counters, closable_ids)
                    session.commit()
                except Exception:
                    session.rollback()
                    logger.exception("Kapanış doğrulaması yapılamadı")
            try:
                from jobwatch.pipeline.llm import review_uncertain

                review_uncertain(session)
            except Exception:
                session.rollback()
                logger.exception("Claude ikinci görüşü yapılamadı")
            try:
                from jobwatch.notify.telegram import notify_new_core, send_message

                sent = await notify_new_core(session, taxonomy.accept)
                if sent:
                    logger.info("Telegram: {} yeni çekirdek ilan bildirildi", sent)
                opened = [s.key for s in sources if s.circuit_state == "open"]
                if opened:
                    await send_message("⚠️ JobWatch: devre açık (24 saat beklemede): " + ", ".join(opened))
            except Exception:
                logger.exception("Telegram bildirimi yapılamadı")
            session.execute(delete(CrawlError).where(CrawlError.occurred_at < now() - CRAWL_ERROR_RETENTION))
            session.commit()
        status = "ok"
    finally:
        close_crawl_run(engine, run_id, status, counters)
    logger.info(
        "CrawlRun #{} bitti: {} | kaynak {}/{} hatalı | fetched {} | yeni {} | güncel {} | kapanan {} | hata {}",
        run_id, status, counters.sources_failed, counters.sources_total, counters.fetched,
        counters.new, counters.updated, counters.closed, counters.errors,
    )
    try:
        backup_database(settings)  # Bölüm 10: tur sonunda günlük dosya yedeği
    except Exception:
        logger.exception("Yedek alınamadı")
    return 0


async def probe_source(source_key: str) -> ProbeResult | None:
    """`jobwatch probe KEY`: CrawlRun açmaz, kilide bakmaz."""
    settings = get_settings()
    with Session(get_engine()) as session:
        source = session.scalar(select(Source).where(Source.key == source_key))
        if source is None:
            logger.error("Kaynak bulunamadı: {}", source_key)
            return None
        connector = get_connector(source.connector_type)
        if connector is None:
            return ProbeResult(
                ok=False, outcome="schema_mismatch",
                note=f"connector kayıtlı değil: {source.connector_type}",
            )
        async with PoliteClient(settings) as client:
            if source.base_url:
                client.set_host_rate(source.base_url, source.rate_limit_per_sec)
            ctx = CrawlContext(client=client, settings=settings, crawl_run_id=None)
            return await connector.probe(source, ctx)


# --- Kaynak başına akış ---------------------------------------------------------


async def crawl_source(
    session: Session, source: Source, ctx: CrawlContext, taxonomy: Taxonomy, counters: TourCounters
) -> bool:
    current = now()
    started = time.monotonic()
    allowed, state = circuit_check(source.circuit_state, source.circuit_opened_at, current)
    if state != source.circuit_state:
        source.circuit_state = state
    if not allowed:
        logger.warning("{}: devre açık ({}), atlandı", source.key, source.circuit_opened_at)
        return False
    connector = get_connector(source.connector_type)
    if connector is None:
        logger.warning("{}: '{}' connector'ı kayıtlı değil, atlandı", source.key, source.connector_type)
        return False
    if source.base_url:
        ctx.client.set_host_rate(source.base_url, source.rate_limit_per_sec)

    probe = await connector.probe(source, ctx)
    if not probe.ok:
        error_type = "rate_limited" if probe.http_status == 429 else PROBE_ERROR_TYPES.get(probe.outcome, "http")
        record_error(session, ctx.crawl_run_id, source.id, "probe", error_type, probe.note, probe.http_status, source.base_url)
        mark_failure(source)
        counters.sources_failed += 1
        counters.errors += 1
        logger.warning("{}: probe başarısız ({} {})", source.key, probe.outcome, probe.note)
        record_health(session, source, False, 0, started, [probe.outcome])
        return False

    ctx.known_ids = known_external_ids(session, source)
    result = await connector.fetch(source, ctx)
    if result.warning:
        logger.info("{}: {}", source.key, result.warning)
    if result.page_hash:
        if source.page_hash and source.page_hash != result.page_hash:
            source.page_changed_at = current
            session.add(Alert(type="page_changed", channel="digest", payload=json.dumps(
                {"source": source.key, "url": source.base_url}, ensure_ascii=False), sent_at=None))
            logger.warning("{}: sayfa içeriği değişti", source.key)
        source.page_hash = result.page_hash
    expect = source_expectation(source, connector.expect)
    jobs, anomalies = schema_guard(source, result, expect)
    for error_type, message in anomalies:
        record_error(session, ctx.crawl_run_id, source.id, "list", error_type, message, url=source.base_url)
        counters.errors += 1
        logger.warning("{}: {} - {}", source.key, error_type, message)
    complete = result.is_complete and not anomalies

    company = source.company
    if taxonomy.aggregator_connector_types:
        is_aggregator = source.connector_type in taxonomy.aggregator_connector_types
    else:
        is_aggregator = source.kind == "Aggregator"
    for raw in jobs:
        # Kariyer.net ya da LinkedIn detayı (tam metin) alındıysa tavan kalkar; Jooble açıklaması hep kısaltılmış.
        has_detail = source.connector_type in ("kariyernet_sector", "linkedin_guest") and bool(raw.description_html)
        confidence_cap = taxonomy.aggregator_cap if is_aggregator and not has_detail else None
        try:
            ingest_job(session, source, company, raw, ctx.crawl_run_id, taxonomy, counters, confidence_cap)
        except Exception as exc:
            logger.exception("{}: ilan işlenemedi {}", source.key, raw.url)
            record_error(session, ctx.crawl_run_id, source.id, "normalize", "parse", repr(exc), url=raw.url)
            counters.errors += 1

    counters.fetched += len(jobs)
    source.last_item_count = len(jobs)
    source.last_success_at = current
    source.circuit_state, source.consecutive_failures = circuit_after_success()
    source.circuit_opened_at = None
    # zero_results uyarısında ya da eksik turda sayaç ve kapanış işaretleme askıya alınır.
    zero_alert = any(error_type == "zero_results" for error_type, _ in anomalies)
    closable = complete and not zero_alert
    if closable and source.connector_type not in NO_MISS_CONNECTORS:
        count_misses(session, source, current)
    record_health(session, source, True, len(jobs), started, [t for t, _ in anomalies])
    logger.info("{}: {} ilan (complete={}, legitimate_zero={})", source.key, len(jobs), complete, result.legitimate_zero)
    return closable


def schema_guard(
    source: Source, result: ConnectorResult, expect: SchemaExpectation
) -> tuple[list[RawJob], list[tuple[str, str]]]:
    """Beklenen alanlar, min öğe ve medyan tabanlı sıfır kontrolü (Bölüm 7.3)."""
    anomalies: list[tuple[str, str]] = []
    valid: list[RawJob] = []
    dropped = 0
    for job in result.jobs:
        if all(getattr(job, name, None) for name in expect.required_fields):
            valid.append(job)
        else:
            dropped += 1
    if dropped:
        anomalies.append(("structure_changed", f"{dropped} ilanda zorunlu alan eksik ({', '.join(expect.required_fields)})"))
    if result.structure_suspect:
        anomalies.append(("structure_changed", result.warning or "connector yapı şüphesi bildirdi"))
    if len(valid) < expect.min_items and not result.legitimate_zero:
        anomalies.append(("structure_changed", f"{len(valid)} ilan < min_items {expect.min_items}"))
    baseline = source.baseline_item_count_median_7d or 0
    if not valid and not result.legitimate_zero and baseline > ZERO_RESULTS_BASELINE:
        anomalies.append(("zero_results", f"0 ilan; 7 günlük medyan {baseline}"))
    return valid, anomalies


def ingest_job(
    session: Session,
    source: Source,
    company: Company | None,
    raw: RawJob,
    run_id: int | None,
    taxonomy: Taxonomy,
    counters: TourCounters,
    confidence_cap: float | None,
) -> None:
    current = now()
    if company is None and raw.raw_json and raw.raw_json.get("company_canonical"):
        company = session.scalar(select(Company).where(Company.canonical_name == raw.raw_json["company_canonical"]))
    company_name = company.canonical_name if company else (raw.company_name or "")

    link = session.scalar(
        select(JobPostingSource).where(
            JobPostingSource.source_id == source.id, JobPostingSource.external_id == raw.external_id
        )
    )
    posting = session.get(JobPosting, link.job_posting_id) if link is not None else None
    if posting is not None and not raw.description_html and (raw.raw_json or {}).get("detail_skipped"):
        # Detay bu turda açılmadı: kayıtlı metinle devam (içerik değişmiş sayılmaz).
        raw = raw.model_copy(update={
            "description_html": posting.description,
            "workplace_hint": raw.workplace_hint or posting.workplace_type,
        })
    norm = normalize(raw, company_name, taxonomy)

    if link is not None:
        link.last_seen_at = current
        if posting.company_name is None:
            posting.company_name = company.name if company else raw.company_name
        link.url = raw.url
        if apply_update(session, posting, raw, norm, run_id, current):
            counters.updated += 1
            classify_and_store(session, posting, raw, norm, taxonomy, confidence_cap, current)
        return

    window_start = current - timedelta(days=get_settings().dedup_window_days)
    # Aynı kaynaktaki farklı external_id'ler (aynı başlık+şehir) ayrı ilandır; yalnızca başka kaynaktan
    # gelen kaydı birleştir.
    same_source = select(JobPostingSource.job_posting_id).where(JobPostingSource.source_id == source.id)
    posting = session.scalar(
        select(JobPosting)
        .where(
            JobPosting.cross_key == norm.cross_key,
            JobPosting.last_seen_at >= window_start,
            JobPosting.id.not_in(same_source),
        )
        .order_by(JobPosting.last_seen_at.desc())
    )
    if posting is not None:
        # Aynı ilan ikinci kaynakta: tek kanonik kayıt, içerik ilk kaynaktan kalır.
        session.add(JobPostingSource(
            job_posting_id=posting.id, source_id=source.id, external_id=raw.external_id,
            url=raw.url, first_seen_at=current, last_seen_at=current,
        ))
        posting.last_seen_at = current
        posting.miss_count = 0
        logger.debug("{}: {} mevcut ilana ikinci kaynak olarak bağlandı", source.key, raw.external_id)
        return

    posting = JobPosting(
        company_id=company.id if company else None,
        company_name=company.name if company else raw.company_name,
        primary_source_id=source.id,
        cross_key=norm.cross_key,
        title=norm.title,
        title_norm=norm.title_norm,
        city=norm.city,
        city_norm=norm.city_norm,
        workplace_type=norm.workplace_type,
        salary_min=norm.salary_min,
        salary_max=norm.salary_max,
        salary_currency=norm.salary_currency,
        url=raw.url,
        apply_url=raw.apply_url,
        posted_at=raw.posted_at,
        valid_through=raw.valid_through,
        first_seen_at=current,
        last_seen_at=current,
        status="new",
        content_hash=norm.content_hash,
        description=norm.description,
        description_norm=norm.description_norm,
        summary=norm.summary,
        tech_tags_json=json.dumps(norm.tech_tags, ensure_ascii=False),
    )
    posting.simhash64 = simhash64(norm.description_norm)
    session.add(posting)
    session.flush()
    posting.duplicate_candidate_of_id = find_duplicate_candidate(session, posting, window_start)
    session.add(JobPostingSource(
        job_posting_id=posting.id, source_id=source.id, external_id=raw.external_id,
        url=raw.url, first_seen_at=current, last_seen_at=current,
    ))
    session.add(JobChange(job_posting_id=posting.id, crawl_run_id=run_id, change_type="created", occurred_at=current))
    classify_and_store(session, posting, raw, norm, taxonomy, confidence_cap, current)
    counters.new += 1


def apply_update(session: Session, posting: JobPosting, raw: RawJob, norm: NormalizedJob, run_id: int | None, current) -> bool:
    posting.last_seen_at = current
    posting.miss_count = 0
    if posting.status == "closed":
        posting.status = "active"
        posting.closed_at = None
        posting.close_reason = None
        session.add(JobChange(job_posting_id=posting.id, crawl_run_id=run_id, change_type="reopened", occurred_at=current))
    elif posting.status in ("new", "suspected"):
        posting.status = "active"
    if posting.content_hash == norm.content_hash:
        return False

    diffs: dict[str, list] = {}
    for name in UPDATE_FIELDS:
        old, new = getattr(posting, name), getattr(norm, name)
        if old != new:
            diffs[name] = [old, new]
            setattr(posting, name, new)
    if (posting.description_norm or "") != norm.description_norm:
        diffs["description"] = [len(posting.description or ""), len(norm.description)]
        posting.description = norm.description
        posting.description_norm = norm.description_norm
        posting.summary = norm.summary
    posting.title_norm = norm.title_norm
    posting.url = raw.url
    posting.apply_url = raw.apply_url or posting.apply_url
    posting.posted_at = raw.posted_at or posting.posted_at
    posting.valid_through = raw.valid_through or posting.valid_through
    posting.tech_tags_json = json.dumps(norm.tech_tags, ensure_ascii=False)
    posting.content_hash = norm.content_hash
    session.add(JobChange(
        job_posting_id=posting.id, crawl_run_id=run_id, change_type="updated",
        field_diffs_json=json.dumps(diffs, ensure_ascii=False, default=str), occurred_at=current,
    ))
    return True


def classify_and_store(
    session: Session, posting: JobPosting, raw: RawJob, norm: NormalizedJob,
    taxonomy: Taxonomy, confidence_cap: float | None, current,
) -> ClassResult:
    cached = session.get(TitleLabelCache, norm.title_norm)
    if cached is not None:
        result = ClassResult.from_json(cached.classification_json, method="cache")
        cached.hit_count += 1
    else:
        result = classify(norm.title, norm.description, raw.category_hint, taxonomy, confidence_cap)
    for old in session.scalars(
        select(Classification).where(Classification.job_posting_id == posting.id, Classification.is_current.is_(True))
    ):
        old.is_current = False
    session.add(Classification(
        job_posting_id=posting.id,
        is_software=result.is_software,
        ring=result.ring,
        category=result.category,
        seniority=result.seniority,
        method=result.method,
        score=result.score,
        confidence=result.confidence,
        matched_keywords_json=json.dumps(result.matched_keywords, ensure_ascii=False),
        review_status="pending" if result.confidence < taxonomy.accept else "none",
        is_current=True,
        created_at=current,
    ))
    return result


# --- Yardımcılar ----------------------------------------------------------------


def record_error(
    session: Session, run_id: int | None, source_id: int | None, phase: str, error_type: str,
    message: str | None, http_status: int | None = None, url: str | None = None,
) -> None:
    session.add(CrawlError(
        crawl_run_id=run_id, source_id=source_id, phase=phase, http_status=http_status,
        error_type=error_type, message=(message or "")[:2000], url=url, occurred_at=now(),
    ))


def mark_failure(source: Source) -> None:
    state, failures, opened = circuit_after_failure(source.circuit_state, source.consecutive_failures)
    source.circuit_state = state
    source.consecutive_failures = failures
    if opened:
        source.circuit_opened_at = now()
        logger.warning("{}: devre açıldı ({} ardışık hata)", source.key, failures)


# --- Durum makinesi (Bölüm 9) ----------------------------------------------------


def skip_outside_morning(source: Source) -> bool:
    """Kariyer.net ve Jooble yalnızca sabah turunda (öğleden önce) koşar; `--source` ile elle çalıştırma serbest."""
    cfg = json.loads(source.config_json) if source.config_json else {}
    morning_only = cfg.get("morning_run_only") or source.connector_type in ("kariyernet_sector", "jooble", "linkedin_guest")
    return bool(morning_only) and now().hour >= 12


def known_external_ids(session: Session, source: Source) -> set[str]:
    """Açıklaması kayıtlı, kapanmamış ilanlar: connector bunların detay sayfasını yeniden açmayabilir."""
    rows = session.scalars(
        select(JobPostingSource.external_id)
        .join(JobPosting, JobPosting.id == JobPostingSource.job_posting_id)
        .where(
            JobPostingSource.source_id == source.id,
            JobPosting.status != "closed",
            JobPosting.description.is_not(None),
            JobPosting.description != "",
        )
    )
    return set(rows)


def count_misses(session: Session, source: Source, tour_start) -> None:
    """Tamamlanmış turda bu kaynağın (birincil kaynak olduğu) ilanlarından görülmeyenlerin sayacı artar;
    eşiğe gelen `suspected` olur. Sayaç takvim gününe değil tur sayısına bağlıdır."""
    rows = session.scalars(
        select(JobPosting)
        .join(JobPostingSource, JobPostingSource.job_posting_id == JobPosting.id)
        .where(
            JobPostingSource.source_id == source.id,
            JobPosting.primary_source_id == source.id,
            JobPosting.status.in_(["new", "active", "suspected"]),
            JobPostingSource.last_seen_at < tour_start,
        )
    ).all()
    for posting in rows:
        posting.miss_count = (posting.miss_count or 0) + 1
        if posting.status != "suspected" and posting.miss_count >= source.miss_threshold_n:
            posting.status = "suspected"
            logger.info("{}: '{}' {} turdur listede yok -> suspected", source.key, posting.title, posting.miss_count)


def close_posting(session: Session, posting: JobPosting, run_id: int | None, reason: str, counters: TourCounters) -> None:
    current = now()
    posting.status = "closed"
    posting.closed_at = current
    posting.close_reason = reason
    session.add(JobChange(
        job_posting_id=posting.id, crawl_run_id=run_id, change_type="closed",
        field_diffs_json=json.dumps({"reason": reason}, ensure_ascii=False), occurred_at=current,
    ))
    counters.closed += 1
    logger.info("Kaldırıldı ({}): #{} {}", reason, posting.id, posting.title)


async def check_closed(ctx: CrawlContext, posting: JobPosting) -> tuple[str, str | None]:
    """('closed' | 'unknown', neden). 404/410 ve liste sayfasına yönlenme kapanış; 403/429/5xx/challenge belirsiz."""
    if posting.valid_through is not None and posting.valid_through < now():
        return "closed", "son_basvuru_gecti"
    try:
        response = await ctx.client.get(posting.url, retry=False)
    except Exception as exc:
        logger.debug("Kapanış kontrolü {} -> {}", posting.url, exc)
        return "unknown", None
    if response.status_code in (404, 410):
        return "closed", f"http_{response.status_code}"
    if response.status_code == 200 and response.history:
        asked, landed = urlsplit(posting.url), urlsplit(str(response.url))
        if asked.netloc == landed.netloc and asked.path.rstrip("/") != landed.path.rstrip("/"):
            return "closed", "listeye_yonlendi"
    return "unknown", None


async def verify_closures(session: Session, ctx: CrawlContext, counters: TourCounters, healthy_source_ids: set[int]) -> None:
    """Tur sonu: suspected ilanlara tek GET; Kariyer.net'te ValidThrough ve Pazartesi en eski ilanlar.
    Yalnızca bu turda başarıyla taranmış (zero_results askısında olmayan) kaynakların ilanları kapanır."""
    suspects = session.scalars(select(JobPosting).where(JobPosting.status == "suspected")).all()
    for posting in suspects:
        source = session.get(Source, posting.primary_source_id) if posting.primary_source_id else None
        if source is None or source.id not in healthy_source_ids:
            continue
        verdict, reason = await check_closed(ctx, posting)
        if verdict == "closed":
            close_posting(session, posting, ctx.crawl_run_id, reason, counters)
        elif posting.miss_count >= source.miss_threshold_n + EXTRA_MISSES_TO_CLOSE:
            close_posting(session, posting, ctx.crawl_run_id, "listede_yok", counters)

    kariyer_ids = select(Source.id).where(Source.connector_type.in_(NO_MISS_CONNECTORS))
    expired = session.scalars(
        select(JobPosting).where(
            JobPosting.primary_source_id.in_(kariyer_ids),
            JobPosting.status.in_(["new", "active"]),
            JobPosting.valid_through.is_not(None),
            JobPosting.valid_through < now(),
        )
    ).all()
    for posting in expired:
        close_posting(session, posting, ctx.crawl_run_id, "son_basvuru_gecti", counters)

    if now().weekday() == 0 and now().hour < 12:
        # Haftalık Kariyer.net kontrolü (Pazartesi sabah turu): 6 gündür sektör sayfasında görülmeyen en eski ilanlar.
        oldest = session.scalars(
            select(JobPosting)
            .where(
                JobPosting.primary_source_id.in_(kariyer_ids),
                JobPosting.status.in_(["new", "active"]),
                JobPosting.last_seen_at < now() - timedelta(days=6),
            )
            .order_by(JobPosting.last_seen_at)
            .limit(KARIYER_WEEKLY_CHECK_LIMIT)
        ).all()
        for posting in oldest:
            verdict, reason = await check_closed(ctx, posting)
            if verdict == "closed":
                close_posting(session, posting, ctx.crawl_run_id, reason, counters)


# --- Kaynak sağlığı ---------------------------------------------------------------


def record_health(session: Session, source: Source, ok: bool, items: int, started: float, anomalies: list[str]) -> None:
    """SourceHealthDaily günlük satırı + 7 günlük öğe medyanı (zero_results tabanı)."""
    today = now().date()
    duration_ms = int((time.monotonic() - started) * 1000)
    row = session.scalar(
        select(SourceHealthDaily).where(SourceHealthDaily.source_id == source.id, SourceHealthDaily.date == today)
    )
    if row is None:
        row = SourceHealthDaily(source_id=source.id, date=today, runs=0, successes=0)
        session.add(row)
    row.runs = (row.runs or 0) + 1
    if ok:
        row.successes = (row.successes or 0) + 1
        row.avg_items = ((row.avg_items or 0) * (row.successes - 1) + items) / row.successes
    row.error_rate = 1 - (row.successes or 0) / row.runs
    row.p95_duration_ms = max(row.p95_duration_ms or 0, duration_ms)
    if anomalies:
        old = json.loads(row.anomalies_json) if row.anomalies_json else []
        row.anomalies_json = json.dumps(sorted(set(old) | set(anomalies)))
    session.flush()
    values = session.scalars(
        select(SourceHealthDaily.avg_items).where(
            SourceHealthDaily.source_id == source.id,
            SourceHealthDaily.date >= today - timedelta(days=6),
            SourceHealthDaily.successes > 0,
            SourceHealthDaily.avg_items.is_not(None),
        )
    ).all()
    source.baseline_item_count_median_7d = statistics.median(values) if values else None


def find_duplicate_candidate(session: Session, posting: JobPosting, window_start) -> int | None:
    """Aynı şirket + şehir, 30 gün içinde görülmüş, kapanmamış ve başlık/açıklaması çok benzer ilk ilan."""
    if posting.company_id is None and not posting.company_name:
        return None
    company_filter = (
        JobPosting.company_id == posting.company_id if posting.company_id is not None
        else JobPosting.company_name == posting.company_name
    )
    candidates = session.scalars(
        select(JobPosting).where(
            company_filter,
            JobPosting.city_norm == posting.city_norm,
            JobPosting.id != posting.id,
            JobPosting.last_seen_at >= window_start,
            JobPosting.status != "closed",
        ).order_by(JobPosting.first_seen_at)
    ).all()
    for other in candidates:
        if is_probable_duplicate(posting.title_norm, other.title_norm, posting.simhash64, other.simhash64):
            return other.duplicate_candidate_of_id or other.id
    return None
