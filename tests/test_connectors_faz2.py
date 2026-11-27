"""Faz 2 connector'ları: kaydedilmiş gerçek sayfalarla (tests/fixtures, 28.11.2026) ağsız testler."""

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
from jobwatch.connectors.garanti import GarantiConnector, _page_cache, parse_favorites
from jobwatch.connectors.hrpeak import HrpeakConnector
from jobwatch.connectors.kariyernet import (
    DEFAULT_SELECTORS,
    KariyernetConnector,
    parse_cards,
    parse_relative,
)
from jobwatch.connectors.katilbize import KatilbizeConnector
from jobwatch.core.polite_client import PoliteClient
from jobwatch.pipeline.company_match import match_company

FIX = Path(__file__).parent / "fixtures"


def page(rel: str) -> str:
    return (FIX / rel).read_text(encoding="utf-8")


def make_source(key, base_url, config, name="Test", connector_type="x"):
    return SimpleNamespace(
        key=key, base_url=base_url, config_json=json.dumps(config), connector_type=connector_type,
        company=SimpleNamespace(name=name), rate_limit_per_sec=100.0,
    )


@pytest.fixture
async def ctx():
    async with PoliteClient(get_settings(), default_rate=100.0) as client:
        yield CrawlContext(client=client, settings=get_settings())


@respx.mock
async def test_garanti_company_filter_and_detail(ctx):
    _page_cache.clear()
    base = "https://kariyer.garantibbva.com.tr"
    respx.get(f"{base}/tum-kariyer-firsatlari").mock(return_value=httpx.Response(200, text=page("garanti/list.html")))
    respx.get(re.compile(re.escape(base) + r"/ilan/.*")).mock(
        return_value=httpx.Response(200, text=page("garanti/detail.html"))
    )
    all_items = parse_favorites(page("garanti/list.html"))
    tech = make_source("g:04", base, {"page_path": "/tum-kariyer-firsatlari", "company_id": "04"})
    result = await GarantiConnector().fetch(tech, ctx)
    assert len(result.jobs) == sum(1 for i in all_items if i["companyId"] == "04")
    assert all(j.external_id.startswith("R") for j in result.jobs)
    emeklilik = make_source("g:14", base, {"page_path": "/tum-kariyer-firsatlari", "company_id": "14"})
    job = (await GarantiConnector().fetch(emeklilik, ctx)).jobs[0]
    assert job.title == "Birikim ve Güvence Uzmanı - İstanbul"
    assert "Aranan Nitelikler" in job.description_html and job.valid_through is not None


@respx.mock
async def test_hrpeak_list_detail_and_zero(ctx):
    base = "https://join.architecht.com"
    respx.get(f"{base}/jobs").mock(return_value=httpx.Response(200, text=page("hrpeak/list.html")))
    respx.get(re.compile(re.escape(base) + r"/\w+\.job")).mock(
        return_value=httpx.Response(200, text=page("hrpeak/detail.html"))
    )
    src = make_source("hrpeak:architecht", base, {"list_path": "/jobs"})
    result = await HrpeakConnector().fetch(src, ctx)
    assert result.is_complete and len(result.jobs) == 3
    job = next(j for j in result.jobs if j.title.startswith("IT Audit"))
    assert job.workplace_hint == "Hibrit" and "<li>" in job.description_html
    assert job.posted_at == datetime(2026, 11, 25)

    zero_base = "https://ziraatteknoloji.hrpeak.com"
    respx.get(f"{zero_base}/jobs").mock(return_value=httpx.Response(200, text=page("hrpeak/list_zero.html")))
    zero = await HrpeakConnector().fetch(make_source("hrpeak:zt", zero_base, {}), ctx)
    assert zero.legitimate_zero and not zero.jobs and not zero.structure_suspect


@respx.mock
async def test_hrpeak_skips_known_detail(ctx):
    base = "https://join.architecht.com"
    respx.get(f"{base}/jobs").mock(return_value=httpx.Response(200, text=page("hrpeak/list.html")))
    detail = respx.get(re.compile(re.escape(base) + r"/\w+\.job")).mock(
        return_value=httpx.Response(200, text=page("hrpeak/detail.html"))
    )
    ctx.known_ids = {"jk5tw9ybp3fawtm7cyejmpf5m3", "vk765hhqdlwmw683ccmga5pc4z", "emsmagxbwnkty2zv52gnygw5x3"}
    result = await HrpeakConnector().fetch(make_source("hrpeak:a", base, {}), ctx)
    assert detail.call_count == 0
    assert all(j.raw_json == {"detail_skipped": True} for j in result.jobs)


