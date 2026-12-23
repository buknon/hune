"""Launch Library 2 connector (The Space Devs, API 2.3.0).

The free tier allows 15 calls per hour and per IP address. One run makes two calls: the coming
launches, and the last flown ones, because the result of a flight can be revised days later.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from hune.connectors.http import PoliteClient
from hune.core.contracts import RawItem
from hune.core.ports import Batch

LAUNCH = "ll2.launch"


class LaunchLibraryConnector:
    def __init__(
        self,
        source_id: str,
        client: PoliteClient,
        search: str,
        base_url: str = "https://ll.thespacedevs.com/2.3.0",
        limit: int = 10,
        recent: int = 3,
    ) -> None:
        self.source_id = source_id
        self._client = client
        self._search = search
        self._base = base_url.rstrip("/")
        self._limit = limit
        self._recent = recent

    def fetch(self) -> Iterable[Batch]:
        now = datetime.now(UTC)
        query = {"search": self._search, "mode": "normal"}
        coming = self._client.get_json(
            f"{self._base}/launches/upcoming/", {**query, "limit": self._limit}
        )
        flown = self._client.get_json(
            f"{self._base}/launches/previous/", {**query, "limit": self._recent}
        )
        return [self.parse(self.source_id, page, now) for page in (coming, flown)]

    @staticmethod
    def parse(source_id: str, response: dict[str, Any], now: datetime) -> Batch:
        return Batch([_to_item(source_id, launch, now) for launch in response["results"]], now)


def _to_item(source_id: str, launch: dict[str, Any], now: datetime) -> RawItem:
    return RawItem(
        source_id=source_id,
        item_id=launch["id"],
        revision=launch["last_updated"],
        content_type=LAUNCH,
        url=launch["url"],
        published_at=launch["last_updated"],
        fetched_at=now,
        payload=launch,
    )
