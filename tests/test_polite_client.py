from datetime import datetime, timedelta

import httpx
import pytest
import respx

from jobwatch.config import Settings
from jobwatch.core.polite_client import (
    PoliteClient,
    circuit_after_failure,
    circuit_check,
    parse_retry_after,
)

URL = "https://example.test/api/jobs"


@pytest.fixture
def settings():
    return Settings(_env_file=None)


@respx.mock
async def test_429_with_retry_after_then_200(settings):
    route = respx.get(URL).mock(
        side_effect=[
            httpx.Response(429, headers={"Retry-After": "0"}),
            httpx.Response(200, json={"jobs": []}),
        ]
    )
    async with PoliteClient(settings) as client:
        data = await client.get_json(URL)
    assert data == {"jobs": []}
    assert route.call_count == 2


@respx.mock
async def test_404_is_not_retried(settings):
    route = respx.get(URL).mock(return_value=httpx.Response(404))
    async with PoliteClient(settings) as client:
        response = await client.get(URL)
    assert response.status_code == 404
    assert route.call_count == 1


@respx.mock
async def test_post_not_retried_by_default(settings):
    route = respx.post(URL).mock(return_value=httpx.Response(503))
    async with PoliteClient(settings) as client:
        response = await client.post(URL, json={})
    assert response.status_code == 503
    assert route.call_count == 1


def test_parse_retry_after():
    assert parse_retry_after("5") == 5.0
    assert parse_retry_after(None) is None
    assert parse_retry_after("garbage") is None


def test_circuit_breaker_decisions():
    now = datetime(2026, 11, 28, 6, 30)
    assert circuit_after_failure("closed", 1) == ("closed", 2, False)
    assert circuit_after_failure("closed", 2) == ("open", 3, True)
    assert circuit_after_failure("half_open", 0) == ("open", 1, True)
    assert circuit_check("open", now - timedelta(hours=1), now) == (False, "open")
    assert circuit_check("open", now - timedelta(hours=25), now) == (True, "half_open")
    assert circuit_check("closed", None, now) == (True, "closed")
