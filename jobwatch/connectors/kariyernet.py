"""Kariyer.net günlük tarama (Bölüm 7.2, 28.11.2026 yöntemi): /is-ilanlari/bankacilik ve /is-ilanlari/sigortacilik
sektör sayfaları, ?cp=N sayfalama, düz httpx GET (anahtar kelime araması PerimeterX tetiklediği için kullanılmaz).
Kartlardan başlık taksonomisiyle yazılım ilanları seçilir, şirket 79'luk listeyle eşlenir; detay yalnızca seçilenlere
ve günlük sayfa bütçesi içinde açılır. Engellenirse (403/challenge) o gün durur; Playwright + kalıcı profil yedeği
Faz 4 Playwright altyapısıyla gelir."""

import re
from datetime import timedelta

from selectolax.lexbor import LexborHTMLParser

from jobwatch.connectors import register
from jobwatch.connectors.base import CrawlContext, probe_from_response, source_config
from jobwatch.core.clock import now
from jobwatch.core.models import ConnectorResult, ProbeResult, RawJob, SchemaExpectation
from jobwatch.pipeline.classify import classify, get_taxonomy
from jobwatch.pipeline.company_match import has_sector_word, match_company

DEFAULT_SELECTORS = {
    "card": "div.job-list-card-item",
    "link": "a.k-ad-card[href]",
    "title": "span.k-ad-card-title",
    "company": "span[data-test=subtitle]",
    "location": "span[data-test=location]",
    "date_text": "span[data-test=ad-date-item-date-other]",
    "description": "div.job-detail-qualifications",
}
EXTERNAL_ID_RE = re.compile(r"-(\d+)$")
RELATIVE_RE = re.compile(r"(\d+)\s*(dakika|saat|gün|gun|hafta|ay)", re.IGNORECASE)
UNIT_HOURS = {"dakika": 0, "saat": 1, "gün": 24, "gun": 24, "hafta": 24 * 7, "ay": 24 * 30}
BLOCK_MARKERS = ("px-captcha", "perimeterx", "access denied", "_pxhd")


def parse_relative(text: str | None, current):
    """'58 gün', '3 saat', 'Bugün', 'Son gün' -> yaklaşık yayın/güncelleme zamanı."""
    value = (text or "").strip().lower()
    if not value:
        return None
    if "bugün" in value or "yeni" in value or "dakika" in value:
        return current.replace(microsecond=0)
    m = RELATIVE_RE.search(value)
    if not m:
        return None
    hours = int(m.group(1)) * UNIT_HOURS[m.group(2).lower()]
    return (current - timedelta(hours=hours)).replace(microsecond=0)


def parse_cards(html: str, selectors: dict) -> list[dict]:
    tree = LexborHTMLParser(html)
    cards = []
    for card in tree.css(selectors["card"]):
        link = card.css_first(selectors["link"])
        if link is None:
            continue
        href = (link.attributes.get("href") or "").split("?")[0]
        m = EXTERNAL_ID_RE.search(href)
        if not m:
            continue
        attrs = card.attributes
        title_node = card.css_first(selectors["title"])
        company_node = card.css_first(selectors["company"])
        location_node = card.css_first(selectors["location"])
        date_node = card.css_first(selectors["date_text"])
        cards.append({
            "id": m.group(1),
            "href": href,
            "title": title_node.text(strip=True) if title_node else attrs.get("positionname"),
            "company": company_node.text(strip=True) if company_node else None,
            "city": attrs.get("cityname") or (location_node.text(strip=True) if location_node else None),
            "time": attrs.get("time") or (date_node.text(strip=True) if date_node else None),
            "workplace": attrs.get("workmodeltext"),
            "sector": attrs.get("sectorname"),
            "status": attrs.get("jobdatestatus"),
        })
    return cards


def looks_blocked(response) -> bool:
    if response.status_code in (401, 403, 429):
        return True
    head = response.text[:5000].lower()
    return any(marker in head for marker in BLOCK_MARKERS) and "job-list-card-item" not in response.text


def _workplace(value: str | None) -> str | None:
    v = (value or "").lower()
    if "hibrit" in v:
        return "hybrid"
    if "uzaktan" in v:
        return "remote"
    if "yerinde" in v:
        return "onsite"
    return None


