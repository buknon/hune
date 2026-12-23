"""Lemmy connector: threads and comments of a community, written by chosen authors.

Anyone can post a thread with the expected title, so threads are filtered by author too.

Uses API v3 (Lemmy 0.19). Lemmy 1.0 introduces API v4, which this connector does not read yet.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from hune.connectors.http import PoliteClient
from hune.core.contracts import Link, RawItem, fingerprint
from hune.core.ports import Batch

POST = "lemmy.post"
COMMENT = "lemmy.comment"


class LemmyConnector:
    def __init__(
        self,
        source_id: str,
        client: PoliteClient,
        instance: str,
        community: str,
        title_pattern: str,
        authors: list[str],
        max_threads: int = 2,
        thread_authors: list[str] | None = None,
    ) -> None:
        self.source_id = source_id
        self._client = client
        self._api = instance.rstrip("/") + "/api/v3"
        self._community = community
        self._title = re.compile(title_pattern)
        self._authors = set(authors)
        self._thread_authors = set(authors if thread_authors is None else thread_authors)
        self._max_threads = max_threads

    def fetch(self) -> Iterable[Batch]:
        now = datetime.now(UTC)
        listing = self._client.get_json(
            f"{self._api}/post/list",
            {"community_name": self._community, "sort": "New", "limit": 50},
        )
        threads = [
            v
            for v in listing["posts"]
            if self._title.search(v["post"]["name"])
            and v["creator"]["actor_id"] in self._thread_authors
        ]
        threads.sort(key=lambda v: v["post"]["published"], reverse=True)
        items = []
        for thread in threads[: self._max_threads]:
            items.append(_to_item(self.source_id, POST, thread, now))
            comments = self._client.get_json(
                f"{self._api}/comment/list",
                {"post_id": thread["post"]["id"], "sort": "New", "limit": 50, "type_": "All"},
            )
            items += [
                _to_item(self.source_id, COMMENT, view, now)
                for view in comments["comments"]
                if view["creator"]["actor_id"] in self._authors
            ]
        return [Batch(items, now)]

    @staticmethod
    def parse(source_id: str, response: dict[str, Any], now: datetime) -> Batch:
        items = [_to_item(source_id, POST, view, now) for view in response.get("posts", [])]
        items += [_to_item(source_id, COMMENT, view, now) for view in response.get("comments", [])]
        return Batch(items, now)


def _to_item(source_id: str, content_type: str, view: dict[str, Any], now: datetime) -> RawItem:
    record = view["post" if content_type == POST else "comment"]
    body = record.get("body" if content_type == POST else "content") or ""
    hidden = bool(record.get("deleted") or record.get("removed"))
    payload = {
        "text": "" if hidden else body,
        "title": view["post"]["name"],
        "author": view["creator"]["actor_id"],
        "hidden": hidden,
    }
    return RawItem(
        source_id=source_id,
        item_id=record["ap_id"],  # stable across instances, unlike the numeric id
        revision=fingerprint(payload["text"], hidden),
        content_type=content_type,
        url=record["ap_id"],
        published_at=record["published"],
        updated_at=record.get("updated"),
        fetched_at=now,
        payload=payload,
        credit=Link(label="Lemmy", url=record["ap_id"]),
    )
