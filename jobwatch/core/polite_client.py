"""PoliteClient (Bölüm 7.3): httpx + host başına aiolimiter/semaphore + tenacity retry.

Devre kesici durumu Source satırında tutulur; burada yalnızca karar fonksiyonları var.
"""

import asyncio
import ssl
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from enum import StrEnum
from typing import Any
from urllib.parse import urlsplit

import httpx
from aiolimiter import AsyncLimiter
from loguru import logger
from tenacity import (
    AsyncRetrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential_jitter,
)

from jobwatch.config import Settings, get_settings

RETRY_STATUSES = {408, 429, 503}
MAX_ATTEMPTS = 3
MAX_RETRY_AFTER_SECONDS = 120.0


class RetryableStatus(Exception):
    def __init__(self, response: httpx.Response):
        super().__init__(f"HTTP {response.status_code} {response.request.url}")
        self.response = response
        self.retry_after = parse_retry_after(response.headers.get("Retry-After"))


def parse_retry_after(value: str | None) -> float | None:
    if not value:
        return None
    value = value.strip()
    if value.isdigit():
        return float(value)
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    return max(0.0, (when - datetime.now(when.tzinfo)).total_seconds())


_backoff = wait_exponential_jitter(initial=1, max=30, jitter=2)


def _wait(retry_state) -> float:
    exc = retry_state.outcome.exception() if retry_state.outcome else None
    if isinstance(exc, RetryableStatus) and exc.retry_after is not None:
        return min(exc.retry_after, MAX_RETRY_AFTER_SECONDS)
    return _backoff(retry_state)


def host_of(url: str) -> str:
    if "://" not in url:
        return url.lower()
    return (urlsplit(url).hostname or "").lower()


class PoliteClient:
    def __init__(self, settings: Settings | None = None, default_rate: float = 1.0):
        s = settings or get_settings()
        self._client = httpx.AsyncClient(
            http2=True,
            # Windows sertifika deposu: kurumsal TLS denetimi certifi ile reddedilir.
            verify=ssl.create_default_context(),
            headers={
                "User-Agent": s.user_agent,
                "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.8",
            },
            timeout=30,
            follow_redirects=True,
        )
        self._default_rate = default_rate
        self._rates: dict[str, float] = {}
        self._limiters: dict[str, AsyncLimiter] = {}
        self._semaphores: dict[str, asyncio.Semaphore] = {}

    async def __aenter__(self) -> "PoliteClient":
        return self

    async def __aexit__(self, *exc) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._client.aclose()

    def set_host_rate(self, host_or_url: str, rate_per_sec: float) -> None:
        """Kaynağın rate_limit_per_sec değeri (1 = 1 istek/sn, 0.33 = 1 istek/3 sn)."""
        host = host_of(host_or_url)
        self._rates[host] = rate_per_sec
        self._limiters.pop(host, None)

    def _gate(self, host: str) -> tuple[AsyncLimiter, asyncio.Semaphore]:
        if host not in self._limiters:
            rate = self._rates.get(host) or self._default_rate
            self._limiters[host] = AsyncLimiter(rate, 1) if rate >= 1 else AsyncLimiter(1, 1 / rate)
        if host not in self._semaphores:
            self._semaphores[host] = asyncio.Semaphore(1)
        return self._limiters[host], self._semaphores[host]

    async def request(self, method: str, url: str, *, retry: bool = True, **kwargs) -> httpx.Response:
        limiter, semaphore = self._gate(host_of(url))
        attempts = MAX_ATTEMPTS if retry else 1
        retrying = AsyncRetrying(
            stop=stop_after_attempt(attempts),
            wait=_wait,
            retry=retry_if_exception_type((RetryableStatus, httpx.TransportError)),
            reraise=True,
        )
        try:
            async for attempt in retrying:
                with attempt:
                    async with semaphore, limiter:
                        response = await self._client.request(method, url, **kwargs)
                    if response.status_code in RETRY_STATUSES and attempts > 1:
                        logger.warning("{} {} -> {} (yeniden denenecek)", method, url, response.status_code)
                        raise RetryableStatus(response)
                    return response
        except RetryableStatus as exc:
            return exc.response
        raise RuntimeError("unreachable")

    async def get(self, url: str, **kwargs) -> httpx.Response:
        return await self.request("GET", url, **kwargs)

    async def post(self, url: str, *, retry: bool = False, **kwargs) -> httpx.Response:
        # Yalnızca okuma amaçlı POST'lar (Workday) retry=True ile çağrılır.
        return await self.request("POST", url, retry=retry, **kwargs)

    async def get_json(self, url: str, **kwargs) -> Any:
        response = await self.get(url, **kwargs)
        response.raise_for_status()
        return response.json()


class CircuitState(StrEnum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


CIRCUIT_FAILURE_THRESHOLD = 3
CIRCUIT_OPEN_FOR = timedelta(hours=24)


def circuit_check(state: str, opened_at: datetime | None, now: datetime) -> tuple[bool, str]:
    """(istek yapılabilir mi, yeni durum). Open 24 saati doldurunca HalfOpen: önce probe."""
    if state == CircuitState.OPEN:
        if opened_at is None or now - opened_at >= CIRCUIT_OPEN_FOR:
            return True, CircuitState.HALF_OPEN
        return False, CircuitState.OPEN
    return True, state


def circuit_after_success() -> tuple[str, int]:
    return CircuitState.CLOSED, 0


def circuit_after_failure(state: str, consecutive_failures: int) -> tuple[str, int, bool]:
    """(yeni durum, yeni ardışık hata sayısı, devre şimdi mi açıldı)."""
    failures = consecutive_failures + 1
    if state == CircuitState.HALF_OPEN or failures >= CIRCUIT_FAILURE_THRESHOLD:
        return CircuitState.OPEN, failures, True
    return CircuitState.CLOSED, failures, False
