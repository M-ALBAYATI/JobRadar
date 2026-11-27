"""LinkedIn guest arama (Bölüm 7.2, Faz 4 P2 deneme): giriş gerektirmeyen jobs-guest ucu HTML kart listesi döner.
Arama bulanık (ör. "Fibabanka" sorgusu Akbank ilanı da getirir), bu yüzden 79'luk listedeki herhangi bir şirketle
eşleşen ve başlığı yazılım/BT olan kartlar tutulur. fetch_detail açıksa açıklaması kayıtlı olmayan ilanların detayı
girişsiz jobPosting ucundan alınır (tur başına en çok detail_limit; detayda 429 gelirse detaylar o tur durur, ilanlar
açıklamasız gelir). 429'da bir kez bekleyip yeniden dener, yine 429 ise o gün durur."""

import asyncio
import html
import re

from selectolax.lexbor import LexborHTMLParser

from jobwatch.connectors import register
from jobwatch.connectors.base import CrawlContext, parse_iso, probe_from_response, source_config
from jobwatch.core.models import ConnectorResult, ProbeResult, RawJob, SchemaExpectation
from jobwatch.pipeline.classify import classify, get_taxonomy
from jobwatch.pipeline.company_match import match_company

URN_RE = re.compile(r"jobPosting:(\d+)")
DETAIL_PATH = "/jobs-guest/jobs/api/jobPosting/{job_id}"


def parse_detail(page: str) -> str | None:
    """İlan detayının açıklama HTML'i ve altındaki kıdem / istihdam türü / sektör satırları."""
    tree = LexborHTMLParser(page)
    markup = tree.css_first("div.show-more-less-html__markup")
    if markup is None:
        return None
    criteria = []
    for item in tree.css("li.description__job-criteria-item"):
        label, value = item.css_first("h3"), item.css_first("span")
        if label is not None and value is not None:
            criteria.append(f"<li>{html.escape(label.text(strip=True))}: {html.escape(value.text(strip=True))}</li>")
    return markup.html + (f"<ul>{''.join(criteria)}</ul>" if criteria else "")


def parse_cards(html: str) -> list[dict]:
    cards = []
    for node in LexborHTMLParser(html).css("div.base-search-card"):
        m = URN_RE.search(node.attributes.get("data-entity-urn") or "")
        link = node.css_first("a.base-card__full-link")
        title = node.css_first("h3.base-search-card__title")
        if not m or link is None or title is None:
            continue
        company = node.css_first("h4.base-search-card__subtitle")
        location = node.css_first("span.job-search-card__location")
        posted = node.css_first("time")
        cards.append({
            "id": m.group(1),
            "url": (link.attributes.get("href") or "").split("?")[0],
            "title": title.text(strip=True),
            "company": company.text(strip=True) if company else None,
            "city": location.text(strip=True) if location else None,
            "posted": posted.attributes.get("datetime") if posted else None,
        })
    return cards


@register
class LinkedinGuestConnector:
    connector_type = "linkedin_guest"
    kind = "Aggregator"
    expect = SchemaExpectation(min_items=0)

    def _url(self, source, keywords: str, start: int = 0) -> str:
        cfg = source_config(source)
        path = cfg.get("search_path", "/jobs-guest/jobs/api/seeMoreJobPostings/search")
        return f"{source.base_url.rstrip('/')}{path}"

    def _params(self, source, keywords: str, start: int = 0) -> dict:
        return {"keywords": keywords, "location": source_config(source).get("location", "Türkiye"), "start": start}

    async def probe(self, source, ctx: CrawlContext) -> ProbeResult:
        queries = source_config(source).get("company_queries") or ["Softtech"]
        response = await ctx.client.get(self._url(source, queries[0]), params=self._params(source, queries[0]))
        if response.status_code != 200:
            return probe_from_response(response)
        cards = parse_cards(response.text)
        if not cards and "base-search-card" not in response.text:
            return ProbeResult(ok=False, http_status=200, outcome="schema_mismatch", note="kart bulunamadı")
        return ProbeResult(ok=True, http_status=200, item_count=len(cards))

    async def fetch(self, source, ctx: CrawlContext) -> ConnectorResult:
        cfg = source_config(source)
        taxonomy = get_taxonomy()
        jobs: dict[str, RawJob] = {}
        complete = True
        scanned = 0
        for keywords in cfg.get("company_queries", []):
            response = await ctx.client.get(self._url(source, keywords), params=self._params(source, keywords),
                                            retry=False)
            if response.status_code == 429:
                await asyncio.sleep(cfg.get("retry_after_429_seconds", 20))
                response = await ctx.client.get(self._url(source, keywords), params=self._params(source, keywords),
                                                retry=False)
            if response.status_code == 429:
                complete = False
                break
            if response.status_code != 200:
                complete = False
                continue
            for card in parse_cards(response.text):
                scanned += 1
                matched = match_company(card["company"])
                if not matched or card["id"] in jobs:
                    continue
                if not classify(card["title"], "", None, taxonomy).is_software:
                    continue
                jobs[card["id"]] = RawJob(
                    external_id=card["id"],
                    title=card["title"],
                    url=card["url"],
                    company_name=matched[1],
                    city=card["city"],
                    posted_at=parse_iso(card["posted"]),
                    raw_json={"company_raw": card["company"], "company_canonical": matched[0], "query": keywords},
                )
        details = await self._details(source, ctx, list(jobs.values()), stop=not complete) if cfg.get("fetch_detail") else ""
        return ConnectorResult(jobs=list(jobs.values()), is_complete=complete, legitimate_zero=True,
                               warning=f"{scanned} kart tarandı, {len(jobs)} yazılım ilanı seçildi{details}"
                               + ("" if complete else " (429 ya da hata: kalan sorgular yarına)"))

    async def _details(self, source, ctx: CrawlContext, jobs: list[RawJob], stop: bool) -> str:
        cfg = source_config(source)
        limit = cfg.get("detail_limit", 40)
        fetched = 0
        for job in jobs:
            if job.external_id in ctx.known_ids:
                job.raw_json["detail_skipped"] = True
                continue
            if stop or fetched >= limit:
                continue
            url = f"{source.base_url.rstrip('/')}{DETAIL_PATH.format(job_id=job.external_id)}"
            await asyncio.sleep(cfg.get("detail_delay_seconds", 0))
            response = await ctx.client.get(url, retry=False)
            if response.status_code == 429:
                await asyncio.sleep(cfg.get("detail_retry_after_429_seconds", 0))
                response = await ctx.client.get(url, retry=False)
            if response.status_code == 429:
                stop = True
                continue
            if response.status_code == 200:
                job.description_html = parse_detail(response.text)
                fetched += 1
        return f", {fetched} ilanın detayı alındı" + (" (detayda 429: kalanlar sonraki tura)" if stop else "")
