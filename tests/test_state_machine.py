"""Bölüm 9 durum makinesi: yapay kapanış senaryosu (N tur görülmeme -> suspected -> doğrulama -> closed),
Kariyer.net'te sayaç yok, belirsiz yanıtta suspected kalır, tekrar görülen kapalı ilan reopened olur."""

import time
from datetime import timedelta

import httpx
import pytest
import respx
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from jobwatch.config import get_settings
from jobwatch.connectors.base import CrawlContext
from jobwatch.core.clock import now
from jobwatch.core.crawl import (
    TourCounters,
    apply_update,
    count_misses,
    record_health,
    verify_closures,
)
from jobwatch.core.models import RawJob
from jobwatch.core.polite_client import PoliteClient
from jobwatch.db.models import (
    Base,
    JobChange,
    JobPosting,
    JobPostingSource,
    Source,
    SourceHealthDaily,
)
from jobwatch.pipeline.normalize import normalize


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


def add_posting(session, source, external_id, url, seen_at):
    posting = JobPosting(
        primary_source_id=source.id, cross_key=external_id, title=f"İlan {external_id}", title_norm=f"ilan {external_id}",
        url=url, first_seen_at=seen_at, last_seen_at=seen_at, status="active", miss_count=0,
    )
    session.add(posting)
    session.flush()
    session.add(JobPostingSource(job_posting_id=posting.id, source_id=source.id, external_id=external_id, url=url,
                                 first_seen_at=seen_at, last_seen_at=seen_at))
    session.flush()
    return posting


@pytest.fixture
async def ctx():
    async with PoliteClient(get_settings(), default_rate=100.0) as client:
        yield CrawlContext(client=client, settings=get_settings(), crawl_run_id=None)


@respx.mock
async def test_missing_posting_closes(session, ctx):
    source = Source(key="hrpeak:test", kind="ServerHtml", connector_type="hrpeak", miss_threshold_n=2)
    session.add(source)
    session.flush()
    old = now() - timedelta(days=1)
    gone = add_posting(session, source, "a1", "https://x.test/a1.job", old)
    flaky = add_posting(session, source, "b2", "https://x.test/b2.job", old)
    respx.get("https://x.test/a1.job").mock(return_value=httpx.Response(404))
    respx.get("https://x.test/b2.job").mock(return_value=httpx.Response(503))

    count_misses(session, source, now())
    assert gone.status == "active" and gone.miss_count == 1
    count_misses(session, source, now())
    assert gone.status == "suspected" and flaky.status == "suspected"

    counters = TourCounters()
    await verify_closures(session, ctx, counters, {source.id})
    assert gone.status == "closed" and gone.close_reason == "http_404"
    assert flaky.status == "suspected"  # 5xx belirsiz
    assert counters.closed == 1
    assert session.scalar(select(JobChange).where(JobChange.job_posting_id == gone.id)).change_type == "closed"

    # Kaynak bu turda sağlıksızsa (zero_results / eksik tur) kapanış yapılmaz.
    count_misses(session, source, now())
    count_misses(session, source, now())
    await verify_closures(session, ctx, counters, set())
    assert flaky.status == "suspected"
    # Eşik + 2 tur sonra hâlâ listede yoksa kapanır.
    await verify_closures(session, ctx, counters, {source.id})
    assert flaky.status == "closed" and flaky.close_reason == "listede_yok"


def test_reopened_after_close(session):
    source = Source(key="s", kind="JsonApi", connector_type="workday", miss_threshold_n=2)
    session.add(source)
    session.flush()
    posting = add_posting(session, source, "c3", "https://x.test/c3", now())
    posting.status = "closed"
    raw = RawJob(external_id="c3", title="İlan c3", url="https://x.test/c3")
    apply_update(session, posting, raw, normalize(raw, "s"), None, now())
    assert posting.status == "active" and posting.closed_at is None
    assert session.scalar(select(JobChange.change_type)) == "reopened"


async def test_kariyernet_expired_closes(session, ctx):
    source = Source(key="kariyernet_search:tr", kind="Aggregator", connector_type="kariyernet_sector")
    session.add(source)
    session.flush()
    posting = add_posting(session, source, "123", "https://www.kariyer.net/is-ilani/x-123", now())
    posting.valid_through = now() - timedelta(hours=1)
    counters = TourCounters()
    await verify_closures(session, ctx, counters, {source.id})
    assert posting.status == "closed" and posting.close_reason == "son_basvuru_gecti"


def test_health_baseline(session):
    source = Source(key="h", kind="JsonApi", connector_type="workday")
    session.add(source)
    session.flush()
    for items in (10, 20, 30):
        record_health(session, source, True, items, time.monotonic(), [])
    record_health(session, source, False, 0, time.monotonic(), ["forbidden"])
    row = session.scalar(select(SourceHealthDaily))
    assert row.runs == 4 and row.successes == 3 and row.avg_items == 20
    assert row.error_rate == pytest.approx(0.25)
    assert source.baseline_item_count_median_7d == 20
