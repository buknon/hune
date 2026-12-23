"""FAA connector: the public list of temporary flight restrictions (tfr.faa.gov).

A restriction for space operations, or a hazard area near a launch site, is evidence that a
flight was planned for given days, published by an authority that is not the launch company.
The list only shows the restrictions in force: a notice disappears soon after it expires, so
each run keeps what it sees. The notices are stored and not interpreted yet (ADR 0005).
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from hune.connectors.http import PoliteClient
from hune.core.contracts import Link, RawItem, fingerprint
from hune.core.ports import Batch

NOTICE = "faa.tfr"
LIST = "https://tfr.faa.gov/tfrapi/exportTfrList"
SITE = "https://tfr.faa.gov/"
EVERYTHING = datetime(1970, 1, 1, tzinfo=UTC)


class FaaTfrConnector:
    def __init__(
        self,
        source_id: str,
        client: PoliteClient,
        states: list[str],
        types: list[str],
        url: str = LIST,
    ) -> None:
        self.source_id = source_id
        self._client = client
        self._states = states
        self._types = types
        self._url = url

    def fetch(self) -> Iterable[Batch]:
        notices = self._client.get_json(self._url)
        now = datetime.now(UTC)
        return [self.parse(self.source_id, notices, now, self._states, self._types)]

    @staticmethod
    def parse(
        source_id: str,
        response: list[dict[str, Any]],
        now: datetime,
        states: list[str] | None = None,
        types: list[str] | None = None,
    ) -> Batch:
        """Keep the notices of the chosen states and types. Without a choice, keep them all."""
        kept = [
            notice
            for notice in response
            if (states is None or notice.get("state") in states)
            and (types is None or notice.get("type") in types)
        ]
        items = [_to_item(source_id, notice, now) for notice in kept]
        # The answer is the full list of what is in force: a missing notice has expired.
        return Batch(items, now, complete_since=EVERYTHING, answered=len(response))


def _to_item(source_id: str, notice: dict[str, Any], now: datetime) -> RawItem:
    content = {key: notice.get(key) for key in ("type", "facility", "state", "description")}
    created = datetime.strptime(notice["creation_date"], "%m/%d/%Y").replace(tzinfo=UTC)
    return RawItem(
        source_id=source_id,
        item_id=notice["notam_id"],
        revision=fingerprint(sorted(content.items())),
        content_type=NOTICE,
        url=SITE,
        published_at=created,
        fetched_at=now,
        payload={
            **content,
            "notam_id": notice["notam_id"],
            "creation_date": notice["creation_date"],
        },
        credit=Link(label="FAA", url=SITE),
    )
