import dataclasses
import re
from datetime import datetime, timedelta
from pathlib import Path

import httpx
import pytest
import respx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from jobwatch import market_crawl
from jobwatch.config import get_settings
from jobwatch.core.crawl import TourCounters, ingest_job
from jobwatch.core.models import RawJob
from jobwatch.db.models import JobPosting, MarketQuery, Source
from jobwatch.market import market_summary
from jobwatch.market_crawl import matches_query, run_market_scan
from jobwatch.pipeline.classify import get_taxonomy
from jobwatch.ui.views.listings import posting_rows

FIX = Path(__file__).parent / "fixtures"
AT = datetime(2026, 11, 29, 12, 0)
KARIYER = "https://www.kariyer.net"
LINKEDIN = "https://www.linkedin.com"


def page(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


@pytest.fixture
def fast_sources(monkeypatch):
    monkeypatch.setattr(market_crawl, "SOURCES", [dataclasses.replace(s, rate=100.0) for s in market_crawl.SOURCES])


@pytest.fixture
def no_jooble_key():
    return get_settings().model_copy(update={"jooble_api_key": None})


def mock_sites():
    search_k = respx.get(f"{KARIYER}/is-ilanlari", params={"kw": "yöneticisi"}).mock(
        return_value=httpx.Response(200, text=page("kariyernet/sektor_bankacilik.html")))
    detail_k = respx.get(re.compile(re.escape(KARIYER) + r"/is-ilani/.*")).mock(
        return_value=httpx.Response(200, text=page("kariyernet/detail.html")))
    search_l = respx.get(f"{LINKEDIN}/jobs-guest/jobs/api/seeMoreJobPostings/search", params={"keywords": "yöneticisi"}).mock(
        return_value=httpx.Response(200, text=page("linkedin/list.html")))
    detail_l = respx.get(re.compile(re.escape(LINKEDIN) + r"/jobs-guest/jobs/api/jobPosting/.*")).mock(
        return_value=httpx.Response(200, text=page("linkedin/detail.html")))
    return [search_k, detail_k, search_l, detail_l]


def calls(routes) -> int:
    return sum(r.call_count for r in routes)


@respx.mock
async def test_scan_writes_market_scope_and_respects_six_hours(engine, ctx, fast_sources, no_jooble_key):
    routes = mock_sites()
    outcomes = {o.name: o for o in await run_market_scan(engine, "yöneticisi", ctx.client, no_jooble_key, at=AT)}
    kariyer = outcomes["kariyernet"]
    assert kariyer.status == "ok" and 0 < kariyer.found < kariyer.scanned <= market_crawl.MAX_JOBS
    assert outcomes["linkedin"].status == "ok" and outcomes["linkedin"].found > 0
    assert outcomes["jooble"].status == "skipped"
    assert outcomes["secretcv"].status == "skipped"
    first = calls(routes)
    assert routes[1].call_count <= market_crawl.DETAIL_LIMIT

    with Session(engine) as s:
        postings = list(s.scalars(select(JobPosting)))
        assert {p.scope for p in postings} == {"market"}
        # sorguyla eşleşmeyen sonuçlar (siteler ilgisiz ilan da döndürür) kaydedilmez
        assert all(matches_query(f"{p.title} {p.description or ''}", "yoneticisi") for p in postings)
        assert s.scalar(select(func.count()).select_from(MarketQuery)) == 2
        assert all(not src.is_active for src in s.scalars(select(Source).where(Source.kind == "Market")))
        total = s.scalar(select(func.count()).select_from(JobPosting))

    # 6 saat dolmadan: siteye istek yok, sonuç önbellekten
    again = {o.name: o for o in await run_market_scan(engine, " YÖNETİCİSİ ", ctx.client, no_jooble_key,
                                                         at=AT + timedelta(hours=5))}
    assert calls(routes) == first
    assert again["kariyernet"].status == "cached"
    assert again["kariyernet"].found == outcomes["kariyernet"].found

    # 6 saat sonra yeniden taranır; mükerrer ilan oluşmaz
    later = {o.name: o for o in await run_market_scan(engine, "yöneticisi", ctx.client, no_jooble_key,
                                                         at=AT + timedelta(hours=7))}
    assert calls(routes) > first
    assert later["kariyernet"].status == "ok" and later["kariyernet"].new == 0
    with Session(engine) as s:
        assert s.scalar(select(func.count()).select_from(JobPosting)) == total


@respx.mock
async def test_source_error_does_not_break_scan(engine, ctx, fast_sources, no_jooble_key):
    respx.get(f"{KARIYER}/is-ilanlari").mock(return_value=httpx.Response(503))
    respx.get(f"{LINKEDIN}/jobs-guest/jobs/api/seeMoreJobPostings/search").mock(side_effect=httpx.ConnectTimeout("x"))
    outcomes = {o.name: o for o in await run_market_scan(engine, "python", ctx.client, no_jooble_key, at=AT)}
    assert outcomes["kariyernet"].status == "error" and outcomes["kariyernet"].found == 0
    assert outcomes["linkedin"].status == "error"


def _raw(n: int, title: str) -> RawJob:
    return RawJob(external_id=str(n), title=title, url=f"https://example.com/{n}", company_name="Örnek A.Ş.",
                  city="İstanbul", posted_at=datetime(2026, 11, 28), description_html="<p>.NET Core, SQL</p>")


def test_market_postings_stay_out_of_lists_but_count_in_market(session):
    watch = Source(key="hrpeak:test", kind="ServerHtml", connector_type="hrpeak", miss_threshold_n=2)
    market = Source(key="market:test", kind="Market", connector_type="x", miss_threshold_n=2, is_active=False)
    session.add_all([watch, market])
    session.flush()
    tx = get_taxonomy()
    ingest_job(session, watch, None, _raw(1, ".NET Developer"), None, tx, TourCounters(), None)
    ingest_job(session, market, None, _raw(2, "Senior .NET Engineer"), None, tx, TourCounters(), None, scope="market")
    session.commit()

    listed = [row[0].title for row in posting_rows(session)]
    assert listed == [".NET Developer"]
    assert market_summary(session, ".NET", timedelta(days=7), at=datetime(2026, 11, 30)).count == 2


def test_watch_source_takes_over_market_posting(session):
    watch = Source(key="hrpeak:test", kind="ServerHtml", connector_type="hrpeak", miss_threshold_n=2)
    market = Source(key="market:test", kind="Market", connector_type="x", miss_threshold_n=2, is_active=False)
    session.add_all([watch, market])
    session.flush()
    tx = get_taxonomy()
    ingest_job(session, market, None, _raw(1, ".NET Developer"), None, tx, TourCounters(), None, scope="market")
    counters = TourCounters()
    ingest_job(session, watch, None, _raw(9, ".NET Developer"), None, tx, counters, None)
    session.commit()

    postings = list(session.scalars(select(JobPosting)))
    assert len(postings) == 1 and counters.new == 0
    assert postings[0].scope == "watch"


def test_matches_query_uses_folded_words():
    assert matches_query("Senior .NET Core Developer", "net")
    assert matches_query("<p>C#, <b>.NET</b> 8</p>", "net")
    assert not matches_query("Çağrı Merkezi Temsilcisi", "net")
    assert not matches_query("Network Uzmanı", "net")
