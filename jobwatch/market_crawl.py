"""Piyasa analizi: istek üzerine geniş kaynaklarda anahtar kelime taraması.

Gelen ilanlar job_posting'e scope="market" ile yazılır; Bugün, Tüm ilanlar ve bildirimlere girmez.
Aynı sorgu + kaynak FRESH_FOR içinde yeniden taranmaz (market_query tablosu).
"""

import asyncio
import hashlib
import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from loguru import logger
from selectolax.lexbor import LexborHTMLParser
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from jobwatch.config import Settings, get_settings
from jobwatch.connectors import kariyernet, linkedin
from jobwatch.connectors.base import parse_iso
from jobwatch.core.clock import now
from jobwatch.core.crawl import TourCounters, ingest_job
from jobwatch.core.models import RawJob
from jobwatch.core.polite_client import PoliteClient
from jobwatch.core.text import fold
from jobwatch.db.models import JobPostingSource, MarketQuery, Source
from jobwatch.pipeline.classify import get_taxonomy
from jobwatch.pipeline.company_match import match_company

FRESH_FOR = timedelta(hours=6)
MAX_PAGES = 3
MAX_JOBS = 60
DETAIL_LIMIT = 15
SOURCE_TIMEOUT = 150  # saniye; aşılırsa kaynak atlanır


@dataclass(frozen=True)
class MarketSource:
    name: str
    label: str
    connector_type: str
    base_url: str
    rate: float


SOURCES = [
    MarketSource("kariyernet", "Kariyer.net", "kariyernet_sector", "https://www.kariyer.net", 0.25),
    MarketSource("linkedin", "LinkedIn", "linkedin_guest", "https://www.linkedin.com", 0.33),
    MarketSource("jooble", "Jooble", "jooble", "https://jooble.org/api/", 1.0),
]
# Arama URL'si olmayan kaynaklar: zorlanmaz, sayfada nedeniyle gösterilir.
# Kariyer.net aramasında iş ilanı olmayan etkinlik kartları da çıkar ("Kariyer.Net'le Mülakat 101" gibi).
KARIYER_NOT_JOBS = {"kariyer etkinlikleri"}
UNSUPPORTED = {"secretcv": ("SecretCV", "sitenin arama sorgusu sonuç döndürmüyor (yalnız sektör listeleri var)")}


@dataclass
class Outcome:
    name: str
    label: str
    status: str  # ok | partial | cached | skipped | error
    found: int = 0  # sorguyla eşleşip kaydedilen
    new: int = 0
    note: str | None = None
    scanned_at: datetime | None = None
    scanned: int = 0  # sitenin döndürdüğü sonuç


class Skip(Exception):
    """Kaynak bu sorgu için taranamıyor (anahtar yok vb.); istek atılmadı."""


def matches_query(text: str, query_norm: str) -> bool:
    """Sorgunun her kelimesi metinde ayrı kelime olarak geçiyor mu (fold sonrası; ".NET" -> "net")."""
    folded = fold(re.sub(r"<[^>]+>", " ", text or ""))
    return all(re.search(rf"(?<!\w){re.escape(t)}(?!\w)", folded) for t in query_norm.split())


def _detail_ids(cards: dict[str, dict], known: set[str], query: str) -> set[str]:
    """Detayı açılacak ilanlar: başlığı sorguyla eşleşenler önce, en çok DETAIL_LIMIT."""
    qn = fold(query).strip()
    order = sorted(cards.values(), key=lambda c: not matches_query(c["title"] or "", qn))
    return set([c["id"] for c in order if c["id"] not in known][:DETAIL_LIMIT])


def _canonical(company: str | None) -> dict:
    matched = match_company(company)
    return {"company_raw": company, "company_canonical": matched[0] if matched else None}


def _workplace(text: str | None) -> str | None:
    value = (text or "").lower()
    if "hibrit" in value:
        return "hybrid"
    if "uzaktan" in value:
        return "remote"
    if "yerinde" in value:
        return "onsite"
    return None


