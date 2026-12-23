"""Pure functions: claims in, facts out. No clock, no storage, no network.

The result never depends on the order in which the claims arrive.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from zoneinfo import ZoneInfo

from hune.core.contracts import (
    Change,
    Claim,
    Fact,
    HeldClaim,
    Origin,
    Reliability,
    Scalar,
)
from hune.core.ports import DomainPack

Key = tuple[str, str, str]


@dataclass
class _Cluster:
    key: Key
    day: date  # the day the cluster is anchored on: later claims are compared to it
    claims: list[Claim]
    attributes: dict[str, Scalar]

    @property
    def weight(self) -> tuple[int, int]:
        return len({c.source_id for c in self.claims}), len(self.claims)


def _known(attributes: dict[str, Scalar]) -> dict[str, Scalar]:
    return {k: v for k, v in attributes.items() if v is not None}


def _key(claim: Claim | Fact) -> Key:
    return claim.type, claim.entity, claim.status


def _merge(
    a: dict[str, Scalar], b: dict[str, Scalar], pack: DomainPack
) -> dict[str, Scalar] | None:
    """Merge two attribute sets, or return None when they contradict each other."""
    left, right = _known(a), _known(b)
    merged = left | right
    for key in left.keys() & right.keys():
        if left[key] != right[key]:
            merged[key] = pack.refine(key, left[key], right[key])
            if merged[key] is None:
                return None
    return merged if pack.compatible(merged) else None


def _may_join(target: _Cluster, group: _Cluster, pack: DomainPack, zone: ZoneInfo) -> bool:
    """Whether two groups of claims, dated on different days, can be one event.

    Two sources that differ by a day may only disagree on the time zone. One source that gives two
    dates means two events.
    """
    kind = group.key[0]
    if abs(group.day - target.day) > pack.date_tolerance(kind, False):
        return False
    return all(
        abs(a.when.local_day(zone) - b.when.local_day(zone)) <= pack.date_tolerance(kind, True)
        for a in target.claims
        for b in group.claims
        if a.source_id == b.source_id
    )


def unique_origins(claims: Iterable[Claim]) -> tuple[Origin, ...]:
    """One entry per publisher: one post read through two sources counts once."""
    seen: dict[str, Origin] = {}
    for claim in claims:
        for origin in claim.origins:
            seen.setdefault(origin.key, origin)
    return tuple(seen.values())


def rate(claims: Iterable[Claim]) -> Reliability:
    """Weigh the publishers behind the claims. The number of sources never counts.

    A claim that its own source calls tentative adds no weight.
    """
    tiers = [o.tier for o in unique_origins(c for c in claims if not c.tentative)]
    if "official" in tiers:
        return Reliability.OFFICIAL
    if tiers.count("observer") >= 2:
        return Reliability.CORROBORATED
    return Reliability.REPORTED


def _to_fact(claims: list[Claim], attributes: dict[str, Scalar], zone: ZoneInfo) -> Fact:
    timed = [c for c in claims if c.when.precision.is_clock_time]
    if timed:
        head = min(timed, key=lambda c: c.when.at)
    else:
        # The day most claims give; the earliest one when they are tied.
        days = Counter(c.when.local_day(zone) for c in claims)
        best = min(days, key=lambda d: (-days[d], d))
        head = next(c for c in claims if c.when.local_day(zone) == best)
    # Only the claims that say everything the fact says can vouch for it.
    whole = [c for c in claims if all(c.attributes.get(k) == v for k, v in attributes.items())]
    origins = unique_origins(c for c in whole if not c.tentative)
    named = {o.key for o in origins}
    return Fact(
        kind=head.kind,
        type=head.type,
        entity=head.entity,
        related=tuple(sorted({r for c in claims for r in c.related})),
        status=head.status,
        when=head.when,
        attributes=attributes,
        reliability=rate(whole),
        origins=origins,
        partial_origins=tuple(o for o in unique_origins(claims) if o.key not in named),
        claims=tuple(claims),
    )


def reconcile(claims: Iterable[Claim], pack: DomainPack) -> tuple[list[Fact], list[HeldClaim]]:
    """Group the claims that describe the same event, and keep the latest value of each state."""
    zone = ZoneInfo(pack.timezone)

    def order(claim: Claim) -> tuple:
        """A total order, most detailed first: a vague claim joins a precise one."""
        return (
            _key(claim),
            -len(_known(claim.attributes)),
            claim.when.local_day(zone),
            claim.observed_at,
            claim.source_id,
            claim.item_id,
            claim.revision,
            claim.quote,
            json.dumps(claim.attributes, sort_keys=True, default=str),
        )

    claims = sorted(claims, key=order)
    states: dict[tuple[str, str], Claim] = {}
    for claim in sorted((c for c in claims if c.kind == "state"), key=lambda c: c.observed_at):
        states[claim.type, claim.entity] = claim

    held: list[HeldClaim] = []

    # First the claims that give the same day.
    groups: list[_Cluster] = []
    for claim in (c for c in claims if c.kind == "event"):
        day = claim.when.local_day(zone)
        fits = [
            (group, merged)
            for group in groups
            if (group.key, group.day) == (_key(claim), day)
            and (merged := _merge(group.attributes, claim.attributes, pack)) is not None
        ]
        if len(fits) > 1:
            held.append(HeldClaim(claim=claim, reason=f"fits {len(fits)} events"))
        elif fits:
            group, merged = fits[0]
            group.claims.append(claim)
            group.attributes = merged
        else:
            groups.append(_Cluster(_key(claim), day, [claim], _known(claim.attributes)))

    # Then the neighbouring days, starting from the best attested group. Each group is compared
    # to the day its event is anchored on, so that a chain of one-day gaps cannot drift.
    events: list[_Cluster] = []
    ranked = sorted(
        enumerate(groups), key=lambda g: (g[1].key, [-w for w in g[1].weight], g[1].day, g[0])
    )
    for _, group in ranked:
        fits = [
            (abs(group.day - target.day), target, merged)
            for target in events
            if target.key == group.key
            and _may_join(target, group, pack, zone)
            and (merged := _merge(target.attributes, group.attributes, pack)) is not None
        ]
        closest = [f for f in fits if f[0] == min(gap for gap, _, _ in fits)]
        if len(closest) > 1:
            reason = f"fits {len(closest)} events"
            held += [HeldClaim(claim=claim, reason=reason) for claim in group.claims]
        elif closest:
            _, target, merged = closest[0]
            target.claims += group.claims
            target.attributes = merged
        else:
            events.append(group)

    facts = [_to_fact(sorted(e.claims, key=order), e.attributes, zone) for e in events]
    facts += [_to_fact([c], _known(c.attributes), zone) for c in states.values()]
    return sorted(facts, key=lambda f: (f.when.at, f.type, f.entity, f.status)), held


def compare(before: list[Fact], after: list[Fact], pack: DomainPack) -> list[Change]:
    """What a reader who knew `before` learns from `after`."""
    zone = ZoneInfo(pack.timezone)
    changes: dict[int, Change] = {}
    remaining = list(before)
    unmatched: list[tuple[int, Fact]] = []
    for index, fact in enumerate(after):
        previous = next((p for p in remaining if _same_fact(p, fact, pack, zone)), None)
        if previous is None:
            unmatched.append((index, fact))
            continue
        remaining.remove(previous)
        if (previous.attributes, previous.reliability, previous.when) != (
            fact.attributes,
            fact.reliability,
            fact.when,
        ):
            changes[index] = Change(action="updated", fact=fact, previous=previous)
    # A fact that left while a contradicting one arrived on the same subject and day is a
    # correction: the reader must see both.
    for index, fact in unmatched:
        previous = next((p for p in remaining if _near(p, fact, pack, zone)), None)
        if previous is None:
            changes[index] = Change(action="new", fact=fact)
        else:
            remaining.remove(previous)
            changes[index] = Change(action="updated", fact=fact, previous=previous)
    return [changes[i] for i in sorted(changes)] + [
        Change(action="retracted", fact=fact) for fact in remaining
    ]


def _near(a: Fact, b: Fact, pack: DomainPack, zone: ZoneInfo) -> bool:
    """Same subject, same kind of event, on days that can be the same day."""
    if (a.kind, _key(a)) != (b.kind, _key(b)):
        return False
    if a.kind == "state":
        return True
    return any(
        abs(x.when.local_day(zone) - y.when.local_day(zone))
        <= pack.date_tolerance(a.type, x.source_id == y.source_id)
        for x in a.claims
        for y in b.claims
    )


def _same_fact(a: Fact, b: Fact, pack: DomainPack, zone: ZoneInfo) -> bool:
    if not _near(a, b, pack, zone):
        return False
    return a.kind == "state" or _merge(a.attributes, b.attributes, pack) is not None