@respx.mock
async def test_katilbize_paging(ctx):
    base = "https://www.katilbize.com"
    list_url = f"{base}/w/kt/ilan/site.aspx"
    respx.get(list_url, params={"p": "1"}).mock(return_value=httpx.Response(200, text=page("katilbize/list_p2.html")))
    respx.get(list_url).mock(return_value=httpx.Response(200, text=page("katilbize/list_p1.html")))
    respx.get(re.compile(re.escape(base) + r"/\w+\.JOB")).mock(
        return_value=httpx.Response(200, text=page("katilbize/detail.html"))
    )
    src = make_source("katilbize:kt", "https://katilbize.com", {"list_path": "/w/kt/ilan/site.aspx", "page_param": "p"})
    result = await KatilbizeConnector().fetch(src, ctx)
    assert result.is_complete and len(result.jobs) == 22
    konya = next(j for j in result.jobs if j.title == "Bankada Kampüs - Konya Şubeleri")
    assert konya.city == "Konya" and konya.posted_at == datetime(2026, 10, 1)
    assert all(j.description_html for j in result.jobs)


def test_kariyernet_cards_and_dates():
    cards = parse_cards(page("kariyernet/sektor_bankacilik.html"), DEFAULT_SELECTORS)
    assert len(cards) == 53
    assert all(c["id"].isdigit() and c["href"].startswith("/is-ilani/") for c in cards)
    current = datetime(2026, 11, 28, 6, 30)
    assert parse_relative("58 gün", current) == datetime(2026, 10, 1, 6, 30)
    assert parse_relative("3 saat", current) == datetime(2026, 11, 28, 3, 30)
    assert parse_relative("Son gün", current) is None


@respx.mock
async def test_kariyernet_selects_software_and_budget(ctx):
    base = "https://www.kariyer.net"
    listing = respx.get(re.compile(re.escape(base) + r"/is-ilanlari/bankacilik.*")).mock(
        return_value=httpx.Response(200, text=page("kariyernet/sektor_bankacilik.html"))
    )
    respx.get(re.compile(re.escape(base) + r"/is-ilani/.*")).mock(
        return_value=httpx.Response(200, text=page("kariyernet/detail.html"))
    )
    src = make_source("kariyernet_search:tr", base, {
        "sector_paths": ["/is-ilanlari/bankacilik"], "page_param": "cp", "max_pages_per_sector": 3,
        "max_pages_per_day": 5,
    }, connector_type="kariyernet_sector")
    connector = KariyernetConnector()
    assert (await connector.probe(src, ctx)).ok
    result = await connector.fetch(src, ctx)
    # Aynı sayfa ikinci kez gelince yeni kart yok -> sayfalama durur; probe'un sayfası yeniden çekilmez.
    assert listing.call_count == 2
    assert [j.title for j in result.jobs] == ["Coğrafi Bilgi Sistemleri (Cbs) - We Plus"]
    job = result.jobs[0]
    assert job.company_name == "Türkiye Finans" and job.raw_json["company_canonical"] == "turkiye-finans"
    assert job.description_html and "job-detail-qualifications" in job.description_html


@respx.mock
async def test_kariyernet_blocked(ctx):
    base = "https://www.kariyer.net"
    respx.get(re.compile(re.escape(base) + r"/is-ilanlari/.*")).mock(
        return_value=httpx.Response(403, text="<html>Access denied px-captcha</html>")
    )
    src = make_source("k", base, {"sector_paths": ["/is-ilanlari/bankacilik"]}, connector_type="kariyernet_sector")
    probe = await KariyernetConnector().probe(src, ctx)
    assert not probe.ok and probe.outcome == "challenge"


def test_company_match():
    assert match_company("Türk Ekonomi Bankası A.Ş.") == ("teb", "TEB")
    assert match_company("QNB FİNANSBANK")[0] == "qnb"
    assert match_company("QNB Sigorta")[0] == "qnb-sigorta"
    assert match_company("AKSİGORTA A.Ş.")[0] == "aksigorta"
    assert match_company("ANADOLU BİRLİK SİGORTA ARACILIK HİZMETLERİ LİMİTED ŞİRKETİ") is None
    assert match_company("Gizli Firma") is None
    assert match_company("TUSAŞ - Türk Havacılık ve Uzay Sanayii A.Ş.")[0] == "tusas"
    assert match_company("Huawei Telekomünikasyon Dış Ticaret Ltd. Şti.")[0] == "huawei-turkiye"
    assert match_company("Trendyol Group")[0] == "trendyol"
    assert match_company("Getir Finans")[0] == "getir-finans"
    assert match_company("Paycell") is None
