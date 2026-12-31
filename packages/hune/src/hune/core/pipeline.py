"""Wires the steps together. Contains no domain knowledge and no source knowledge.

One bad input never stops a run: a failing source, an unreadable file, a document the pack cannot
read or a segment the extractor cannot handle is set aside, counted, and shown in the digest.
"""

from __future__ import annotations

import json
import logging
import re
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime

from hune.core.contracts import (
    Claim,
    Fact,
    FactView,
    HeldClaim,
    Quarantined,
    RawItem,
    RunawaySegment,
    Segment,
    fingerprint,
)
from hune.core.files import Files
from hune.core.journal import Collection, Journal, SourceReport
from hune.core.ports import Connector, DomainPack, Draft, Extractor, Postponed, Runaway
from hune.core.raw_store import RawStore
from hune.core.reconcile import compare, reconcile

log = logging.getLogger("hune")


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().casefold()


def _short(error: Exception) -> str:
    text = str(error).splitlines()[0][:160] if str(error) else ""
    return f"{type(error).__name__}: {text}".rstrip(": ")


def _by_fingerprint(found: RunawaySegment) -> str:
    return found.fingerprint


def _marker_ceiling(text: str) -> int | None:
    """The ceiling in a `.runaway` marker: a bare number (older), or JSON naming the segment."""
    try:
        value = json.loads(text)
        ceiling = value["max_tokens"] if isinstance(value, dict) else value
        return None if isinstance(ceiling, bool) else int(ceiling)
    except (ValueError, KeyError, TypeError):
        return None


