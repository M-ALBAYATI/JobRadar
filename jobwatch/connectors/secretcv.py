"""Secretcv (Bölüm 7.2, Faz 3): arama adresi /is-ilanlari/?q= 28.11.2026'da 410 dönüyor; bunun yerine sektör sayfaları
(/is-ilanlari/bankacilik-finans-is-ilanlari, /is-ilanlari/sigortacilik-is-ilanlari) 50'li listede tarihe göre okunur.
Kart `div.cv-job-box` (a.title, a.company, span.city, "İlan Tarihi: 14 gün önce"); başlık taksonomisiyle seçilen
ilanların detayında JobPosting JSON-LD vardır. Sorgu parametreli liste adresleri HTTP 410 döndürür ama gövdede tam liste
gelir; 410 yanıtı kart içeriyorsa geçerli sayılır."""

import json
import re

from selectolax.lexbor import LexborHTMLParser

from jobwatch.connectors import register
from jobwatch.connectors.base import CrawlContext, parse_iso, probe_from_response, source_config
from jobwatch.connectors.kariyernet import parse_relative
from jobwatch.core.clock import now
from jobwatch.core.models import ConnectorResult, ProbeResult, RawJob, SchemaExpectation
from jobwatch.pipeline.classify import classify, get_taxonomy
from jobwatch.pipeline.company_match import has_sector_word, match_company

ID_RE = re.compile(r"-is-ilanlari-(\d+)$")
DEFAULT_PATHS = ["/is-ilanlari/bankacilik-finans-is-ilanlari", "/is-ilanlari/sigortacilik-is-ilanlari"]
DEFAULT_QUERY = "l=50&sr=4"  # 50'li liste, tarihe göre


def parse_cards(html: str) -> list[dict]:
    tree = LexborHTMLParser(html)
    cards = []
    for box in tree.css("div.cv-job-box"):
        link = box.css_first("a.title")
        if link is None:
            continue
        href = link.attributes.get("href") or ""
        m = ID_RE.search(href)
        if not m:
            continue
        company = box.css_first("a.company")
        city = box.css_first("span.city span")
        date = box.css_first("span.city small")
        cards.append({
            "id": m.group(1),
            "url": href,
            "title": (link.attributes.get("title") or link.text(strip=True)).strip(),
            "company": company.text(strip=True) if company else None,
            "city": city.text(strip=True) if city else None,
            "date": date.text(strip=True).replace("İlan Tarihi:", "").strip() if date else None,
        })
    return cards


def parse_jobposting(html: str) -> dict | None:
    for node in LexborHTMLParser(html).css('script[type="application/ld+json"]'):
        try:
            data = json.loads(node.text())
        except ValueError:
            continue
        for item in data if isinstance(data, list) else [data]:
            if isinstance(item, dict) and item.get("@type") == "JobPosting":
                return item
    return None


def _workplace(value) -> str | None:
    return "remote" if value and "TELECOMMUTE" in str(value).upper() else None


@register
class SecretcvConnector:
    connector_type = "secretcv_jsonld"
    kind = "JsonLd"
    expect = SchemaExpectation(min_items=0)

    def _urls(self, source) -> list[str]:
        cfg = source_config(source)
        base = source.base_url.rstrip("/")
        query = cfg.get("list_query", DEFAULT_QUERY)
        return [f"{base}{path}?{query}" for path in cfg.get("sector_paths") or DEFAULT_PATHS]

    async def probe(self, source, ctx: CrawlContext) -> ProbeResult:
        response = await ctx.client.get(self._urls(source)[0])
        if response.status_code not in (200, 410):
            return probe_from_response(response)
        cards = parse_cards(response.text)
        if not cards:
            if response.status_code == 410:
                return probe_from_response(response)
            return ProbeResult(ok=False, http_status=200, outcome="schema_mismatch", note="div.cv-job-box yok")
        return ProbeResult(ok=True, http_status=response.status_code, item_count=len(cards))

    async def fetch(self, source, ctx: CrawlContext) -> ConnectorResult:
        taxonomy = get_taxonomy()
        current = now()
        cards: dict[str, dict] = {}
        complete = True
        for url in self._urls(source):
            response = await ctx.client.get(url)
            page_cards = parse_cards(response.text) if response.status_code in (200, 410) else []
            if not page_cards and response.status_code != 200:
                complete = False
                continue
            for card in page_cards:
                cards.setdefault(card["id"], card)
        jobs = []
        for card in cards.values():
            matched = match_company(card["company"])
            if not classify(card["title"], "", None, taxonomy).is_software:
                continue
            if not matched and not has_sector_word(card["company"], taxonomy.sector_words):
                continue
            raw_json = {"company_raw": card["company"], "company_canonical": matched[0] if matched else None}
            posting = None
            if card["id"] in ctx.known_ids:
                raw_json["detail_skipped"] = True
            else:
                detail = await ctx.client.get(card["url"])
                if detail.status_code == 200:
                    posting = parse_jobposting(detail.text)
            address = ((posting or {}).get("jobLocation") or {}).get("address") or {}
            jobs.append(RawJob(
                external_id=card["id"],
                title=(posting or {}).get("title") or card["title"],
                url=card["url"],
                company_name=matched[1] if matched else card["company"],
                city=address.get("addressLocality") or card["city"],
                posted_at=parse_iso(((posting or {}).get("datePosted") or "")[:19]) or parse_relative(card["date"], current),
                valid_through=parse_iso(((posting or {}).get("validThrough") or "")[:19]),
                description_html=(posting or {}).get("description"),
                workplace_hint=_workplace((posting or {}).get("jobLocationType")),
                raw_json=raw_json,
            ))
        return ConnectorResult(jobs=jobs, is_complete=complete, legitimate_zero=True,
                               warning=f"{len(cards)} kart tarandı, {len(jobs)} yazılım ilanı seçildi")