async def search_kariyernet(client: PoliteClient, src: MarketSource, query: str, known: set[str],
                            settings: Settings) -> tuple[list[RawJob], str | None]:
    url = f"{src.base_url}/is-ilanlari"
    cards: dict[str, dict] = {}
    note = None
    for page in range(1, MAX_PAGES + 1):
        params = {"kw": query} | ({"cp": page} if page > 1 else {})
        response = await client.get(url, params=params, retry=False)
        if kariyernet.looks_blocked(response):
            note = f"site engelledi (HTTP {response.status_code})"
            break
        if response.status_code != 200:
            note = f"HTTP {response.status_code}"
            break
        fresh = [c for c in kariyernet.parse_cards(response.text, kariyernet.DEFAULT_SELECTORS)
                 if c["id"] not in cards and c["title"] and fold(c["company"] or "") not in KARIYER_NOT_JOBS]
        for c in fresh[: MAX_JOBS - len(cards)]:
            cards[c["id"]] = c
        if not fresh or len(cards) >= MAX_JOBS:
            break
    current = now()
    jobs, wanted = [], _detail_ids(cards, known, query)
    for c in cards.values():
        job_url = f"{src.base_url}{c['href']}"
        raw_json = _canonical(c["company"]) | {"query": query}
        description = None
        if c["id"] in known:
            raw_json["detail_skipped"] = True
        elif c["id"] in wanted and note is None:
            response = await client.get(job_url, retry=False)
            if kariyernet.looks_blocked(response):
                note = f"detayda engelledi (HTTP {response.status_code})"
            elif response.status_code == 200:
                node = LexborHTMLParser(response.text).css_first(kariyernet.DEFAULT_SELECTORS["description"])
                description = node.html if node is not None else None
        jobs.append(RawJob(
            external_id=c["id"], title=c["title"], url=job_url, company_name=c["company"], city=c["city"],
            posted_at=kariyernet.parse_relative(c["time"], current), description_html=description,
            workplace_hint=_workplace(c["workplace"]), raw_json=raw_json,
        ))
    return jobs, note


async def search_linkedin(client: PoliteClient, src: MarketSource, query: str, known: set[str],
                          settings: Settings) -> tuple[list[RawJob], str | None]:
    url = f"{src.base_url}/jobs-guest/jobs/api/seeMoreJobPostings/search"
    cards: dict[str, dict] = {}
    note = None
    for page in range(MAX_PAGES):
        response = await client.get(url, params={"keywords": query, "location": "Türkiye", "start": len(cards)},
                                    retry=False)
        if response.status_code != 200:
            note = f"HTTP {response.status_code}"
            break
        fresh = [c for c in linkedin.parse_cards(response.text) if c["id"] not in cards]
        for c in fresh[: MAX_JOBS - len(cards)]:
            cards[c["id"]] = c
        if not fresh or len(cards) >= MAX_JOBS:
            break
    jobs, wanted = [], _detail_ids(cards, known, query)
    for c in cards.values():
        raw_json = _canonical(c["company"]) | {"query": query}
        description = None
        if c["id"] in known:
            raw_json["detail_skipped"] = True
        elif c["id"] in wanted and note is None:
            response = await client.get(f"{src.base_url}{linkedin.DETAIL_PATH.format(job_id=c['id'])}", retry=False)
            if response.status_code == 429:
                note = "detayda HTTP 429; kalan ilanlar açıklamasız"
            elif response.status_code == 200:
                description = linkedin.parse_detail(response.text)
        jobs.append(RawJob(
            external_id=c["id"], title=c["title"], url=c["url"], company_name=c["company"], city=c["city"],
            posted_at=parse_iso(c["posted"]), description_html=description, raw_json=raw_json,
        ))
    return jobs, note


async def search_jooble(client: PoliteClient, src: MarketSource, query: str, known: set[str],
                        settings: Settings) -> tuple[list[RawJob], str | None]:
    if not settings.jooble_api_key:
        raise Skip("API anahtarı yok")
    url = f"{src.base_url.rstrip('/')}/{settings.jooble_api_key}"
    jobs: dict[str, RawJob] = {}
    note = None
    for page in range(1, MAX_PAGES + 1):
        response = await client.post(url, json={"keywords": query, "location": "Türkiye", "page": page},
                                     headers={"Content-Type": "application/json"})
        if response.status_code != 200:
            note = f"HTTP {response.status_code}"
            break
        items = response.json().get("jobs", [])
        for job in items:
            if not job.get("link") or len(jobs) >= MAX_JOBS:
                continue
            external_id = str(job.get("id") or hashlib.sha1(job["link"].encode("utf-8")).hexdigest()[:16])
            jobs.setdefault(external_id, RawJob(
                external_id=external_id, title=job.get("title") or "", url=job["link"],
                company_name=job.get("company"), city=job.get("location"),
                posted_at=parse_iso((job.get("updated") or "")[:19]), description_html=job.get("snippet"),
                salary_hint=job.get("salary") or None, raw_json=_canonical(job.get("company")) | {"query": query},
            ))
        if not items or len(jobs) >= MAX_JOBS:
            break
    return list(jobs.values()), note


SEARCHERS = {"kariyernet": search_kariyernet, "linkedin": search_linkedin, "jooble": search_jooble}


def available_sources(settings: Settings | None = None) -> list[MarketSource]:
    """İstek atılabilecek kaynaklar (Jooble yalnız API anahtarı varsa)."""
    settings = settings or get_settings()
    return [s for s in SOURCES if s.name != "jooble" or settings.jooble_api_key]


