"""Extension points. Implement one of these protocols to plug a component in."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Protocol

from pydantic import Field

from hune.core.contracts import Claim, Fact, FactView, Frozen, RawItem, Scalar, Segment


@dataclass(frozen=True)
class Batch:
    """What one answer of a source holds.

    `complete_since` is set by a source that publishes its full list: every document published
    after that time and missing from the answer has been removed by the source.

    `answered` is the number of records in the answer when the connector only keeps a part of
    them. It tells a source that has nothing for us today from a source that answers nothing.
    """

    items: Iterable[RawItem]
    fetched_at: datetime
    complete_since: datetime | None = None
    answered: int | None = None


class Runaway(Exception):
    """Raised by an extractor whose call stopped at its output ceiling, without an answer.

    The same input will probably do it again, so the pipeline keeps a marker with the ceiling
    (not an empty extraction), counts the segment and shows it. A higher ceiling asks again.
    """

    def __init__(self, ceiling: int) -> None:
        super().__init__(f"answer cut at {ceiling} tokens")
        self.ceiling = ceiling


class Postponed(Exception):
    """Raised by an extractor that has reached its ceiling for this run.

    The segment is not a failure: it is counted, and extracted at a later run.
    """


class Connector(Protocol):
    """Fetches source documents. Knows an API, leaves their meaning to the domain pack."""

    source_id: str

    def fetch(self) -> Iterable[Batch]: ...

    @staticmethod
    def parse(source_id: str, response: dict[str, Any], now: datetime) -> Batch:
        """Read one response of the API. Also used to replay the responses saved on disk."""
        ...


class Draft(Frozen):
    """What an extractor returns, before the domain pack checks and normalises it."""

    type: str
    entity: str
    quote: str
    related: tuple[str, ...] = ()
    status: str = "occurred"
    occurred_on: str | None = None
    attributes: dict[str, Scalar] = Field(default_factory=dict)


class Extractor(Protocol):
    """Turns text into drafts.

    `version` must change when the output may change. `costly` tells the pipeline to keep the
    drafts of each segment, so that a text is only paid for once.
    """

    version: str
    costly: bool

    def extract(self, segment: Segment, pack: DomainPack) -> list[Draft]: ...


class Renderer(Protocol):
    """Turns a FactView into a deliverable."""

    def render(self, view: FactView, pack: DomainPack) -> str: ...


@dataclass(frozen=True)
class Reading:
    """How a pack reads a raw item: ready-made claims, text to extract from, or both."""

    claims: list[Claim] = field(default_factory=list)
    segments: list[Segment] = field(default_factory=list)


class DomainPack(Protocol):
    """All the meaning of one subject: vocabulary, reading rules, merging rules, wording."""

    name: str
    version: str  # changes whenever a file of the pack changes
    timezone: str  # where the events happen: a clock time is shown on its local day
    schema: Mapping[str, Any]
    prompt: str

    def read(self, raw: RawItem) -> Reading: ...

    def extract_with_rules(self, segment: Segment) -> list[Draft]: ...

    def normalise(self, draft: Draft, segment: Segment, raw: RawItem, by: str) -> Claim | None: ...

    def date_tolerance(self, claim_type: str, same_source: bool) -> timedelta:
        """How far apart two claims may date the same event."""
        ...

    def refine(self, key: str, a: Scalar, b: Scalar) -> Scalar:
        """The more precise of two values, or None when they contradict each other."""
        ...

    def compatible(self, merged: Mapping[str, Scalar]) -> bool:
        """Whether merged attributes still describe a single possible event."""
        ...

    def group(self, fact: Fact) -> tuple[int, str]:
        """Rank and title of the section this fact belongs to."""
        ...

    def describe(self, fact: Fact, previous: Fact | None = None) -> str | None:
        """One line of Markdown, or None when the fact is not worth a line.

        The pack escapes what it copies from a source (see `hune.toolkit.text.plain`).
        """
        ...
