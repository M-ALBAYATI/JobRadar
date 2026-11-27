"""Lever ilan sayfaları (iyzico, Midas, Dream Games): herkese açık GET /v0/postings/{site}?mode=json bütün ilanları
açıklamasıyla tek yanıtta döner, ayrı detay isteği gerekmez. Yalnız config'teki ülkelerin (varsayılan TR) ilanları
alınır."""

from datetime import datetime

from jobwatch.connectors import register
from jobwatch.connectors.base import CrawlContext, probe_from_response, source_config
from jobwatch.core.models import ConnectorResult, ProbeResult, RawJob, SchemaExpectation


def posting_html(row: dict) -> str:
    parts = [row.get("description") or ""]
    for block in row.get("lists") or []:
        parts.append(f"<h3>{block.get('text') or ''}</h3><ul>{block.get('content') or ''}</ul>")
    parts.append(row.get("additional") or "")
    return "".join(parts)


def posted_at(row: dict) -> datetime | None:
    created = row.get("createdAt")
    if not created:
        return None
    return datetime.fromtimestamp(created / 1000).replace(microsecond=0)


@register
class LeverConnector:
    connector_type = "lever"
    kind = "JsonApi"
    expect = SchemaExpectation(min_items=0)

    def _url(self, source) -> str:
        return f"{source.base_url.rstrip('/')}/v0/postings/{source_config(source)['site']}"

    async def probe(self, source, ctx: CrawlContext) -> ProbeResult:
        response = await ctx.client.get(self._url(source), params={"mode": "json"})
        if response.status_code != 200:
            return probe_from_response(response)
        try:
            rows = response.json()
        except ValueError:
            return ProbeResult(ok=False, http_status=200, outcome="schema_mismatch", note="JSON değil")
        return ProbeResult(ok=True, http_status=200, item_count=len(rows))

    async def fetch(self, source, ctx: CrawlContext) -> ConnectorResult:
        countries = set(source_config(source).get("countries", ["TR"]))
        response = await ctx.client.get(self._url(source), params={"mode": "json"}, retry=True)
        if response.status_code != 200:
            return ConnectorResult(is_complete=False, warning=f"HTTP {response.status_code}")
        try:
            rows = response.json()
        except ValueError:
            return ConnectorResult(is_complete=False, structure_suspect=True, warning="yanıt JSON değil")
        if not isinstance(rows, list):
            return ConnectorResult(is_complete=False, structure_suspect=True, warning="yanıt liste değil")
        jobs = []
        for row in rows:
            if row.get("country") not in countries or not row.get("id") or not row.get("text"):
                continue
            categories = row.get("categories") or {}
            location = categories.get("location") or ""
            jobs.append(RawJob(
                external_id=row["id"],
                title=row["text"],
                url=row.get("hostedUrl") or f"https://jobs.lever.co/{source_config(source)['site']}/{row['id']}",
                apply_url=row.get("applyUrl"),
                company_name=source.company.name if source.company else None,
                city=location.split(",")[0].strip() or None,
                posted_at=posted_at(row),
                description_html=posting_html(row),
                workplace_hint=row.get("workplaceType"),
                raw_json={"team": categories.get("team"), "department": categories.get("department"),
                          "commitment": categories.get("commitment")},
            ))
        return ConnectorResult(jobs=jobs, is_complete=True, legitimate_zero=True,
                               warning=f"{len(rows)} ilan, {len(jobs)} tanesi {'/'.join(sorted(countries))}")
