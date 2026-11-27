"""Jooble REST API (Bölüm 7.2, P1 yedek toplayıcı): POST https://jooble.org/api/<key> {keywords, location}.
16 anahtar kelime + 13 şirket adı sorgusu; sonuç `company` alanıyla 79'luk listeye ya da sektör sözcüklerine
göre süzülür; açıklama kısaltılmış geldiği için güven tavanı 0.75 (crawl katmanında)."""

import hashlib

from jobwatch.connectors import register
from jobwatch.connectors.base import CrawlContext, parse_iso, probe_from_response, source_config
from jobwatch.core.models import ConnectorResult, ProbeResult, RawJob, SchemaExpectation
from jobwatch.pipeline.classify import get_taxonomy
from jobwatch.pipeline.company_match import has_sector_word, match_company


def _api_url(source, ctx: CrawlContext) -> str | None:
    key = ctx.settings.jooble_api_key
    if not key:
        return None
    return f"{(source.base_url or 'https://jooble.org/api/').rstrip('/')}/{key}"


def _external_id(job: dict) -> str:
    if job.get("id"):
        return str(job["id"])
    return hashlib.sha1((job.get("link") or job.get("title") or "").encode("utf-8")).hexdigest()[:16]


@register
class JoobleConnector:
    connector_type = "jooble"
    kind = "Aggregator"
    expect = SchemaExpectation(min_items=0)

    async def _query(self, url: str, keywords: str, location: str, ctx: CrawlContext):
        return await ctx.client.post(
            url, json={"keywords": keywords, "location": location}, headers={"Content-Type": "application/json"},
            retry=True,
        )

    async def probe(self, source, ctx: CrawlContext) -> ProbeResult:
        url = _api_url(source, ctx)
        if url is None:
            return ProbeResult(ok=False, outcome="forbidden", note="JOOBLE_API_KEY .env'de boş")
        cfg = source_config(source)
        response = await self._query(url, "yazılım banka", cfg.get("location", "Türkiye"), ctx)
        if response.status_code != 200:
            return probe_from_response(response)
        data = response.json()
        if "jobs" not in data:
            return ProbeResult(ok=False, http_status=200, outcome="schema_mismatch", note="'jobs' alanı yok")
        return ProbeResult(ok=True, http_status=200, item_count=len(data["jobs"]))

    async def fetch(self, source, ctx: CrawlContext) -> ConnectorResult:
        url = _api_url(source, ctx)
        if url is None:
            return ConnectorResult(is_complete=False, warning="JOOBLE_API_KEY yok")
        cfg = source_config(source)
        location = cfg.get("location", "Türkiye")
        sector_words = get_taxonomy().sector_words
        budget = int(cfg.get("daily_query_budget", 60))
        queries = [(k, False) for k in cfg.get("keywords", [])] + [(c, True) for c in cfg.get("company_queries", [])]
        jobs: dict[str, RawJob] = {}
        complete = True
        for keywords, is_company_query in queries[:budget]:
            response = await self._query(url, keywords, location, ctx)
            if response.status_code != 200:
                complete = False
                if response.status_code in (401, 403, 429):
                    break
                continue
            for job in response.json().get("jobs", []):
                company = job.get("company") or ""
                matched = match_company(company)
                if is_company_query and not matched:
                    continue
                if not matched and not has_sector_word(company, sector_words):
                    continue
                external_id = _external_id(job)
                if external_id in jobs or not job.get("link"):
                    continue
                jobs[external_id] = RawJob(
                    external_id=external_id,
                    title=job.get("title") or "",
                    url=job["link"],
                    company_name=matched[1] if matched else company,
                    city=job.get("location"),
                    posted_at=parse_iso((job.get("updated") or "")[:19]),
                    description_html=job.get("snippet"),
                    salary_hint=job.get("salary") or None,
                    raw_json={
                        "company_raw": company,
                        "company_canonical": matched[0] if matched else None,
                        "jooble_source": job.get("source"),
                        "query": keywords,
                    },
                )
        return ConnectorResult(jobs=list(jobs.values()), is_complete=complete, legitimate_zero=True)