def market_source(session: Session, src: MarketSource) -> Source:
    """Piyasa taramasının kendi Source kaydı: pasif, turlarda kullanılmaz."""
    key = f"market:{src.name}"
    source = session.scalar(select(Source).where(Source.key == key))
    if source is None:
        source = Source(key=key, kind="Market", connector_type=src.connector_type, base_url=src.base_url,
                        rate_limit_per_sec=src.rate, is_active=False, miss_threshold_n=2,
                        notes="Piyasa analizi taraması (istek üzerine)")
        session.add(source)
        session.flush()
    return source


def last_scans(session: Session, query: str) -> dict[str, MarketQuery]:
    rows = session.scalars(select(MarketQuery).where(MarketQuery.query_norm == fold(query).strip()))
    return {r.source_name: r for r in rows}


def is_fresh(scan: MarketQuery | None, at: datetime | None = None) -> bool:
    return scan is not None and (at or now()) - scan.scanned_at < FRESH_FOR


def _known_ids(session: Session, connector_type: str) -> set[str]:
    return set(session.scalars(
        select(JobPostingSource.external_id).join(Source, Source.id == JobPostingSource.source_id)
        .where(Source.connector_type == connector_type)
    ))


async def run_market_scan(engine: Engine, query: str, client: PoliteClient, settings: Settings | None = None,
                          at: datetime | None = None) -> list[Outcome]:
    settings = settings or get_settings()
    query = " ".join(query.split())
    query_norm = fold(query).strip()
    current = at or now()
    outcomes: dict[str, Outcome] = {}
    todo: list[MarketSource] = []
    known: dict[str, set[str]] = {}
    with Session(engine) as session:
        scans = last_scans(session, query)
        for src in SOURCES:
            scan = scans.get(src.name)
            if is_fresh(scan, current):
                outcomes[src.name] = Outcome(src.name, src.label, "cached", scan.result_count, scan.new_count,
                                             scan.note, scan.scanned_at, scan.scanned_count)
            else:
                todo.append(src)
                known[src.name] = _known_ids(session, src.connector_type)

    async def one(src: MarketSource):
        client.set_host_rate(src.base_url, src.rate)
        return await asyncio.wait_for(SEARCHERS[src.name](client, src, query, known[src.name], settings),
                                      timeout=SOURCE_TIMEOUT)

    results = await asyncio.gather(*(one(src) for src in todo), return_exceptions=True)
    taxonomy = get_taxonomy()
    with Session(engine) as session:
        for src, result in zip(todo, results):
            if isinstance(result, Skip):
                outcomes[src.name] = Outcome(src.name, src.label, "skipped", note=str(result))
                continue
            if isinstance(result, BaseException):
                note = "zaman aşımı" if isinstance(result, TimeoutError) else type(result).__name__
                logger.warning("piyasa taraması {} '{}': {}", src.name, query, result)
                outcome = Outcome(src.name, src.label, "error", note=note, scanned_at=current)
            else:
                jobs, note = result
                scanned = len(jobs)
                # Siteler ilgisiz ilan da döndürür (Kariyer.net ".net" aramasında satış ilanları gibi): yalnız
                # başlığında ya da açıklamasında sorgu geçenler kaydedilir.
                jobs = [j for j in jobs if matches_query(f"{j.title} {j.description_html or ''}", query_norm)]
                counters = TourCounters()
                try:
                    source = market_source(session, src)
                    for raw in jobs:
                        cap = None if raw.description_html else taxonomy.aggregator_cap
                        ingest_job(session, source, None, raw, None, taxonomy, counters, cap, scope="market")
                    session.commit()
                except Exception as exc:  # bir kaynağın kaydı bozulursa diğerleri etkilenmez
                    session.rollback()
                    logger.exception("piyasa taraması {} kaydı", src.name)
                    jobs, counters.new, note = [], 0, f"kayıt hatası: {type(exc).__name__}"
                status = "ok" if note is None else ("partial" if scanned else "error")
                outcome = Outcome(src.name, src.label, status, len(jobs), counters.new, note, current, scanned)
            outcomes[src.name] = outcome
            scan = session.scalar(select(MarketQuery).where(MarketQuery.query_norm == query_norm,
                                                            MarketQuery.source_name == src.name))
            if scan is None:
                scan = MarketQuery(query_norm=query_norm, source_name=src.name)
                session.add(scan)
            scan.scanned_at, scan.result_count, scan.new_count = current, outcome.found, outcome.new
            scan.scanned_count = outcome.scanned
            scan.status, scan.note = outcome.status, outcome.note
        session.commit()
    ordered = [outcomes[s.name] for s in SOURCES]
    return ordered + [Outcome(name, label, "skipped", note=why) for name, (label, why) in UNSUPPORTED.items()]


def scan_market(query: str) -> list[Outcome]:
    """Panel için eşzamanlı sarmalayıcı."""
    from jobwatch.db.engine import get_engine

    settings = get_settings()

    async def main():
        async with PoliteClient(settings) as client:
            return await run_market_scan(get_engine(), query, client, settings)

    return asyncio.run(main())
