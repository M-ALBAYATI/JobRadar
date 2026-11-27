"""Örnek/test connector'ı: 0 ilan döner. Gerçek connector'lar Faz 1'de."""

from jobwatch.connectors import register
from jobwatch.connectors.base import CrawlContext
from jobwatch.core.models import ConnectorResult, ProbeResult, SchemaExpectation
from jobwatch.db.models import Source


@register
class NullConnector:
    connector_type = "null"
    kind = "JsonApi"
    expect = SchemaExpectation(min_items=0)

    async def probe(self, source: Source, ctx: CrawlContext) -> ProbeResult:
        return ProbeResult(ok=True, note="null connector", item_count=0)

    async def fetch(self, source: Source, ctx: CrawlContext) -> ConnectorResult:
        return ConnectorResult(jobs=[], is_complete=True, legitimate_zero=True)
