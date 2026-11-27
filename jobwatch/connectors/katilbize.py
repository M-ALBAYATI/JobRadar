"""Kuveyt Türk Katılbize (Bölüm 7.2): sunucu HTML (WebForms). Liste `table#C_G` satırları (`a.GL` -> /{id}.JOB),
sayfalama `?p=N` (0 tabanlı, ilk sayfa parametresiz), detay şablonu HRPeak ile aynı (`div.ilanMetni`)."""

import re

from selectolax.lexbor import LexborHTMLParser

from jobwatch.connectors import register
from jobwatch.connectors.base import CrawlContext, parse_iso, probe_from_response, source_config
from jobwatch.connectors.hrpeak import parse_detail
from jobwatch.core.models import ConnectorResult, ProbeResult, RawJob, SchemaExpectation
from jobwatch.db.models import Source

ID_RE = re.compile(r"/([A-Za-z0-9]+)\.JOB$", re.IGNORECASE)
MAX_PAGES = 10


def parse_list(html: str) -> tuple[list[dict], bool]:
    """(satırlar, sonraki sayfa var mı)."""
    tree = LexborHTMLParser(html)
    rows = []
    for tr in tree.css("table#C_G tr"):
        link = tr.css_first("a.GL")
        if link is None:
            continue
        href = link.attributes.get("href") or ""
        m = ID_RE.search(href)
        if not m:
            continue
        full = link.css_first("span[title]")
        title = full.attributes.get("title") if full is not None else None
        if not title:
            title = link.text(deep=False, strip=True) or link.text(strip=True)
        # Engelli ikonu sütunu her sayfada yok: şehir ve tarih son iki hücredir.
        cells = tr.css("td")
        rows.append({
            "id": m.group(1),
            "href": href,
            "title": title.strip(),
            "city": cells[-2].text(strip=True) if len(cells) >= 3 else None,
            "date": cells[-1].text(strip=True) if len(cells) >= 3 else None,
        })
    has_next = any("Sonraki" in a.text() for a in tree.css("div.sayfalama a"))
    return rows, has_next


@register
class KatilbizeConnector:
    connector_type = "katilbize"
    kind = "ServerHtml"
    expect = SchemaExpectation(min_items=0)

    def _base(self, source: Source) -> str:
        # katilbize.com -> www.katilbize.com yönlendirmesi sorgu parametresini düşürüyor.
        return source.base_url.rstrip("/").replace("://katilbize.com", "://www.katilbize.com")

    def _page_url(self, source: Source, page: int) -> str:
        cfg = source_config(source)
        url = f"{self._base(source)}{cfg.get('list_path', '/w/kt/ilan/site.aspx')}"
        return url if page == 0 else f"{url}?{cfg.get('page_param', 'p')}={page}"

    async def probe(self, source: Source, ctx: CrawlContext) -> ProbeResult:
        response = await ctx.client.get(self._page_url(source, 0))
        if response.status_code != 200:
            return probe_from_response(response)
        rows, _ = parse_list(response.text)
        if not rows:
            return ProbeResult(ok=False, http_status=200, outcome="schema_mismatch", note="table#C_G satırı yok")
        return ProbeResult(ok=True, http_status=200, item_count=len(rows))

    async def fetch(self, source: Source, ctx: CrawlContext) -> ConnectorResult:
        base = self._base(source)
        rows: dict[str, dict] = {}
        complete = True
        for page in range(MAX_PAGES):
            response = await ctx.client.get(self._page_url(source, page))
            if response.status_code != 200:
                complete = False
                break
            page_rows, has_next = parse_list(response.text)
            for row in page_rows:
                rows.setdefault(row["id"], row)
            if not has_next or not page_rows:
                break
        else:
            complete = False
        jobs = []
        for row in rows.values():
            url = f"{base}{row['href']}"
            detail = {}
            raw_json = {}
            if row["id"] in ctx.known_ids:
                raw_json["detail_skipped"] = True
            else:
                detail_response = await ctx.client.get(url)
                if detail_response.status_code == 200:
                    detail = parse_detail(detail_response.text)
                else:
                    complete = False
            jobs.append(RawJob(
                external_id=row["id"],
                title=row["title"],
                url=url,
                company_name=source.company.name if source.company else "Kuveyt Türk",
                city=row["city"],
                posted_at=parse_iso(row["date"]),
                description_html=detail.get("description_html"),
                workplace_hint=detail.get("workplace"),
                raw_json=raw_json or None,
            ))
        return ConnectorResult(jobs=jobs, is_complete=complete and bool(jobs))
