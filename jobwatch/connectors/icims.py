"""iCIMS / Jibe (AXA Türkiye): GET /api/jobs?location=Türkiye&page=N — açıklama listede gelir."""

from urllib.parse import quote

from jobwatch.connectors import register
from jobwatch.connectors.base import CrawlContext, parse_iso, probe_from_response, source_config
from jobwatch.core.models import ConnectorResult, ProbeResult, RawJob, SchemaExpectation
from jobwatch.core.text import fold
from jobwatch.db.models import Source

MAX_PAGES = 20
IT_CATEGORY_WORDS = ("information technology", "bilgi teknolojileri", "security", "guvenlik", "data", "veri", "digital", "dijital")


def is_it_category(names: list[str]) -> bool:
    folded = [fold(n) for n in names if n]
    return any(n == "it" or any(w in n for w in IT_CATEGORY_WORDS) for n in folded)


def _url(source: Source, cfg: dict, page: int) -> str:
    location = quote(cfg.get("location") or "Türkiye")
    lang = cfg.get("lang") or "tr-TR"
    return f"{source.base_url.rstrip('/')}{cfg.get('api_path', '/api/jobs')}?location={location}&page={page}&lang={lang}"


@register
class IcimsConnector:
    connector_type = "icims"
    kind = "JsonApi"
    expect = SchemaExpectation(min_items=0)

    async def probe(self, source: Source, ctx: CrawlContext) -> ProbeResult:
        response = await ctx.client.get(_url(source, source_config(source), 1), headers={"Accept": "application/json"})
        if response.status_code != 200:
            return probe_from_response(response)
        data = response.json()
        if "jobs" not in data:
            return ProbeResult(ok=False, http_status=200, outcome="schema_mismatch", note="jobs alanı yok")
        return ProbeResult(ok=True, http_status=200, item_count=data.get("totalCount"))

    async def fetch(self, source: Source, ctx: CrawlContext) -> ConnectorResult:
        cfg = source_config(source)
        seen: dict[str, dict] = {}
        total = None
        fetched = 0
        complete = False
        for page in range(1, MAX_PAGES + 1):
            response = await ctx.client.get(_url(source, cfg, page), headers={"Accept": "application/json"})
            response.raise_for_status()
            data = response.json()
            if total is None:
                total = data.get("totalCount") or 0
            batch = [j.get("data") or {} for j in data.get("jobs") or []]
            if not batch:
                complete = True
                break
            for d in batch:
                req = str(d.get("req_id") or d.get("slug"))
                # Aynı ilan farklı dillerde gelebilir; Türkçe sürüm öncelikli.
                if req not in seen or (d.get("language") or "").startswith("tr"):
                    seen[req] = d
            fetched += len(batch)
            if fetched >= total:
                complete = True
                break

        jobs: list[RawJob] = []
        for req, d in seen.items():
            if (d.get("country_code") or "TR") != "TR":
                continue
            categories = [c.get("name", "") for c in d.get("categories") or []]
            slug = d.get("slug") or req
            jobs.append(RawJob(
                external_id=req,
                title=d.get("title") or "",
                url=f"{source.base_url.rstrip('/')}/careers-home/jobs/{slug}?lang={d.get('language') or 'tr-tr'}",
                apply_url=d.get("apply_url"),
                company_name=d.get("hiring_organization") or (source.company.name if source.company else None),
                city=(d.get("city") or "").title() or d.get("short_location"),
                posted_at=parse_iso(d.get("posted_date")),
                description_html=d.get("description"),
                category_hint="IT" if is_it_category(categories) else None,
                raw_json={"categories": categories, "language": d.get("language")},
            ))
        return ConnectorResult(jobs=jobs, is_complete=complete, legitimate_zero=complete and not jobs)
