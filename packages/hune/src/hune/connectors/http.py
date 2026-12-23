"""A small HTTP client that behaves: identified, spaced out, and patient when a server struggles."""

from __future__ import annotations

import random
import time
from collections.abc import Callable
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

RETRYABLE = {429, 500, 502, 503, 504}


class PoliteClient:
    def __init__(
        self,
        user_agent: str,
        min_interval_seconds: float = 1.0,
        max_attempts: int = 3,
        max_wait_seconds: float = 120.0,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        jitter: Callable[[], float] = random.random,
    ) -> None:
        self._client = httpx.Client(
            headers={"User-Agent": user_agent, "Accept": "application/json"},
            timeout=30,
            follow_redirects=True,
            transport=transport,
        )
        self._interval = min_interval_seconds
        self._attempts = max_attempts
        self._max_wait = max_wait_seconds
        self._sleep = sleep
        self._clock = clock
        self._jitter = jitter
        self._last: float | None = None

    def get_json(self, url: str, params: dict[str, Any] | None = None) -> Any:
        """GET a JSON document. Network errors, 429 and 5xx answers are tried again."""
        return self._get(url, params).json()

    def get_text(self, url: str, params: dict[str, Any] | None = None) -> str:
        """GET a page as text, with the same patience."""
        return self._get(url, params, accept="text/html, text/plain").text

    def _get(
        self, url: str, params: dict[str, Any] | None, accept: str | None = None
    ) -> httpx.Response:
        headers = {"Accept": accept} if accept else None
        for attempt in range(1, self._attempts + 1):
            last = attempt == self._attempts
            self._space_out()
            try:
                response = self._client.get(url, params=params, headers=headers)
            except httpx.TransportError:
                if last:
                    raise
                self._sleep(self._backoff(attempt))
                continue
            if response.status_code not in RETRYABLE or last:
                response.raise_for_status()
                return response
            wait = self._asked_wait(response) or self._backoff(attempt)
            if wait > self._max_wait:
                response.raise_for_status()
            self._sleep(wait)
        raise AssertionError("unreachable")

    def _space_out(self) -> None:
        if self._last is not None:
            remaining = self._interval - (self._clock() - self._last)
            if remaining > 0:
                self._sleep(remaining)
        self._last = self._clock()

    def _backoff(self, attempt: int) -> float:
        """2 s, 4 s, 8 s, each with up to a second of jitter so that clients do not align."""
        return float(2**attempt) + self._jitter()

    @staticmethod
    def _asked_wait(response: httpx.Response) -> float | None:
        """Retry-After, given in seconds or as a date."""
        header = response.headers.get("Retry-After", "").strip()
        if header.isdigit():
            return float(header)
        try:
            until = parsedate_to_datetime(header)
        except (TypeError, ValueError):
            return None
        return max(0.0, (until - datetime.now(UTC)).total_seconds())
