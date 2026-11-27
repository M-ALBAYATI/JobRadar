"""Workday CXS (ING, Citi): POST .../wday/cxs/{tenant}/{site}/jobs + ilan başına detay GET."""

from loguru import logger

from jobwatch.connectors import register
from jobwatch.connectors.base import CrawlContext, parse_iso, probe_from_response, source_config
from jobwatch.core.models import ConnectorResult, ProbeResult, RawJob, SchemaExpectation
from jobwatch.core.text import fold
from jobwatch.db.models import Source

PAGE_SIZE = 20
MAX_PAGES = 10
REMOTE_MAP = {"remote": "remote", "hybrid": "hybrid", "on-site": "onsite", "onsite": "onsite"}


def _api(source: Source, cfg: dict) -> str:
    return f"{source.base_url.rstrip('/')}/wday/cxs/{cfg['tenant']}/{cfg['site']}"


def resolve_facets(facets: list[dict], wanted: dict[str, list[str]]) -> dict[str, list[str]]:
    """config {"Country": ["Türkiye"]} -> {"Country_and_Jurisdiction": ["<id>"]}.

    Parametre adı önekle, değer adı önekle (katlanmış) eşlenir; Workday facet id'leri kiracıya özeldir.
    """
    applied: dict[str, list[str]] = {}
    for key, names in (wanted or {}).items():
        for facet in facets:
            param = facet.get("facetParameter", "")
            if not fold(param).replace(" ", "_").startswith(fold(key).replace(" ", "_")):
                continue
            ids = [
                v["id"]
                for v in facet.get("values", [])
                if "id" in v and any(fold(v.get("descriptor", "")).startswith(fold(n)) for n in names)
            ]
            if ids:
                applied[param] = ids
    return applied


@register
class WorkdayConnector:
    connector_type = "workday"
    kind = "JsonApi"
    expect = SchemaExpectation(min_items=0)

    async def _list(self, ctx: CrawlContext, url: str, body: dict):
        return await ctx.client.post(url, json=body, retry=True, headers={"Accept": "application/json"})

    async def probe(self, source: Source, ctx: CrawlContext) -> ProbeResult:
        cfg = source_config(source)
        body = {"appliedFacets": {}, "limit": 1, "offset": 0, "searchText": cfg.get("search_text") or ""}
        response = await self._list(ctx, f"{_api(source, cfg)}/jobs", body)
        if response.status_code != 200:
            return probe_from_response(response)
        data = response.json()
        if "jobPostings" not in data or "facets" not in data:
            return ProbeResult(ok=False, http_status=200, outcome="schema_mismatch", note="jobPostings/facets yok")
        return ProbeResult(ok=True, http_status=200, item_count=data.get("total"))

    async def fetch(self, source: Source, ctx: CrawlContext) -> ConnectorResult:
        cfg = source_config(source)
        api = _api(source, cfg)
        search = cfg.get("search_text") or ""
        first = await self._list(ctx, f"{api}/jobs", {"appliedFacets": {}, "limit": 1, "offset": 0, "searchText": search})
        first.raise_for_status()
        applied = resolve_facets(first.json().get("facets", []), cfg.get("facets") or {})
        if cfg.get("facets") and not applied:
            return ConnectorResult(is_complete=False, structure_suspect=True, warning=f"facet çözülemedi: {cfg.get('facets')}")
        hint = "IT" if cfg.get("category_hint_from_facet") and applied.get("jobFamilyGroup") else None

        postings: list[dict] = []
        total = None
        for page in range(MAX_PAGES):
            body = {"appliedFacets": applied, "limit": PAGE_SIZE, "offset": page * PAGE_SIZE, "searchText": search}
            response = await self._list(ctx, f"{api}/jobs", body)
            response.raise_for_status()
            data = response.json()
            if total is None:
                total = data.get("total") or 0
            batch = data.get("jobPostings") or []
            postings.extend(batch)
            if not batch or len(postings) >= total:
                break
        complete = total is not None and len(postings) >= total

        jobs: list[RawJob] = []
        for p in postings:
            path = p.get("externalPath")
            if not path:
                continue
            info: dict = {}
            detail = await ctx.client.get(f"{api}{path}", headers={"Accept": "application/json"})
            if detail.status_code == 200:
                info = detail.json().get("jobPostingInfo") or {}
            else:
                logger.warning("{}: detay {} -> {}", source.key, path, detail.status_code)
                complete = False
            ext_id = info.get("jobReqId") or (p.get("bulletFields") or [path])[0]
            jobs.append(RawJob(
                external_id=str(ext_id),
                title=info.get("title") or p.get("title") or "",
                url=info.get("externalUrl") or f"{source.base_url.rstrip('/')}/{cfg['site']}{path}",
                company_name=source.company.name if source.company else None,
                city=info.get("location") or p.get("locationsText"),
                posted_at=parse_iso(info.get("startDate")),
                valid_through=parse_iso(info.get("endDate")),
                description_html=info.get("jobDescription"),
                workplace_hint=REMOTE_MAP.get(fold(info.get("remoteType") or "")),
                category_hint=hint,
                raw_json={"list": p, "detail_keys": sorted(info.keys())},
            ))
        return ConnectorResult(jobs=jobs, is_complete=complete, legitimate_zero=complete and not jobs)
