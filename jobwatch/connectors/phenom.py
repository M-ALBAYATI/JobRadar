"""Phenom kariyer portalları (ör. careers.allianz.com): sayfanın kendi arama çağrısı POST /widgets (refineSearch) ülke
süzgeciyle ilan listesini JSON döner; açıklama ilan sayfasındaki phApp.ddo.jobDetail'dedir. Açıklaması kayıtlı ilanların
sayfası yeniden açılmaz. Şirket her ilanda employingEntity / unit alanından eşleştirilir (kaynağın şirketi yoktur)."""

import json
import re

from jobwatch.connectors import register
from jobwatch.connectors.base import CrawlContext, parse_iso, probe_from_response, source_config
from jobwatch.core.models import ConnectorResult, ProbeResult, RawJob, SchemaExpectation
from jobwatch.pipeline.company_match import match_company

DDO_RE = re.compile(r"phApp\.ddo\s*=\s*(\{.*?\});\s*phApp", re.DOTALL)


def search_body(cfg: dict, start: int, size: int) -> dict:
    return {
        "lang": cfg.get("lang", "en_global"), "deviceType": "desktop", "country": cfg.get("country", "global"),
        "pageName": "search-results", "ddoKey": "refineSearch", "sortBy": "", "subsearch": "", "from": start,
        "jobs": True, "counts": True, "all_fields": list(cfg.get("selected_fields", {})), "size": size,
        "clearAll": False, "jdsource": "facets", "isSliderEnable": False, "pageId": cfg.get("page_id", "page20"),
        "siteType": "external", "keywords": cfg.get("keywords", ""), "global": True,
        "selected_fields": cfg.get("selected_fields", {}),
    }


def parse_search(payload: dict) -> tuple[list[dict], int]:
    block = payload.get("refineSearch") or {}
    return (block.get("data") or {}).get("jobs") or [], int(block.get("totalHits") or 0)


def parse_job_page(page: str) -> str | None:
    match = DDO_RE.search(page)
    if not match:
        return None
    job = ((json.loads(match.group(1)).get("jobDetail") or {}).get("data") or {}).get("job") or {}
    return job.get("description")


@register
class PhenomConnector:
    connector_type = "phenom"
    kind = "JsonApi"
    expect = SchemaExpectation(min_items=0)

    def _headers(self, source) -> dict:
        base = source.base_url.rstrip("/")
        return {"Content-Type": "application/json", "Origin": base,
                "Referer": f"{base}{source_config(source).get('site_path', '/global/en')}/search-results"}

    async def _search(self, source, ctx: CrawlContext, start: int, size: int):
        body = json.dumps(search_body(source_config(source), start, size), ensure_ascii=False)
        return await ctx.client.post(f"{source.base_url.rstrip('/')}/widgets", content=body.encode("utf-8"),
                                     headers=self._headers(source), retry=True)

    async def probe(self, source, ctx: CrawlContext) -> ProbeResult:
        response = await self._search(source, ctx, 0, 1)
        if response.status_code != 200:
            return probe_from_response(response)
        try:
            _, total = parse_search(response.json())
        except ValueError:
            return ProbeResult(ok=False, http_status=200, outcome="schema_mismatch", note="JSON değil")
        return ProbeResult(ok=True, http_status=200, item_count=total)

    async def fetch(self, source, ctx: CrawlContext) -> ConnectorResult:
        cfg = source_config(source)
        size = cfg.get("page_size", 50)
        base = source.base_url.rstrip("/")
        rows: list[dict] = []
        start, total = 0, None
        while total is None or start < total:
            response = await self._search(source, ctx, start, size)
            if response.status_code != 200:
                return ConnectorResult(is_complete=False, warning=f"arama HTTP {response.status_code}")
            try:
                page, total = parse_search(response.json())
            except ValueError:
                return ConnectorResult(is_complete=False, structure_suspect=True, warning="arama yanıtı JSON değil")
            if not page:
                break
            rows.extend(page)
            start += size
        jobs = []
        complete = True
        for row in rows:
            external_id = str(row.get("jobId") or row.get("reqId") or "")
            if not external_id or not row.get("title"):
                continue
            url = f"{base}{cfg.get('site_path', '/global/en')}/job/{external_id}"
            matched = match_company(row.get("employingEntity")) or match_company(row.get("unit"))
            raw_json = {"unit": row.get("unit"), "employing_entity": row.get("employingEntity"),
                        "category": row.get("multi_category"), "company_canonical": matched[0] if matched else None}
            description = None
            if external_id in ctx.known_ids:
                raw_json["detail_skipped"] = True
            else:
                detail = await ctx.client.get(url)
                if detail.status_code == 200:
                    description = parse_job_page(detail.text)
                if description is None:
                    complete = False
                    description = row.get("descriptionTeaser")
            jobs.append(RawJob(
                external_id=external_id,
                title=row["title"],
                url=url,
                apply_url=row.get("applyUrl"),
                company_name=matched[1] if matched else (row.get("employingEntity") or row.get("unit")),
                city=(row.get("city") or "").title() or None,
                posted_at=parse_iso(row.get("postedDate")),
                description_html=description,
                workplace_hint=row.get("remote"),
                raw_json=raw_json,
            ))
        return ConnectorResult(jobs=jobs, is_complete=complete, legitimate_zero=True,
                               warning=f"{total or 0} ilan listelendi")
