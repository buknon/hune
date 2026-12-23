"""Page connector: keeps the text of a web page each time it changes.

For a page that has no feed and that matters as evidence: a list of official statements, a notice
board. The page is kept whole, as text. Reading it is left to the pack.
"""

from __future__ import annotations

import html
import re
from collections.abc import Iterable
from datetime import UTC, datetime

from hune.connectors.http import PoliteClient
from hune.core.contracts import Link, RawItem, fingerprint
from hune.core.ports import Batch

PAGE = "page.text"
HIDDEN = re.compile(r"<(script|style|noscript)\b.*?</\1>", re.S | re.I)
BREAK = re.compile(r"</?(?:p|div|li|tr|h\d|br|section|article)\b[^>]*>", re.I)
TAG = re.compile(r"<[^>]+>")


def text_of(page: str) -> str:
    """The visible text of an HTML page, one block per line."""
    plain = TAG.sub("", BREAK.sub("\n", HIDDEN.sub("", page)))
    lines = (re.sub(r"\s+", " ", html.unescape(line)).strip() for line in plain.splitlines())
    return "\n".join(line for line in lines if line)


class PageConnector:
    def __init__(self, source_id: str, client: PoliteClient, url: str, name: str) -> None:
        self.source_id = source_id
        self._client = client
        self._url = url
        self._name = name

    def fetch(self) -> Iterable[Batch]:
        page = self._client.get_text(self._url)
        return [self.parse(self.source_id, {"url": self._url, "name": self._name, "page": page})]

    @staticmethod
    def parse(source_id: str, response: dict[str, str], now: datetime | None = None) -> Batch:
        now = now or datetime.now(UTC)
        text = text_of(response["page"])
        item = RawItem(
            source_id=source_id,
            item_id=response["url"],
            revision=fingerprint(text),
            content_type=PAGE,
            url=response["url"],
            published_at=now,
            fetched_at=now,
            payload={"text": text},
            credit=Link(label=response["name"], url=response["url"]),
        )
        return Batch([item] if text else [], now)
