"""What each run did, and what each digest said. Kept next to the raw items."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Literal

from pydantic import AwareDatetime

from hune.core.contracts import FactView, Frozen
from hune.core.files import Files

STAMP = "%Y%m%dT%H%M%SZ"


class SourceReport(Frozen):
    status: Literal["ok", "failed"]
    seen: int = 0
    written: int = 0
    removed: int = 0
    error: str | None = None


class Collection(Frozen):
    started_at: AwareDatetime
    finished_at: AwareDatetime
    sources: dict[str, SourceReport]

    @property
    def unread(self) -> tuple[str, ...]:
        return tuple(name for name, report in self.sources.items() if report.status == "failed")

    @property
    def silent(self) -> tuple[str, ...]:
        """Sources that answered with nothing: a changed title or address looks like this."""
        return tuple(name for name, r in self.sources.items() if r.status == "ok" and r.seen == 0)


class Journal:
    def __init__(self, files: Files) -> None:
        self.files = files

    def record(self, collection: Collection) -> None:
        name = f"{collection.started_at.astimezone(UTC):{STAMP}}.json"
        self.files.write(f"runs/{name}", collection.model_dump_json(indent=2))

    def last_collection(self, moment: datetime) -> Collection | None:
        """The last collection started before `moment`."""
        for key in reversed(self.files.keys("runs/")):
            try:
                collection = Collection.model_validate_json(self.files.read(key) or "")
            except ValueError:
                continue
            if collection.started_at <= moment:
                return collection
        return None

    def archive(self, view: FactView, text: str) -> str:
        """Keep the digest as delivered, with the view and the versions that produced it."""
        stem = f"digests/{view.until.astimezone(UTC):{STAMP}}"
        self.files.write(f"{stem}.json", view.model_dump_json(indent=2))
        self.files.write(f"{stem}.md", text)
        return self.files.describe(f"{stem}.md")

    def unread_segments(self, moment: datetime) -> frozenset[str]:
        """The segments that the last digest delivered at or before `moment` had not read."""
        for key in reversed([k for k in self.files.keys("digests/") if k.endswith(".json")]):
            try:
                view = json.loads(self.files.read(key) or "")
                if datetime.fromisoformat(view["until"]) <= moment:
                    # A digest archived before this field existed says nothing.
                    return frozenset(view.get("unread_segments", ()))
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
        return frozenset()

    def last_digest_until(self) -> datetime | None:
        """Where the last delivered digest stopped, which is where the next one starts."""
        for key in reversed([k for k in self.files.keys("digests/") if k.endswith(".json")]):
            try:
                return datetime.fromisoformat(json.loads(self.files.read(key) or "")["until"])
            except (ValueError, KeyError, TypeError):
                continue
        return None
