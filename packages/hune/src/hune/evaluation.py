"""Scores an extractor against annotated text. Same measure for the rules and for the LLM."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path

import yaml

from hune.core.contracts import Claim, RawItem, Segment, When
from hune.core.ports import DomainPack, Extractor, Runaway

Key = tuple[str, str, str, str, frozenset]


@dataclass
class Score:
    segments: int = 0
    runaway: int = 0  # cases cut at the output ceiling: no drafts, their facts count as missed
    found: int = 0
    missed: list[str] = field(default_factory=list)
    wrong: list[str] = field(default_factory=list)
    # Superset reading: a draft is right when it carries all the expected attributes, extras
    # tolerated. Counts only, the lists above describe the strict reading.
    superset_right: int = 0
    superset_wrong: int = 0
    superset_found: int = 0
    superset_missed: int = 0

    @property
    def precision(self) -> float:
        returned = self.found + len(self.wrong)
        return self.found / returned if returned else 1.0

    @property
    def recall(self) -> float:
        expected = self.found + len(self.missed)
        return self.found / expected if expected else 1.0

    @property
    def superset_precision(self) -> float:
        returned = self.superset_right + self.superset_wrong
        return self.superset_right / returned if returned else 1.0

    @property
    def superset_recall(self) -> float:
        expected = self.superset_found + self.superset_missed
        return self.superset_found / expected if expected else 1.0

    def report(self) -> str:
        lines = [
            f"segments  {self.segments}",
            f"precision {self.precision:.0%} ({self.found} right, {len(self.wrong)} wrong)",
            f"recall    {self.recall:.0%} ({self.found} found, {len(self.missed)} missed)",
            f"superset precision {self.superset_precision:.0%} "
            f"({self.superset_right} right, {self.superset_wrong} wrong)",
            f"superset recall    {self.superset_recall:.0%} "
            f"({self.superset_found} found, {self.superset_missed} missed)",
        ]
        if self.runaway:
            lines.insert(1, f"runaway   {self.runaway} (cut at the ceiling, counted as missed)")
        lines += [f"  missed: {m}" for m in self.missed]
        lines += [f"  wrong:  {w}" for w in self.wrong]
        return "\n".join(lines)


def evaluate(extractor: Extractor, pack: DomainPack, golden: Path) -> Score:
    score = Score()
    for case in yaml.safe_load(golden.read_text(encoding="utf-8")):
        score.segments += 1
        day = case["date"]
        at = datetime(day.year, day.month, day.day, tzinfo=UTC)
        segment = Segment(text=case["text"], context=case.get("context"), when=When(at=at))
        raw = RawItem(
            source_id="golden",
            item_id="golden",
            revision="1",
            content_type="golden",
            url="",
            published_at=at,
            fetched_at=at,
            payload={},
        )
        try:
            drafts = extractor.extract(segment, pack)
        except Runaway:
            score.runaway += 1
            drafts = []
        claims = [pack.normalise(d, segment, raw, extractor.version) for d in drafts]
        actual = {_key(c) for c in claims if c is not None}
        expected = {_expected(e, day) for e in case["expect"]}
        score.found += len(actual & expected)
        score.missed += [f"{_show(k)} <- {case['text']}" for k in expected - actual]
        score.wrong += [f"{_show(k)} <- {case['text']}" for k in actual - expected]
        right = [a for a in actual if any(_covers(a, e) for e in expected)]
        found = [e for e in expected if any(_covers(a, e) for a in actual)]
        score.superset_right += len(right)
        score.superset_wrong += len(actual) - len(right)
        score.superset_found += len(found)
        score.superset_missed += len(expected) - len(found)
    return score


def _key(claim: Claim) -> Key:
    day = claim.when.at.date().isoformat()
    return claim.type, claim.entity, claim.status, day, frozenset(claim.attributes.items())


def _covers(actual: Key, expected: Key) -> bool:
    """Same type, entity, status and date, and every expected attribute present."""
    return actual[:4] == expected[:4] and expected[4] <= actual[4]


def _expected(entry: dict, default_day: date) -> Key:
    known = {"type", "entity", "status", "date"}
    attributes = frozenset((k, v) for k, v in entry.items() if k not in known)
    day = entry.get("date", default_day).isoformat()
    return entry["type"], entry["entity"], entry.get("status", "occurred"), day, attributes


def _show(key: Key) -> str:
    return " ".join([*key[:4], *(f"{k}={v}" for k, v in sorted(key[4]))])
