"""Immutable store of everything received, one file per revision of each document."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import NamedTuple

from hune.core.contracts import Quarantined, RawItem, fingerprint
from hune.core.files import Files
from hune.core.ports import Batch


class Stored(NamedTuple):
    seen: int  # documents in the answer
    written: int  # new revisions
    removed: int  # documents that left a full list


class RawStore:
    """Reads every stored revision once per run, then answers from memory.

    Revisions never change, so what was read stays true. This also keeps the number of requests
    to a remote store down to one pass.
    """

    def __init__(self, files: Files) -> None:
        self.files = files
        self._revisions: dict[tuple[str, str], list[RawItem]] | None = None
        self._unreadable: list[Quarantined] = []

    def add(self, source_id: str, batch: Batch) -> Stored:
        """Store the items whose content changed, and note the ones that left a full list."""
        known = self._load()
        items = list(batch.items)
        seen = len(items) if batch.answered is None else batch.answered
        written = 0
        for item in items:
            latest = (known.get((source_id, item.item_id)) or [None])[-1]
            if latest and (latest.revision, latest.removed) == (item.revision, item.removed):
                continue
            self._write(item)
            written += 1
        removed = 0
        # An empty answer proves nothing: it is reported as a silent source, not as deletions.
        if batch.complete_since is not None and seen:
            present = {item.item_id for item in items}
            for (source, item_id), revisions in list(known.items()):
                latest = revisions[-1]
                if (
                    source == source_id
                    and item_id not in present
                    and not latest.removed
                    and latest.published_at >= batch.complete_since
                ):
                    gone = {"removed": True, "revision": "removed", "fetched_at": batch.fetched_at}
                    self._write(latest.model_copy(update=gone))
                    removed += 1
        return Stored(seen, written, removed)

    def read(self, moment: datetime) -> tuple[list[RawItem], list[Quarantined]]:
        """All revisions known at `moment`, oldest first, and the files that cannot be read."""
        known = [i for revisions in self._load().values() for i in revisions]
        known = [i for i in known if i.fetched_at <= moment]
        known.sort(key=lambda i: (i.fetched_at, i.source_id, i.item_id, i.revision))
        return known, list(self._unreadable)

    def _load(self) -> dict[tuple[str, str], list[RawItem]]:
        if self._revisions is None:
            self._revisions = {}
            keys = self.files.keys("raw/")
            for key, text in sorted(self.files.read_many(keys).items()):
                try:
                    self._remember(RawItem.model_validate_json(text))
                except ValueError as error:
                    where = self.files.describe(key)
                    self._unreadable.append(Quarantined(where=where, reason=_short(error)))
        return self._revisions

    def _remember(self, item: RawItem) -> None:
        assert self._revisions is not None
        revisions = self._revisions.setdefault((item.source_id, item.item_id), [])
        revisions.append(item)
        revisions.sort(key=lambda i: i.fetched_at)

    def _write(self, item: RawItem) -> None:
        self._load()
        stamp = f"{item.fetched_at.astimezone(UTC):%Y%m%dT%H%M%S%fZ}"
        folder = f"raw/{item.source_id}/{fingerprint(item.item_id)}"
        key = f"{folder}/{stamp}_{fingerprint(item.revision)}.json"
        self.files.write(key, item.model_dump_json(indent=2))
        self._remember(item)


def _short(error: Exception) -> str:
    return f"{type(error).__name__}: {str(error).splitlines()[0][:160]}"
