"""Connector katmanının veri sözleşmeleri (Bölüm 7.1)."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class RawJob(BaseModel):
    external_id: str
    title: str
    url: str
    company_name: str | None = None
    city: str | None = None
    apply_url: str | None = None
    posted_at: datetime | None = None
    valid_through: datetime | None = None
    description_html: str | None = None
    workplace_hint: str | None = None
    salary_hint: str | None = None
    category_hint: str | None = None
    raw_json: dict[str, Any] | None = None


class ConnectorResult(BaseModel):
    jobs: list[RawJob] = Field(default_factory=list)
    is_complete: bool = True
    structure_suspect: bool = False
    legitimate_zero: bool = False
    warning: str | None = None
    page_hash: str | None = None  # yalnızca PageHash kaynakları


ProbeOutcome = Literal["ok", "forbidden", "challenge", "schema_mismatch", "network_error"]


class ProbeResult(BaseModel):
    ok: bool
    http_status: int | None = None
    note: str | None = None
    item_count: int | None = None
    outcome: ProbeOutcome = "ok"


class SchemaExpectation(BaseModel):
    required_fields: list[str] = Field(default_factory=lambda: ["external_id", "title", "url"])
    min_items: int = 0
