"""Türkiye İş Bankası kariyer (ik.isbank.com.tr, Bölüm 7.2 sunucu HTML, Faz 4): /is-ilanlari-listesi kartları
`div.openings__content__opening` (başlık h2, kısa metin, tür h5, "Son Başvuru Tarihi"); detay /is-ilani-detayi/<slug>-<kod>.
Yazılım ilanları çoğunlukla Softtech'te; burada genç yetenek programları ve dönemsel ilanlar görülür."""

import re
from datetime import datetime

from selectolax.lexbor import LexborHTMLParser

from jobwatch.connectors import register
from jobwatch.connectors.base import CrawlContext, probe_from_response, source_config
from jobwatch.core.models import ConnectorResult, ProbeResult, RawJob, SchemaExpectation

ID_RE = re.compile(r"-([0-9A-Za-z]+)$")
TR_MONTHS = {"ocak": 1, "şubat": 2, "mart": 3, "nisan": 4, "mayıs": 5, "haziran": 6, "temmuz": 7, "ağustos": 8,
             "eylül": 9, "ekim": 10, "kasım": 11, "aralık": 12}
# Detay sayfası: açıklama paragrafları + "Aranan nitelikler" vb. akordeon kartları.
DETAIL_SELECTOR = "div.positiondetails__desctext, div.accordioncard__desc"


def parse_tr_date(text: str | None) -> datetime | None:
    """'11 Aralık 2026' -> 2026-12-11 23:59."""
    m = re.search(r"(\d{1,2})\s+(\w+)\s+(\d{4})", text or "")
    if not m:
        return None
    month = TR_MONTHS.get(m.group(2).replace("I", "ı").replace("İ", "i").lower())
    if not month:
        return None
    return datetime(int(m.group(3)), month, int(m.group(1)), 23, 59)


def parse_list(html: str) -> list[dict]:
    rows = []
    for card in LexborHTMLParser(html).css("div.openings__content__opening"):
        link = card.css_first("a.secondary-header")
        if link is None:
            continue
        href = (link.attributes.get("href") or "").split("?")[0]
        m = ID_RE.search(href)
        if not m:
            continue
        text = card.css_first("p.openings__content__opening__text")
        kind = card.css_first("div.openings__content__opening__footer__detail h5")
        deadline = card.css_first("span.openings__content__opening__action__footer--title")
        rows.append({
            "id": m.group(1),
            "href": href,
            "title": link.text(strip=True),
            "summary": text.text(strip=True) if text else "",
            "kind": kind.text(strip=True) if kind else None,
            "deadline": parse_tr_date(deadline.text(strip=True) if deadline else None),
        })
    return rows


@register
class IsbankConnector:
    connector_type = "server_html_isbank"
    kind = "ServerHtml"
    expect = SchemaExpectation(min_items=0)

    def _list_url(self, source) -> str:
        return f"{source.base_url.rstrip('/')}{source_config(source).get('list_path', '/is-ilanlari-listesi')}"

    async def probe(self, source, ctx: CrawlContext) -> ProbeResult:
        response = await ctx.client.get(self._list_url(source))
        if response.status_code != 200:
            return probe_from_response(response)
        if "openings__content" not in response.text:
            return ProbeResult(ok=False, http_status=200, outcome="schema_mismatch", note="div.openings__content yok")
        return ProbeResult(ok=True, http_status=200, item_count=len(parse_list(response.text)))

    async def fetch(self, source, ctx: CrawlContext) -> ConnectorResult:
        base = source.base_url.rstrip("/")
        response = await ctx.client.get(self._list_url(source))
        if response.status_code != 200:
            return ConnectorResult(is_complete=False, warning=f"liste HTTP {response.status_code}")
        if "openings__content" not in response.text:
            return ConnectorResult(is_complete=False, structure_suspect=True, warning="div.openings__content yok")
        jobs = []
        for row in parse_list(response.text):
            url = f"{base}{row['href']}"
            description = f"<p>{row['summary']}</p>"
            raw_json = {"kind": row["kind"]}
            if row["id"] in ctx.known_ids:
                raw_json["detail_skipped"] = True
                description = None
            else:
                detail = await ctx.client.get(url)
                if detail.status_code == 200:
                    nodes = LexborHTMLParser(detail.text).css(DETAIL_SELECTOR)
                    if nodes:
                        description = "\n".join(n.html for n in nodes)
            jobs.append(RawJob(
                external_id=row["id"], title=row["title"], url=url,
                company_name=source.company.name if source.company else "Türkiye İş Bankası",
                valid_through=row["deadline"], description_html=description, raw_json=raw_json,
            ))
        return ConnectorResult(jobs=jobs, is_complete=True, legitimate_zero=not jobs)
