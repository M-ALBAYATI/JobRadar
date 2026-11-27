"""PageHash (Bölüm 7.2, P2): kamu bankaları ve BDDK duyuru sayfalarının ana içeriği hash'lenir; değişince crawl katmanı
`page_changed` uyarısı üretir. İlan üretmez."""

import hashlib
import re

from selectolax.lexbor import LexborHTMLParser

from jobwatch.connectors import register
from jobwatch.connectors.base import CrawlContext, probe_from_response, source_config
from jobwatch.core.models import ConnectorResult, ProbeResult, SchemaExpectation
from jobwatch.core.text import fold

_WS_RE = re.compile(r"\s+")
# Her istekte değişen parçalar (saat, sayaç, token) hash'i bozmasın.
_VOLATILE_RE = re.compile(r"\d{1,2}:\d{2}(:\d{2})?|\b\d{5,}\b")


def page_url(source) -> str:
    cfg = source_config(source)
    return f"{source.base_url.rstrip('/')}{cfg.get('page_path') or ''}"


def content_hash(html: str, selector: str | None) -> tuple[str, int]:
    """(sha256, metin uzunluğu): seçici yoksa main/article/body; script/style/nav/header/footer atılır."""
    tree = LexborHTMLParser(html)
    for node in tree.css("script, style, noscript, nav, header, footer, form, iframe"):
        node.decompose()
    root = None
    for sel in [selector] if selector else ["main", "article", "#content", "body"]:
        root = tree.css_first(sel)
        if root is not None:
            break
    raw = _VOLATILE_RE.sub(" ", root.text(separator=" ") if root is not None else "")
    text = _WS_RE.sub(" ", fold(raw))
    return hashlib.sha256(text.encode("utf-8")).hexdigest(), len(text)


@register
class PageHashConnector:
    connector_type = "pagehash"
    kind = "PageHash"
    expect = SchemaExpectation(min_items=0)

    async def probe(self, source, ctx: CrawlContext) -> ProbeResult:
        if "/.../" in page_url(source):
            return ProbeResult(ok=False, outcome="schema_mismatch", note="URL kısaltılmış; tam yol sources.json'a yazılmalı")
        response = await ctx.client.get(page_url(source))
        if response.status_code != 200:
            return probe_from_response(response)
        _, length = content_hash(response.text, source_config(source).get("content_selector"))
        if length < 200:
            return ProbeResult(ok=False, http_status=200, outcome="schema_mismatch", note=f"içerik çok kısa ({length})")
        return ProbeResult(ok=True, http_status=200, item_count=0)

    async def fetch(self, source, ctx: CrawlContext) -> ConnectorResult:
        response = await ctx.client.get(page_url(source))
        if response.status_code != 200:
            return ConnectorResult(is_complete=False, warning=f"HTTP {response.status_code}")
        digest, length = content_hash(response.text, source_config(source).get("content_selector"))
        return ConnectorResult(legitimate_zero=True, page_hash=digest, warning=f"içerik {length} karakter")
