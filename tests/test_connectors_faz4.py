"""Faz 4 connector'ları (İş Bankası, LinkedIn guest, Secretcv, PageHash): kaydedilmiş gerçek sayfalarla
(tests/fixtures/faz4, 28.11.2026) ağsız testler."""

import json
import re
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
import respx

from jobwatch.config import get_settings
from jobwatch.connectors.base import CrawlContext
from jobwatch.connectors.isbank import IsbankConnector, parse_list, parse_tr_date
from jobwatch.connectors.lever import LeverConnector
from jobwatch.connectors.linkedin import LinkedinGuestConnector, parse_cards, parse_detail
from jobwatch.connectors.pagehash import content_hash
from jobwatch.connectors.phenom import PhenomConnector, parse_job_page
from jobwatch.connectors.secretcv import SecretcvConnector
from jobwatch.connectors.secretcv import parse_cards as secretcv_cards
from jobwatch.core.polite_client import PoliteClient
from jobwatch.pipeline.classify import classify, get_taxonomy

FIX = Path(__file__).parent / "fixtures" / "faz4"


def page(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def make_source(key, base_url, config, name="Test"):
    return SimpleNamespace(key=key, base_url=base_url, config_json=json.dumps(config), connector_type="x",
                           company=SimpleNamespace(name=name), rate_limit_per_sec=100.0)


@pytest.fixture
async def ctx():
    async with PoliteClient(get_settings(), default_rate=100.0) as client:
        yield CrawlContext(client=client, settings=get_settings())


def test_isbank_list_and_dates():
    rows = parse_list(page("isbank.html"))
    assert [r["id"] for r in rows] == ["2026MCDGP1", "2026FTH1"]
    assert rows[0]["kind"] == "Staj" and rows[0]["deadline"] == datetime(2026, 12, 11, 23, 59)
    assert parse_tr_date("3 Ağustos 2027") == datetime(2027, 8, 3, 23, 59)
    assert parse_tr_date("yakında") is None


@respx.mock
async def test_isbank_fetch_detail_and_known(ctx):
    base = "https://ik.isbank.com.tr"
    respx.get(f"{base}/is-ilanlari-listesi").mock(return_value=httpx.Response(200, text=page("isbank.html")))
    detail = respx.get(re.compile(re.escape(base) + r"/is-ilani-detayi/.*")).mock(
        return_value=httpx.Response(200, text=page("isbank_detail.html"))
    )
    src = make_source("server_html:turkiye-is-bankasi", base, {"list_path": "/is-ilanlari-listesi"}, "Türkiye İş Bankası")
    result = await IsbankConnector().fetch(src, ctx)
    assert result.is_complete and len(result.jobs) == 2
    assert all("accordioncard__desc" in j.description_html or "positiondetails" in j.description_html
               for j in result.jobs)
    ctx.known_ids = {"2026MCDGP1", "2026FTH1"}
    again = await IsbankConnector().fetch(src, ctx)
    assert detail.call_count == 2
    assert all(j.raw_json["detail_skipped"] and j.description_html is None for j in again.jobs)


def test_linkedin_cards():
    cards = parse_cards(page("linkedin_fibabanka.html"))
    assert len(cards) == 10
    assert all(c["id"].isdigit() and "linkedin.com/jobs/view/" in c["url"] for c in cards)


@respx.mock
async def test_linkedin_keeps_listed_software_and_stops_on_429(ctx):
    base = "https://www.linkedin.com"
    path = "/jobs-guest/jobs/api/seeMoreJobPostings/search"
    respx.get(f"{base}{path}", params={"keywords": "Fibabanka"}).mock(
        return_value=httpx.Response(200, text=page("linkedin_fibabanka.html"))
    )
    respx.get(f"{base}{path}", params={"keywords": "Odeabank"}).mock(return_value=httpx.Response(429))
    src = make_source("linkedin_guest:tr", base, {"search_path": path, "company_queries": ["Fibabanka", "Odeabank"],
                                                     "retry_after_429_seconds": 0})
    result = await LinkedinGuestConnector().fetch(src, ctx)
    assert not result.is_complete
    taxonomy = get_taxonomy()
    expected = [c for c in parse_cards(page("linkedin_fibabanka.html"))
                if classify(c["title"], "", None, taxonomy).is_software]
    assert [j.external_id for j in result.jobs] == [c["id"] for c in expected]
    assert result.jobs and all(j.raw_json["company_canonical"] for j in result.jobs)
    assert not any("Satış" in j.title for j in result.jobs)


def test_linkedin_detail():
    description = parse_detail(page("linkedin_detail.html"))
    assert "Türkiye Finans" in description
    assert "<li>Kıdem düzeyi: Uzman</li>" in description
    assert parse_detail("<html><body>yok</body></html>") is None


@respx.mock
async def test_linkedin_fetches_detail_once_and_stops_on_429(ctx):
    base = "https://www.linkedin.com"
    path = "/jobs-guest/jobs/api/seeMoreJobPostings/search"
    respx.get(f"{base}{path}", params={"keywords": "Fibabanka"}).mock(
        return_value=httpx.Response(200, text=page("linkedin_fibabanka.html"))
    )
    detail = respx.get(re.compile(re.escape(base) + r"/jobs-guest/jobs/api/jobPosting/\d+")).mock(
        return_value=httpx.Response(200, text=page("linkedin_detail.html"))
    )
    src = make_source("linkedin_guest:tr", base, {"search_path": path, "company_queries": ["Fibabanka"],
                                                     "fetch_detail": True})
    result = await LinkedinGuestConnector().fetch(src, ctx)
    assert result.jobs and all("Kıdem düzeyi" in j.description_html for j in result.jobs)
    first_calls = detail.call_count
    assert first_calls == len(result.jobs)

    ctx.known_ids = {result.jobs[0].external_id}
    detail.mock(return_value=httpx.Response(429))
    again = await LinkedinGuestConnector().fetch(src, ctx)
    assert again.jobs[0].raw_json["detail_skipped"] and again.jobs[0].description_html is None
    assert detail.call_count == first_calls + 2
    assert all(j.description_html is None for j in again.jobs[1:])
    assert "429" in again.warning


PHENOM_JOBS = [
    {"jobId": "110455", "title": "Yazılım Geliştirme Uzmanı (.NET)", "unit": "Allianz Turkey",
     "employingEntity": "Allianz Sigorta A.Ş.", "city": "ISTANBUL", "country": "Türkiye", "remote": "Hybrid working",
     "postedDate": "2026-11-20T10:07:16.000+0000", "applyUrl": "https://career5.successfactors.eu/careers?x=1",
     "descriptionTeaser": "Kısa metin"},
    {"jobId": "109226", "title": "Reconciliation Agent", "unit": "Allianz Partners", "employingEntity": "AWP Servis",
     "city": "Altunizade", "country": "Türkiye", "postedDate": "2026-11-20T10:00:00.000+0000"},
]
PHENOM_PAGE = ('<html><script>phApp.ddo = {"jobDetail": {"data": {"job": {"description": '
               '"<p>C# ve Angular ile geliştirme</p>"}}}}; phApp.experimentData = {};</script></html>')


@respx.mock
async def test_phenom_lists_country_jobs_and_skips_known_detail(ctx):
    base = "https://careers.allianz.com"
    search = respx.post(f"{base}/widgets").mock(return_value=httpx.Response(
        200, json={"refineSearch": {"totalHits": 2, "data": {"jobs": PHENOM_JOBS}}}))
    detail = respx.get(re.compile(re.escape(base) + r"/global/en/job/\d+")).mock(
        return_value=httpx.Response(200, text=PHENOM_PAGE))
    src = make_source("phenom:allianz-turkiye", base, {"site_path": "/global/en",
                                                        "selected_fields": {"country": ["Türkiye"]}})
    result = await PhenomConnector().fetch(src, ctx)
    body = json.loads(search.calls[0].request.content)
    assert body["selected_fields"] == {"country": ["Türkiye"]} and body["ddoKey"] == "refineSearch"
    assert result.is_complete and [j.external_id for j in result.jobs] == ["110455", "109226"]
    first = result.jobs[0]
    assert first.url == f"{base}/global/en/job/110455" and first.city == "Istanbul"
    assert "Angular" in first.description_html and first.posted_at.year == 2026
    assert first.raw_json["company_canonical"] == "allianz-sigorta"
    assert result.jobs[1].raw_json["company_canonical"] is None

    ctx.known_ids = {"110455", "109226"}
    again = await PhenomConnector().fetch(src, ctx)
    assert detail.call_count == 2
    assert all(j.raw_json["detail_skipped"] and j.description_html is None for j in again.jobs)


def test_phenom_job_page_without_ddo():
    assert parse_job_page("<html></html>") is None



@respx.mock
async def test_lever_keeps_country_jobs_with_description(ctx):
    rows = json.loads((Path(__file__).parent / "fixtures" / "lever" / "dreamgames.json").read_text(encoding="utf-8"))
    abroad = dict(rows[0], id="abroad-1", country="GB")
    respx.get("https://api.lever.co/v0/postings/dreamgames", params={"mode": "json"}).mock(
        return_value=httpx.Response(200, json=[*rows, abroad]))
    src = make_source("lever:dream-games", "https://api.lever.co", {"site": "dreamgames"}, "Dream Games")
    result = await LeverConnector().fetch(src, ctx)
    assert result.is_complete and len(result.jobs) == 3
    first = result.jobs[0]
    assert first.title == "Game Developer" and first.city == "Istanbul" and first.workplace_hint == "onsite"
    assert first.url.startswith("https://jobs.lever.co/dreamgames/") and first.posted_at.year >= 2021
    assert len(first.description_html) > 200 and first.company_name == "Dream Games"
    assert "abroad-1" not in {j.external_id for j in result.jobs}

@respx.mock
async def test_secretcv_selects_software_only(ctx):
    base = "https://www.secretcv.com"
    respx.get(re.compile(re.escape(base) + r"/is-ilanlari/.*")).mock(
        return_value=httpx.Response(200, text=page("secretcv_banka.html"))
    )
    respx.get(re.compile(re.escape(base) + r"/[^/]+/[^/]+-is-ilanlari-\d+")).mock(
        return_value=httpx.Response(200, text=page("secretcv_detail.html"))
    )
    cards = secretcv_cards(page("secretcv_banka.html"))
    assert len(cards) == 20
    src = make_source("secretcv:tr", base, {"sector_paths": ["/is-ilanlari/bankacilik-finans-is-ilanlari"]})
    result = await SecretcvConnector().fetch(src, ctx)
    taxonomy = get_taxonomy()
    assert result.is_complete
    assert all(classify(c["title"], "", None, taxonomy).is_software
               for c in cards if c["id"] in {j.external_id for j in result.jobs})
    assert not any(j.title.startswith("Kurumsal Saha Satış") for j in result.jobs)


def test_pagehash_ignores_clock_but_not_content():
    a, _ = content_hash("<html><body><nav>menü</nav><main>Duyuru 12 Mart 2026 saat 10:45</main></body></html>", None)
    b, _ = content_hash("<html><body><nav>başka menü</nav><main>Duyuru 12 Mart 2026 saat 11:02</main></body></html>",
                        None)
    c, _ = content_hash("<html><body><main>Duyuru 20 Nisan 2026 saat 10:45</main></body></html>", None)
    assert a == b and a != c


@respx.mock
async def test_secretcv_accepts_410_with_listing(ctx):
    base = "https://www.secretcv.com"
    respx.get(re.compile(re.escape(base) + r"/is-ilanlari/.*")).mock(
        return_value=httpx.Response(410, text=page("secretcv_banka_sorted.html"))
    )
    respx.get(re.compile(re.escape(base) + r"/[^/]+/[^/]+-is-ilanlari-\d+")).mock(
        return_value=httpx.Response(200, text=page("secretcv_detail.html"))
    )
    src = make_source("secretcv:tr", base, {"sector_paths": ["/is-ilanlari/bankacilik-finans-is-ilanlari"]})
    probe = await SecretcvConnector().probe(src, ctx)
    assert probe.ok and probe.item_count == 27
    result = await SecretcvConnector().fetch(src, ctx)
    assert result.is_complete
