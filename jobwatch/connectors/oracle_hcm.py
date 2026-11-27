"""Oracle Recruiting Cloud (Bupa Acıbadem): kimliksiz hcmRestApi liste + ilan detayı."""

from loguru import logger

from jobwatch.connectors import register
from jobwatch.connectors.base import CrawlContext, parse_iso, probe_from_response, source_config
from jobwatch.core.models import ConnectorResult, ProbeResult, RawJob, SchemaExpectation
from jobwatch.db.models import Source

API = "/hcmRestApi/resources/latest"
PAGE_SIZE = 50
MAX_PAGES = 10
WORKPLACE = {"ORA_REMOTE": "remote", "ORA_HYBRID": "hybrid", "ORA_ON_SITE": "onsite"}


def _list_url(source: Source, site: str, offset: int, limit: int) -> str:
    return (
        f"{source.base_url.rstrip('/')}{API}/recruitingCEJobRequisitions?onlyData=true"
        f"&expand=requisitionList.secondaryLocations"
        f"&finder=findReqs;siteNumber={site},limit={limit},offset={offset},sortBy=POSTING_DATES_DESC"
    )


def _detail_url(source: Source, site: str, req_id: str) -> str:
    return (
        f"{source.base_url.rstrip('/')}{API}/recruitingCEJobRequisitionDetails?onlyData=true&expand=all"
        f"&finder=ById;Id=%22{req_id}%22,siteNumber={site}"
    )


@register
class OracleHcmConnector:
    connector_type = "oracle_hcm"
    kind = "JsonApi"
    expect = SchemaExpectation(min_items=0)

    async def probe(self, source: Source, ctx: CrawlContext) -> ProbeResult:
        site = source_config(source).get("site_number", "CX_1")
        response = await ctx.client.get(_list_url(source, site, 0, 1), headers={"Accept": "application/json"})
        if response.status_code != 200:
            return probe_from_response(response)
        items = response.json().get("items") or []
        if not items or "requisitionList" not in items[0]:
            return ProbeResult(ok=False, http_status=200, outcome="schema_mismatch", note="items/requisitionList yok")
        return ProbeResult(ok=True, http_status=200, item_count=items[0].get("TotalJobsCount"))

    async def fetch(self, source: Source, ctx: CrawlContext) -> ConnectorResult:
        site = source_config(source).get("site_number", "CX_1")
        reqs: list[dict] = []
        total = None
        for page in range(MAX_PAGES):
            response = await ctx.client.get(
                _list_url(source, site, page * PAGE_SIZE, PAGE_SIZE), headers={"Accept": "application/json"}
            )
            response.raise_for_status()
            items = response.json().get("items") or []
            if not items:
                break
            if total is None:
                total = items[0].get("TotalJobsCount") or 0
            batch = items[0].get("requisitionList") or []
            reqs.extend(batch)
            if not batch or len(reqs) >= total:
                break
        complete = total is not None and len(reqs) >= total

        jobs: list[RawJob] = []
        lang = "tr"
        for r in reqs:
            req_id = str(r.get("Id"))
            detail: dict = {}
            response = await ctx.client.get(_detail_url(source, site, req_id), headers={"Accept": "application/json"})
            if response.status_code == 200:
                detail = (response.json().get("items") or [{}])[0]
            else:
                logger.warning("{}: detay {} -> {}", source.key, req_id, response.status_code)
                complete = False
            parts = [detail.get(k) for k in ("ExternalDescriptionStr", "ExternalResponsibilitiesStr", "ExternalQualificationsStr")]
            description = "\n".join(p for p in parts if p) or r.get("ShortDescriptionStr")
            jobs.append(RawJob(
                external_id=req_id,
                title=r.get("Title") or "",
                url=f"{source.base_url.rstrip('/')}/hcmUI/CandidateExperience/{lang}/sites/{site}/job/{req_id}",
                company_name=source.company.name if source.company else None,
                city=r.get("PrimaryLocation"),
                posted_at=parse_iso(r.get("PostedDate")),
                valid_through=parse_iso(r.get("PostingEndDate") or detail.get("ExternalPostedEndDate")),
                description_html=description,
                workplace_hint=WORKPLACE.get(r.get("WorkplaceTypeCode") or ""),
                raw_json={"list": r},
            ))
        return ConnectorResult(jobs=jobs, is_complete=complete, legitimate_zero=complete and not jobs)
