"""Faz 1 connector'ları: kaydedilmiş gerçek yanıtlarla (tests/fixtures) ağsız testler."""

import json
import re
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
import respx

from jobwatch.config import get_settings
from jobwatch.connectors.base import CrawlContext
from jobwatch.connectors.ibtech import IbtechConnector
from jobwatch.connectors.icims import IcimsConnector, is_it_category
from jobwatch.connectors.oracle_hcm import OracleHcmConnector
from jobwatch.connectors.workday import WorkdayConnector, resolve_facets
from jobwatch.core.polite_client import PoliteClient

FIX = Path(__file__).parent / "fixtures"


def load(rel: str):
    return json.loads((FIX / rel).read_text(encoding="utf-8"))


def make_source(key, base_url, config, name="Test"):
    return SimpleNamespace(
        key=key, base_url=base_url, config_json=json.dumps(config),
        company=SimpleNamespace(name=name), rate_limit_per_sec=100.0,
    )


@pytest.fixture
async def ctx():
    async with PoliteClient(get_settings(), default_rate=100.0) as client:
        yield CrawlContext(client=client, settings=get_settings())


def test_resolve_facets_by_prefix():
    facets = load("workday/workday_ing_list.json")["facets"]
    applied = resolve_facets(facets, {"jobFamilyGroup": ["Tech", "Data"]})
    assert len(applied["jobFamilyGroup"]) == 2
    citi = load("workday/workday_citi_list.json")["facets"]
    assert "Country_and_Jurisdiction" in resolve_facets(citi, {"Country": ["Türkiye"]})


@respx.mock
async def test_workday_fetch(ctx):
    data = load("workday/workday_ing_list.json")
    base = "https://ing.wd3.myworkdayjobs.com"
    api = f"{base}/wday/cxs/ing/ICSGBLCOR"
    respx.post(f"{api}/jobs").mock(return_value=httpx.Response(200, json={**data, "total": len(data["jobPostings"])}))
    respx.get(re.compile(re.escape(api) + r"/job/.*")).mock(
        return_value=httpx.Response(200, json={"jobPostingInfo": {
            "title": "Backend Engineer", "jobDescription": "<p>Java, Kubernetes</p>",
            "location": "Istanbul", "startDate": "2026-11-20", "remoteType": "Hybrid",
            "jobReqId": "REQ-1", "externalUrl": f"{base}/ICSGBLCOR/job/x",
        }})
    )
    src = make_source("workday:ing", base, {"tenant": "ing", "site": "ICSGBLCOR", "search_text": "Istanbul",
                                            "facets": {"jobFamilyGroup": ["Tech", "Data"]},
                                            "category_hint_from_facet": True})
    result = await WorkdayConnector().fetch(src, ctx)
    assert result.is_complete
    assert len(result.jobs) == len(data["jobPostings"])
    job = result.jobs[0]
    assert job.category_hint == "IT" and job.workplace_hint == "hybrid" and job.description_html


@respx.mock
async def test_icims_fetch(ctx):
    data = load("icims/icims_axa_list.json")
    data["totalCount"] = len(data["jobs"])
    respx.get(re.compile(r"https://careers\.axa\.com/api/jobs.*")).mock(return_value=httpx.Response(200, json=data))
    src = make_source("icims:axa", "https://careers.axa.com", {"location": "Türkiye", "lang": "tr-TR"})
    result = await IcimsConnector().fetch(src, ctx)
    assert result.is_complete
    assert len(result.jobs) == len({j["data"]["req_id"] for j in data["jobs"]})
    assert all(j.description_html for j in result.jobs)
    assert is_it_category(["INFORMATION TECHNOLOGY"]) and not is_it_category(["CLAIMS AND ASSISTANCE"])


@respx.mock
async def test_ibtech_fetch(ctx):
    data = load("ibtech/ibtech_list.json")
    respx.get("https://ibtech.com.tr/api/HRApplication/GetJobOpportunityList").mock(
        return_value=httpx.Response(200, json=data)
    )
    src = make_source("ibtech", "https://ibtech.com.tr", {})
    result = await IbtechConnector().fetch(src, ctx)
    assert len(result.jobs) == len(data)
    assert all(j.category_hint == "IT" for j in result.jobs)
    assert "<li>" in result.jobs[0].description_html


@respx.mock
async def test_oracle_fetch(ctx):
    data = load("oracle/oracle_bupa_list.json")
    base = "https://elvh.fa.em2.oraclecloud.com"
    respx.get(re.compile(re.escape(base) + r".*recruitingCEJobRequisitions\?.*")).mock(
        return_value=httpx.Response(200, json=data)
    )
    respx.get(re.compile(re.escape(base) + r".*recruitingCEJobRequisitionDetails\?.*")).mock(
        return_value=httpx.Response(200, json={"items": [{"ExternalDescriptionStr": "<p>Açıklama</p>"}]})
    )
    src = make_source("oracle:bupa", base, {"site_number": "CX_2001"})
    result = await OracleHcmConnector().fetch(src, ctx)
    assert result.is_complete
    assert len(result.jobs) == data["items"][0]["TotalJobsCount"]
    assert result.jobs[0].url.endswith("/sites/CX_2001/job/801")
    assert result.jobs[0].description_html == "<p>Açıklama</p>"
