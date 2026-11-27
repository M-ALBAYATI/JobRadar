"""JobSourceConnector arayüzü (Bölüm 7.1): probe() -> fetch()."""

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from jobwatch.config import Settings
from jobwatch.core.models import ConnectorResult, ProbeResult, SchemaExpectation
from jobwatch.core.polite_client import PoliteClient
from jobwatch.db.models import Source


@dataclass
class CrawlContext:
    client: PoliteClient
    settings: Settings
    crawl_run_id: int | None = None  # bağımsız `jobwatch probe`'da None
    # Bu kaynakta açıklaması zaten kayıtlı ilanların external_id'leri: detay GET'i atlanabilir.
    known_ids: set[str] = field(default_factory=set)


class JobSourceConnector(Protocol):
    connector_type: str
    kind: str
    expect: SchemaExpectation

    async def probe(self, source: Source, ctx: CrawlContext) -> ProbeResult: ...

    async def fetch(self, source: Source, ctx: CrawlContext) -> ConnectorResult: ...


def source_config(source: Source) -> dict:
    return json.loads(source.config_json) if source.config_json else {}


def source_expectation(source: Source, default: SchemaExpectation) -> SchemaExpectation:
    """Source.schema_expectation_json connector varsayılanının üzerine yazılır."""
    data = json.loads(source.schema_expectation_json) if source.schema_expectation_json else {}
    merged = default.model_dump()
    merged.update({k: v for k, v in data.items() if v is not None})
    return SchemaExpectation(**merged)


def probe_from_response(response, item_count: int | None = None, note: str | None = None) -> ProbeResult:
    """HTTP yanıtından ProbeResult: 2xx ok, 401/403 forbidden, 429/5xx network_error."""
    code = response.status_code
    if 200 <= code < 300:
        return ProbeResult(ok=True, http_status=code, item_count=item_count, note=note)
    body = response.text[:2000].lower() if response.content else ""
    if code in (401, 403):
        challenge = any(m in body for m in ("px-captcha", "perimeterx", "cf-chl", "just a moment"))
        return ProbeResult(
            ok=False, http_status=code, outcome="challenge" if challenge else "forbidden",
            note=note or f"HTTP {code}",
        )
    return ProbeResult(ok=False, http_status=code, outcome="network_error", note=note or f"HTTP {code}")


def parse_iso(value) -> datetime | None:
    """'2026-11-24T05:52:00+0000', '2026-07-14', '21/10/2026' -> naive yerel datetime."""

    if not value:
        return None
    text = str(value).strip()
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S.%f%z", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d", "%d/%m/%Y", "%d.%m.%Y"):
        try:
            dt = datetime.strptime(text.replace("Z", "+0000"), fmt)
        except ValueError:
            continue
        if dt.tzinfo is not None:
            dt = dt.astimezone().replace(tzinfo=None)
        return dt.replace(microsecond=0)
    return None
