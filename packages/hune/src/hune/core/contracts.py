"""The three contracts of the pipeline: RawItem, Claim and FactView.

Everything else (connectors, domain packs, extractors, renderers) depends on this module.
This module depends on nothing in the package. The words are defined in docs/glossary.md.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Any, Literal
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

Scalar = str | int | float | bool | None


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


def fingerprint(*parts: object) -> str:
    """A short, stable identifier computed from content."""
    return hashlib.sha256("\x1f".join(str(p) for p in parts).encode()).hexdigest()[:16]


class Link(Frozen):
    label: str
    url: str


# --- Contract 1: connector -> core -------------------------------------------------------------


class RawItem(Frozen):
    """One version of one source document, exactly as received.

    `revision` is set by the connector from the fields that carry meaning. Hashing the whole
    payload would create a new revision each time a vote counter moves.
    """

    source_id: str
    item_id: str
    revision: str
    content_type: str
    url: str
    published_at: AwareDatetime
    updated_at: AwareDatetime | None = None
    fetched_at: AwareDatetime
    payload: dict[str, Any]
    credit: Link | None = None  # the source to name next to the facts it brought
    tentative: bool = False  # True when the source itself presents the item as unsure
    removed: bool = False  # True when the document left a source that publishes its full list

    @property
    def observed_at(self) -> datetime:
        return self.updated_at or self.published_at


# --- Contract 2: domain pack / extractor -> core -----------------------------------------------


class Precision(StrEnum):
    SECOND = "second"
    MINUTE = "minute"
    HOUR = "hour"
    DAY = "day"
    WEEK = "week"
    MONTH = "month"
    QUARTER = "quarter"
    HALF = "half"
    YEAR = "year"

    @property
    def is_clock_time(self) -> bool:
        return self in (Precision.SECOND, Precision.MINUTE, Precision.HOUR)


class When(Frozen):
    at: AwareDatetime
    precision: Precision = Precision.DAY

    @classmethod
    def day(cls, year: int, month: int, day: int) -> When:
        return cls(at=datetime(year, month, day, tzinfo=UTC))

    def local_day(self, zone: ZoneInfo) -> date:
        """The day to show. A clock time is moved to `zone`; a plain date is kept as written."""
        return self.at.astimezone(zone).date() if self.precision.is_clock_time else self.at.date()


class Segment(Frozen):
    """The smallest piece of text that carries its own date, context and links."""

    text: str
    when: When
    context: str | None = None
    links: tuple[Link, ...] = ()

    @property
    def fingerprint(self) -> str:
        return fingerprint(self.text, self.context, self.when.at.date())


class Origin(Frozen):
    """The publisher: who first published the information, as opposed to the source we read."""

    key: str
    name: str
    tier: Literal["official", "observer", "unknown"] = "unknown"
    url: str | None = None


class Claim(Frozen):
    """What one source item says. Claims are never merged or corrected, only superseded."""

    kind: Literal["event", "state"]
    type: str
    entity: str
    related: tuple[str, ...] = ()
    status: Literal["occurred", "planned", "cancelled"] = "occurred"
    when: When
    attributes: dict[str, Scalar] = Field(default_factory=dict)
    origins: tuple[Origin, ...] = ()
    quote: str
    source_id: str
    item_id: str
    revision: str
    observed_at: AwareDatetime
    extractor: str
    # Copied from the raw item by the pipeline.
    credit: Link | None = None
    tentative: bool = False


# --- Contract 3: core -> renderer --------------------------------------------------------------


class Reliability(StrEnum):
    """Who stands behind everything a fact says. Publishers that only say a part do not count."""

    OFFICIAL = "official"  # at least one official publisher
    CORROBORATED = "corroborated"  # two or more observers
    REPORTED = "reported"  # anything less


class Fact(Frozen):
    """One thing that happened (event) or one current value (state), with all its claims."""

    kind: Literal["event", "state"]
    type: str
    entity: str
    related: tuple[str, ...] = ()
    status: Literal["occurred", "planned", "cancelled"] = "occurred"
    when: When
    attributes: dict[str, Scalar] = Field(default_factory=dict)
    reliability: Reliability
    origins: tuple[Origin, ...] = ()  # publishers that state the whole fact
    partial_origins: tuple[Origin, ...] = ()  # publishers that state a part of it
    claims: tuple[Claim, ...]


class Change(Frozen):
    action: Literal["new", "updated", "retracted"]
    fact: Fact
    previous: Fact | None = None


class HeldClaim(Frozen):
    """A claim that fits several facts. It is reported, not merged at random."""

    claim: Claim
    reason: str


class Quarantined(Frozen):
    """Something that could not be read. It is set aside and counted, and the run goes on."""

    where: str
    reason: str


class RunawaySegment(Frozen):
    """A segment the model gave up on, at its output ceiling, and the document it came from."""

    fingerprint: str
    source: str
    url: str
    item_id: str
    revision: str
    max_tokens: int  # the ceiling the answer was cut at


class FactView(Frozen):
    """All a renderer may see. Renderers never read sources or raw items."""

    subject: str
    since: AwareDatetime
    until: AwareDatetime
    changes: tuple[Change, ...]
    held: tuple[HeldClaim, ...] = ()
    # A silent digest must not hide what was not read.
    collected_at: AwareDatetime | None = None
    unread_sources: tuple[str, ...] = ()  # failed at the last collection
    silent_sources: tuple[str, ...] = ()  # answered with nothing
    quarantined: tuple[Quarantined, ...] = ()
    postponed: int = 0  # segments left for a later run by an extractor that reached its ceiling
    runaway: int = 0  # segments the model gave up on, at its output ceiling
    # Fingerprints of every segment without an answer. The next digest announces what they say.
    unread_segments: tuple[str, ...] = ()
    # The runaway segments by name, apart from the postponed ones. Absent from older archives.
    runaway_segments: tuple[RunawaySegment, ...] = ()
    documents: int = 0
    facts: int = 0
    rejected: int = 0
    pack_version: str = ""
    extractor_version: str = ""