@register
class KariyernetConnector:
    connector_type = "kariyernet_sector"
    kind = "Aggregator"
    expect = SchemaExpectation(min_items=0)

    def __init__(self):
        self._first_page: dict[str, str] = {}

    def _page_url(self, source, path: str, page: int) -> str:
        cfg = source_config(source)
        url = f"{source.base_url.rstrip('/')}{path}"
        return url if page <= 1 else f"{url}?{cfg.get('page_param', 'cp')}={page}"

    async def probe(self, source, ctx: CrawlContext) -> ProbeResult:
        cfg = source_config(source)
        selectors = {**DEFAULT_SELECTORS, **(cfg.get("card_selectors") or {})}
        path = cfg.get("sector_paths", ["/is-ilanlari/bankacilik"])[0]
        url = self._page_url(source, path, 1)
        response = await ctx.client.get(url)
        if looks_blocked(response):
            result = probe_from_response(response, note="Kariyer.net engelledi (PerimeterX)")
            if result.ok:
                return ProbeResult(ok=False, http_status=response.status_code, outcome="challenge", note=result.note)
            return result
        if response.status_code != 200:
            return probe_from_response(response)
        cards = parse_cards(response.text, selectors)
        if not cards:
            return ProbeResult(ok=False, http_status=200, outcome="schema_mismatch", note="ilan kartı bulunamadı")
        self._first_page[url] = response.text
        return ProbeResult(ok=True, http_status=200, item_count=len(cards))

    async def fetch(self, source, ctx: CrawlContext) -> ConnectorResult:
        cfg = source_config(source)
        selectors = {**DEFAULT_SELECTORS, **(cfg.get("card_selectors") or {})}
        budget = int(cfg.get("max_pages_per_day", 20))
        max_pages = int(cfg.get("max_pages_per_sector", 8))
        taxonomy = get_taxonomy()
        current = now()
        cards: dict[str, dict] = {}
        warning = None
        blocked = False
        for path in cfg.get("sector_paths", []):
            for page in range(1, max_pages + 1):
                url = self._page_url(source, path, page)
                html = self._first_page.pop(url, None)
                if html is None:
                    if budget <= 0:
                        break
                    response = await ctx.client.get(url)
                    budget -= 1
                    if looks_blocked(response):
                        blocked = True
                        warning = f"Kariyer.net engelledi: {url} HTTP {response.status_code}"
                        break
                    if response.status_code != 200:
                        break
                    html = response.text
                page_cards = parse_cards(html, selectors)
                fresh = [c for c in page_cards if c["id"] not in cards]
                for c in fresh:
                    cards[c["id"]] = c
                if not fresh:
                    break
            if blocked:
                break

        jobs = []
        selected = 0
        for c in cards.values():
            if not c["title"]:
                continue
            matched = match_company(c["company"])
            if not matched and not has_sector_word(c["company"], taxonomy.sector_words) and not c["sector"]:
                continue
            if not classify(c["title"], "", None, taxonomy).is_software:
                continue
            selected += 1
            url = f"{source.base_url.rstrip('/')}{c['href']}"
            raw_json = {
                "company_raw": c["company"],
                "company_canonical": matched[0] if matched else None,
                "sector": c["sector"],
                "date_status": c["status"],
            }
            description = None
            if c["id"] in ctx.known_ids:
                raw_json["detail_skipped"] = True
            elif budget > 0 and not blocked:
                response = await ctx.client.get(url)
                budget -= 1
                if looks_blocked(response):
                    blocked = True
                    warning = warning or f"Kariyer.net detayda engelledi: HTTP {response.status_code}"
                elif response.status_code == 200:
                    node = LexborHTMLParser(response.text).css_first(selectors["description"])
                    description = node.html if node is not None else None
            jobs.append(RawJob(
                external_id=c["id"],
                title=c["title"],
                url=url,
                company_name=matched[1] if matched else c["company"],
                city=c["city"],
                posted_at=parse_relative(c["time"], current),
                valid_through=current.replace(hour=23, minute=59, second=0, microsecond=0)
                if "son gün" in (c["time"] or "").lower() else None,
                description_html=description,
                workplace_hint=_workplace(c["workplace"]),
                raw_json=raw_json,
            ))
        if not warning:
            warning = f"{len(cards)} kart tarandı, {selected} yazılım ilanı seçildi"
        return ConnectorResult(jobs=jobs, is_complete=not blocked, warning=warning, legitimate_zero=not blocked)