class Pipeline:
    def __init__(
        self,
        pack: DomainPack,
        connectors: list[Connector],
        extractor: Extractor,
        files: Files,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.pack = pack
        self.connectors = connectors
        self.extractor = extractor
        self.files = files
        self.raw_store = RawStore(files)
        self.journal = Journal(files)
        self.rejected: Counter[str] = Counter()
        self.quarantined: dict[str, Quarantined] = {}
        self.postponed = 0
        self.runaway = 0  # segments whose extraction ran away, kept or new
        self.runaway_segments: dict[str, RunawaySegment] = {}  # by fingerprint
        self._clock = clock
        self._unread: set[str] = set()  # segments without an answer in this run, by fingerprint
        # Each claim with the fingerprint of its segment, None when no segment was extracted.
        self._claims_of: dict[tuple[str, str, str], list[tuple[str | None, Claim]]] = {}
        self._drafts_of: dict[str, list[Draft]] = {}
        self._kept: dict[str, str] | None = None  # extractions of a costly extractor
        self._documents = 0

    # --- Collecting -------------------------------------------------------------------------

    def collect(self) -> Collection:
        """Run every connector. One failing source never stops the others."""
        started = self._clock()
        sources: dict[str, SourceReport] = {}
        for connector in self.connectors:
            seen = written = removed = 0
            try:
                for batch in connector.fetch():
                    stored = self.raw_store.add(connector.source_id, batch)
                    seen, written = seen + stored.seen, written + stored.written
                    removed += stored.removed
            except Exception as error:
                log.warning("source %s failed: %s", connector.source_id, _short(error))
                log.debug("details", exc_info=True)
                report = SourceReport(
                    status="failed",
                    seen=seen,
                    written=written,
                    removed=removed,
                    error=_short(error),
                )
            else:
                report = SourceReport(status="ok", seen=seen, written=written, removed=removed)
            sources[connector.source_id] = report
        collection = Collection(started_at=started, finished_at=self._clock(), sources=sources)
        self.journal.record(collection)
        return collection

    # --- Facts --------------------------------------------------------------------------------

    def facts(
        self, moment: datetime, unread: frozenset[str] = frozenset()
    ) -> tuple[list[Fact], list[HeldClaim]]:
        """Rebuild the facts as they were known at `moment`, without the segments in `unread`."""
        revisions, unreadable = self.raw_store.read(moment)
        for problem in unreadable:
            self._quarantine(problem.where, problem.reason)
        # Only the latest revision of a document counts: an edit replaces what it used to say,
        # and a document removed by its source says nothing any more.
        latest = {(r.source_id, r.item_id): r for r in revisions}
        self._documents = len(latest)
        present = [raw for raw in latest.values() if not raw.removed]
        # A costly extractor may stop at its ceiling: the most recent documents are read first, so
        # that a backlog never delays the news. The claims keep their order.
        for raw in sorted(present, key=lambda r: (r.fetched_at, r.published_at), reverse=True):
            self._claims(raw)
        claims = [
            claim
            for raw in present
            for segment, claim in self._claims(raw)
            if segment is None or segment not in unread
        ]
        return reconcile(claims, self.pack)

    def view(
        self, since: datetime, until: datetime, collection: Collection | None = None
    ) -> FactView:
        """What changed between two moments. By default, `collection` is the last before `until`."""
        # The later state first: it holds the news, and the ceiling of the extractor is shared.
        after, held = self.facts(until)
        documents = self._documents
        # What the last digest had not read was not told to the reader: it is not known "before",
        # even when it has been extracted since.
        before, _ = self.facts(since, unread=self.journal.unread_segments(since))
        collection = collection or self.journal.last_collection(until)
        return FactView(
            subject=self.pack.name,
            since=since,
            until=until,
            changes=tuple(compare(before, after, self.pack)),
            held=tuple(held),
            collected_at=collection.started_at if collection else None,
            unread_sources=collection.unread if collection else (),
            silent_sources=collection.silent if collection else (),
            quarantined=tuple(self.quarantined.values()),
            postponed=self.postponed,
            runaway=self.runaway,
            runaway_segments=tuple(sorted(self.runaway_segments.values(), key=_by_fingerprint)),
            unread_segments=tuple(sorted(self._unread)),
            documents=documents,
            facts=len(after),
            rejected=sum(self.rejected.values()),
            pack_version=self.pack.version,
            extractor_version=self.extractor.version,
        )

    def _quarantine(self, where: str, reason: str) -> None:
        if where not in self.quarantined:
            log.warning("set aside %s: %s", where, reason)
            self.quarantined[where] = Quarantined(where=where, reason=reason)

    def _claims(self, raw: RawItem) -> list[tuple[str | None, Claim]]:
        """Claims of one revision, computed once per run."""
        key = (raw.source_id, raw.item_id, raw.revision)
        if key not in self._claims_of:
            try:
                self._claims_of[key] = self._read(raw)
            except Exception as error:
                log.debug("details", exc_info=True)
                self._quarantine(f"{raw.source_id}: {raw.url or raw.item_id}", _short(error))
                self._claims_of[key] = []
        return self._claims_of[key]

    def _read(self, raw: RawItem) -> list[tuple[str | None, Claim]]:
        reading = self.pack.read(raw)
        claims: list[tuple[str | None, Claim]] = [(None, claim) for claim in reading.claims]
        for segment in reading.segments:
            for draft in self._drafts(segment, raw):
                quote = _squash(draft.quote)
                if not quote or quote not in _squash(segment.text):
                    self.rejected["quote not found in the source text"] += 1
                    continue
                try:
                    claim = self.pack.normalise(draft, segment, raw, self.extractor.version)
                except Exception:
                    log.debug("details", exc_info=True)
                    self.rejected["draft the domain pack cannot read"] += 1
                    continue
                if claim is None:
                    self.rejected["refused by the domain pack"] += 1
                else:
                    claims.append((segment.fingerprint, claim))
        stamp = {"credit": raw.credit, "tentative": raw.tentative}
        return [(segment, claim.model_copy(update=stamp)) for segment, claim in claims]

    def _runaway_kept(self, name: str) -> bool:
        """A runaway is kept for the ceiling it ran at; a higher ceiling asks again."""
        kept = (self._kept or {}).get(f"{name}.runaway")
        if kept is None:
            return False
        ceiling = _marker_ceiling(kept)
        if ceiling is None:
            return False  # a damaged marker is extracted again
        # shortcut: an extractor without max_tokens keeps its markers for good (ceiling 0), only
        # Bedrock raises Runaway today; give the port a ceiling if another extractor does.
        return ceiling >= getattr(self.extractor, "max_tokens", 0)

    def _runaway(self, segment: Segment, raw: RawItem, ceiling: int) -> RunawaySegment:
        """Count a segment the model gave up on, and name it and where it came from."""
        self.runaway += 1
        self._unread.add(segment.fingerprint)
        found = RunawaySegment(
            fingerprint=segment.fingerprint,
            source=raw.source_id,
            url=raw.url,
            item_id=raw.item_id,
            revision=raw.revision,
            max_tokens=ceiling,
        )
        self.runaway_segments[found.fingerprint] = found
        return found

    def _drafts(self, segment: Segment, raw: RawItem) -> list[Draft]:
        """Extract once per distinct segment: an edited document only pays for its new lines."""
        schema = json.dumps(dict(self.pack.schema), sort_keys=True)
        key = fingerprint(self.extractor.version, self.pack.prompt, schema, segment.fingerprint)
        if key in self._drafts_of:
            return self._drafts_of[key]
        name = f"extractions/{key}.json"
        drafts: list[Draft] | None = None
        if self.extractor.costly:
            if self._kept is None:  # read once per run
                self._kept = self.files.read_many(self.files.keys("extractions/"))
            if name not in self._kept and self._runaway_kept(name):
                self._runaway(segment, raw, _marker_ceiling(self._kept[f"{name}.runaway"]) or 0)
                self._drafts_of[key] = []
                return []
            if name in self._kept:
                try:
                    drafts = [Draft.model_validate(d) for d in json.loads(self._kept[name])]
                except ValueError:
                    drafts = None  # a damaged entry is extracted again
        if drafts is None:
            try:
                drafts = self.extractor.extract(segment, self.pack)
            except Postponed:
                self.postponed += 1
                self._unread.add(segment.fingerprint)
                self._drafts_of[key] = []
                return []
            except Runaway as error:
                found = self._runaway(segment, raw, error.ceiling)
                log.warning(
                    "answer cut at %d tokens: no draft for segment %s (%s: %s)",
                    error.ceiling,
                    segment.fingerprint,
                    raw.source_id,
                    raw.url or raw.item_id,
                )
                if self.extractor.costly:
                    self.files.write(f"{name}.runaway", found.model_dump_json())
                self._drafts_of[key] = []
                return []
            except Exception as error:
                log.debug("details", exc_info=True)
                where = f"{raw.source_id}: {raw.url or raw.item_id}, segment {segment.fingerprint}"
                self._quarantine(where, f"not extracted, {_short(error)}")
                self._unread.add(segment.fingerprint)
                self._drafts_of[key] = []  # tried once per run, and again at the next run
                return []
            if self.extractor.costly:
                text = json.dumps([d.model_dump() for d in drafts], ensure_ascii=False)
                self.files.write(name, text)
        self._drafts_of[key] = drafts
        return drafts
