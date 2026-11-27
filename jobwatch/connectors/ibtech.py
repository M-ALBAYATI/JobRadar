"""IBTech (QNB teknoloji iştiraki): GET /api/HRApplication/GetJobOpportunityList — tüm alanlar listede."""

from html import escape

from jobwatch.connectors import register
from jobwatch.connectors.base import CrawlContext, parse_iso, probe_from_response, source_config
from jobwatch.core.models import ConnectorResult, ProbeResult, RawJob, SchemaExpectation
from jobwatch.core.text import fold
from jobwatch.db.models import Source

SECTIONS = (
    ("NOTICE_DESCRIPTION", None),
    ("JOB_DESCRIPTION", "İş Tanımı"),
    ("EDUCATION_INFORMATION", "Aranan Nitelikler"),
    ("PERSONAL_CHARACTERISTIC", "Kişisel Özellikler"),
)


def build_description(item: dict) -> str:
    html = []
    for key, heading in SECTIONS:
        value = item.get(key)
        if not value:
            continue
        if heading:
            html.append(f"<h3>{heading}</h3>")
        if isinstance(value, list):
            items = [v.get("ITEM_VALUE") for v in value if v.get("ITEM_VALUE")]
            if items:
                html.append("<ul>" + "".join(f"<li>{escape(str(v))}</li>" for v in items) + "</ul>")
        else:
            html.append(f"<p>{escape(str(value))}</p>")
    if item.get("EXPERIENCE"):
        html.append(f"<p>Deneyim: {escape(str(item['EXPERIENCE']))} yıl</p>")
    return "\n".join(html)


def _workplace(value: str | None) -> str | None:
    v = fold(value or "")
    if "hibrit" in v or "hybrid" in v:
        return "hybrid"
    if "uzaktan" in v or "remote" in v:
        return "remote"
    if "ofis" in v or "yerinde" in v:
        return "onsite"
    return None


@register
class IbtechConnector:
    connector_type = "ibtech"
    kind = "JsonApi"
    expect = SchemaExpectation(min_items=0)

    def _url(self, source: Source) -> str:
        cfg = source_config(source)
        return f"{source.base_url.rstrip('/')}{cfg.get('list_path', '/api/HRApplication/GetJobOpportunityList')}"

    async def probe(self, source: Source, ctx: CrawlContext) -> ProbeResult:
        response = await ctx.client.get(self._url(source), headers={"Accept": "application/json"})
        if response.status_code != 200:
            return probe_from_response(response)
        data = response.json()
        if not isinstance(data, list):
            return ProbeResult(ok=False, http_status=200, outcome="schema_mismatch", note="liste bekleniyordu")
        return ProbeResult(ok=True, http_status=200, item_count=len(data))

    async def fetch(self, source: Source, ctx: CrawlContext) -> ConnectorResult:
        response = await ctx.client.get(self._url(source), headers={"Accept": "application/json"})
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, list):
            return ConnectorResult(is_complete=False, structure_suspect=True, warning="liste bekleniyordu")
        jobs = [
            RawJob(
                external_id=str(item["OID"]),
                title=item.get("POSITION") or "",
                url=f"{source.base_url.rstrip('/')}/career#ilan-{item['OID']}",
                company_name=source.company.name if source.company else "IBTech",
                city=item.get("LOCATION"),
                posted_at=parse_iso(item.get("PPN_DATE")),
                description_html=build_description(item),
                workplace_hint=_workplace(item.get("MANNER_OF_WORK")),
                category_hint="IT",
                raw_json={"team": item.get("TEAM"), "experience": item.get("EXPERIENCE")},
            )
            for item in data
            if item.get("OID") is not None and item.get("PUBLISH", True) and item.get("STATUS", True)
        ]
        return ConnectorResult(jobs=jobs, is_complete=True, legitimate_zero=not jobs)
