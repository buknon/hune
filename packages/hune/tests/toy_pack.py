"""The smallest useful domain pack: boats in a harbour. Read it before writing your own.

It reads lines such as "Ferry arrives at north dock", each with the people who saw it. Each of them
is cited by a link to "https://<name>.example".
"""

from __future__ import annotations

import re
from datetime import date, timedelta

from hune.core.contracts import Claim, Link, RawItem
from hune.core.ports import Batch, Draft, Reading, Segment
from hune.toolkit.publishers import Publishers
from hune.toolkit.text import as_when

LINE = re.compile(r"^(?P<boat>[A-Z]\w+) (?P<verb>arrives|sails)(?: (?:at|from) (?P<dock>[\w ]+))?$")
PUBLISHERS = [
    {"key": "office", "name": "Harbour office", "tier": "official", "match": ["office.example"]},
    {"key": "alice", "name": "Alice", "tier": "observer", "match": ["alice"]},
    {"key": "bob", "name": "Bob", "tier": "observer", "match": ["bob"]},
]


class LogConnector:
    """Reads a saved page of the harbour log: {"id": ..., "lines": [{"day", "text", "by"}]}."""

    @staticmethod
    def parse(source_id, response, now):
        item = RawItem(
            source_id=source_id,
            item_id=response["id"],
            revision=str(response["lines"]),
            content_type="log",
            url="https://example.org/page",
            published_at=now,
            fetched_at=now,
            payload={"lines": response["lines"]},
        )
        return Batch([item], now)


class Probe:
    """A connector that keeps what it is given, to check what a pipeline file provides."""

    def __init__(self, source_id, client):
        self.source_id, self.client = source_id, client

    def fetch(self):
        return []


class HarbourPack:
    name = "harbour"
    version = "1"
    timezone = "UTC"
    prompt = "Extract the boats that arrive or sail."
    schema = {  # noqa: RUF012
        "type": "object",
        "additionalProperties": False,
        "required": ["claims"],
        "properties": {
            "claims": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["type", "entity", "quote", "dock"],
                    "properties": {
                        "type": {"type": "string", "enum": ["arrives", "sails"]},
                        "entity": {"type": "string"},
                        "quote": {"type": "string"},
                        "dock": {"type": ["string", "null"]},
                    },
                },
            }
        },
    }

    def __init__(self) -> None:
        self.publishers = Publishers(PUBLISHERS)

    def read(self, raw):
        return Reading(
            segments=[
                Segment(
                    text=line["text"],
                    when=as_when(date.fromisoformat(line["day"])),
                    links=tuple(
                        Link(label=who, url=f"https://{who}.example") for who in line["by"]
                    ),
                )
                for line in raw.payload["lines"]
            ]
        )

    def extract_with_rules(self, segment):
        found = LINE.match(segment.text)
        if not found:
            return []
        dock = {"dock": found["dock"]}
        return [
            Draft(type=found["verb"], entity=found["boat"], quote=segment.text, attributes=dock)
        ]

    def normalise(self, draft, segment, raw, by):
        if draft.entity not in segment.text:
            return None
        return Claim(
            kind="event",
            type=draft.type,
            entity=draft.entity,
            when=segment.when,
            attributes={k: v for k, v in draft.attributes.items() if v},
            origins=self.publishers.cited(segment.links),
            quote=draft.quote,
            source_id=raw.source_id,
            item_id=raw.item_id,
            revision=raw.revision,
            observed_at=raw.observed_at,
            extractor=by,
        )

    def date_tolerance(self, claim_type, same_source):
        return timedelta(days=0 if same_source else 1)

    def refine(self, key, a, b):
        """ "north dock" is more precise than "harbour"."""
        if "harbour" in (a, b):
            return b if a == "harbour" else a
        return None

    def compatible(self, merged):
        return True

    def group(self, fact):
        return (1, "Port")

    def describe(self, fact, previous=None):
        dock = fact.attributes.get("dock")
        return f"{fact.entity} {fact.type}" + (f" at {dock}" if dock else "")
