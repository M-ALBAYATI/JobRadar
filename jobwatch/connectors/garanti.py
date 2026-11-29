import json
import re
import time
from html import escape

from jobwatch.connectors import register
from jobwatch.connectors.base import CrawlContext, parse_iso, probe_from_response, source_config
from jobwatch.core.models import ConnectorResult, ProbeResult, RawJob, SchemaExpectation
from jobwatch.db.models import Source

FAVORITE_RE = re.compile(r"Components\.Favorite,")
PAGE_CACHE_SECONDS = 600
# Garanti şirketleri aynı liste sayfasını okur (companyId ile ayrılır); tur içinde tek GET yeter.
_page_cache: dict[str, tuple[float, str]] = {}


def parse_favorites(html: str) -> list[dict]:
    decoder = json.JSONDecoder()
    items = []
    for m in FAVORITE_RE.finditer(html):
        try:
            obj, _ = decoder.raw_decode(html, m.end())
        except ValueError:
            continue
        if isinstance(obj, dict) and obj.get("id"):
            items.append(obj)
    return items


def build_description(item: dict) -> str:
    ext = item.get("extendedProperties") or {}
    parts = []
    if ext.get("cardPositionDetail"):
        parts.append(f"<p>{escape(ext['cardPositionDetail'])}</p>")
    elif item.get("description"):
        parts.append(f"<p>{escape(item['description'])}</p>")
    for key, heading in (
        ("jobDescription", "İş Tanımı"),
        ("otherFeatures", "Aranan Nitelikler"),
        ("preferablyCriteria", "Tercih Sebebi"),
    ):
        value = ext.get(key) or item.get(key)
        if value:
            parts.append(f"<h3>{heading}</h3>{value}")
    return "\n".join(parts)


@register
class GarantiConnector:
    connector_type = "garanti_embedded_json"
    kind = "EmbeddedJson"
    expect = SchemaExpectation(min_items=0)

    def _list_url(self, source: Source) -> str:
        cfg = source_config(source)
        return f"{source.base_url.rstrip('/')}{cfg.get('page_path', '/tum-kariyer-firsatlari')}"

    def _mine(self, source: Source, items: list[dict]) -> list[dict]:
        company_id = source_config(source).get("company_id")
        return [i for i in items if not company_id or i.get("companyId") == company_id]

    async def probe(self, source: Source, ctx: CrawlContext) -> ProbeResult:
        url = self._list_url(source)
        response = await ctx.client.get(url)
        if response.status_code != 200:
            return probe_from_response(response)
        _page_cache[url] = (time.monotonic(), response.text)
        items = parse_favorites(response.text)
        if not items:
            return ProbeResult(ok=False, http_status=200, outcome="schema_mismatch", note="Components.Favorite bulunamadı")
        return ProbeResult(ok=True, http_status=200, item_count=len(self._mine(source, items)))

    async def fetch(self, source: Source, ctx: CrawlContext) -> ConnectorResult:
        list_url = self._list_url(source)
        cached = _page_cache.get(list_url)
        if cached and time.monotonic() - cached[0] < PAGE_CACHE_SECONDS:
            html = cached[1]
        else:
            response = await ctx.client.get(list_url)
            if response.status_code != 200:
                return ConnectorResult(is_complete=False, warning=f"liste HTTP {response.status_code}")
            html = response.text
            _page_cache[list_url] = (time.monotonic(), html)
        all_items = parse_favorites(html)
        if not all_items:
            return ConnectorResult(is_complete=False, structure_suspect=True, warning="Components.Favorite bulunamadı")
        base = source.base_url.rstrip("/")
        jobs = []
        complete = True
        for item in self._mine(source, all_items):
            external_id = item.get("referenceId") or item["id"]
            url = f"{base}{item['detailUrl']}" if item.get("detailUrl") else f"{base}/ilan/{external_id}"
            description = None
            raw_json = {"company_id": item.get("companyId"), "business_unit": item.get("businessUnitName")}
            if external_id in ctx.known_ids:
                raw_json["detail_skipped"] = True
            else:
                response = await ctx.client.get(url)
                if response.status_code == 200:
                    detail = next((d for d in parse_favorites(response.text) if d.get("id") == item["id"]), None)
                    description = build_description(detail or item)
                else:
                    complete = False
                    description = build_description(item)
            locations = item.get("locationList") or []
            work_type = (item.get("workType") or "").lower()
            workplace = None
            if "hibrit" in work_type:
                workplace = "hybrid"
            elif "uzaktan" in work_type:
                workplace = "remote"
            jobs.append(RawJob(
                external_id=external_id,
                title=item.get("name") or "",
                url=url,
                company_name=item.get("companyName"),
                city=", ".join(locations) if locations else item.get("locationName"),
                posted_at=parse_iso(item.get("publishDate")),
                valid_through=parse_iso(item.get("closeDate")),
                description_html=description,
                workplace_hint=workplace,
                category_hint=source_config(source).get("category_hint"),
                raw_json=raw_json,
            ))
        return ConnectorResult(jobs=jobs, is_complete=complete, legitimate_zero=not jobs)
