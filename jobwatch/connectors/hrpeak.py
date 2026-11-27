"""HRPeak ailesi (Architecht, Ziraat Teknoloji, Albaraka, Vakıf Katılım, Emlak Katılım; Bölüm 7.2): sunucu HTML.
Liste `table#C_G` satırları (`a.PL` -> /{id}.job), detayda `div.ilanMetni`. "Yayınlanmış bir açık pozisyon
bulunamadı" = LegitimateZero."""

import re

from selectolax.lexbor import LexborHTMLParser

from jobwatch.connectors import register
from jobwatch.connectors.base import CrawlContext, parse_iso, probe_from_response, source_config
from jobwatch.core.models import ConnectorResult, ProbeResult, RawJob, SchemaExpectation
from jobwatch.core.text import fold
from jobwatch.db.models import Source

ID_RE = re.compile(r"/([A-Za-z0-9]+)\.job$", re.IGNORECASE)
DEFAULT_ZERO_TEXT = "Yayınlanmış bir açık pozisyon bulunamadı"


def parse_list(html: str) -> list[dict]:
    tree = LexborHTMLParser(html)
    rows = []
    for tr in tree.css("table#C_G tr"):
        link = tr.css_first("a.PL")
        if link is None:
            continue
        href = link.attributes.get("href") or ""
        m = ID_RE.search(href)
        if not m:
            continue
        location = tr.css_first("span.location")
        date_cell = tr.css_first("td[align=center]")
        rows.append({
            "id": m.group(1),
            "href": href,
            "title": link.text(strip=True),
            "city": location.text(strip=True) if location else None,
            "date": date_cell.text(strip=True) if date_cell else None,
        })
    return rows


def parse_detail(html: str) -> dict:
    """HRPeak ve Katılbize detay sayfası aynı şablonu kullanır."""
    tree = LexborHTMLParser(html)
    body = tree.css_first("div.ilanMetni")
    workplace = None
    for node in tree.css("div.yayinTarih"):
        text = node.text(separator=" ", strip=True)
        if "Çalışma Yeri" in text:
            workplace = text.split(":", 1)[-1].strip()
    return {
        "description_html": body.html if body is not None else None,
        "workplace": workplace,
    }


def is_legitimate_zero(html: str, text: str | None) -> bool:
    return fold(text or DEFAULT_ZERO_TEXT) in fold(LexborHTMLParser(html).text(separator=" "))


@register
class HrpeakConnector:
    connector_type = "hrpeak"
    kind = "ServerHtml"
    expect = SchemaExpectation(min_items=0)

    def _list_url(self, source: Source) -> str:
        return f"{source.base_url.rstrip('/')}{source_config(source).get('list_path', '/jobs')}"

    async def probe(self, source: Source, ctx: CrawlContext) -> ProbeResult:
        response = await ctx.client.get(self._list_url(source))
        if response.status_code != 200:
            return probe_from_response(response)
        if 'id="C_G"' not in response.text:
            return ProbeResult(ok=False, http_status=200, outcome="schema_mismatch", note="table#C_G yok")
        return ProbeResult(ok=True, http_status=200, item_count=len(parse_list(response.text)))

    async def fetch(self, source: Source, ctx: CrawlContext) -> ConnectorResult:
        cfg = source_config(source)
        base = source.base_url.rstrip("/")
        response = await ctx.client.get(self._list_url(source))
        if response.status_code != 200:
            return ConnectorResult(is_complete=False, warning=f"liste HTTP {response.status_code}")
        rows = parse_list(response.text)
        if not rows:
            if is_legitimate_zero(response.text, cfg.get("legitimate_zero_text")):
                return ConnectorResult(legitimate_zero=True)
            return ConnectorResult(
                is_complete=False, structure_suspect=True, warning="ilan satırı da 'pozisyon yok' metni de yok"
            )
        jobs = []
        complete = True
        for row in rows:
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
                company_name=source.company.name if source.company else None,
                city=row["city"],
                posted_at=parse_iso(row["date"]),
                description_html=detail.get("description_html"),
                workplace_hint=detail.get("workplace"),
                raw_json=raw_json or None,
            ))
        return ConnectorResult(jobs=jobs, is_complete=complete)
