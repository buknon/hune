"""The Starship domain pack: vocabulary, reading, checks, merging rules and wording."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo

import yaml

from hune.core.contracts import (
    Claim,
    Fact,
    Link,
    Precision,
    RawItem,
    Scalar,
    Segment,
    When,
    fingerprint,
)
from hune.core.ports import Draft, Reading
from hune.toolkit.publishers import Publishers
from hune.toolkit.text import as_when
from hune_starship import reading, rules, wording
from hune_starship.connectors import launch_library, starship_desk

ENTITY = re.compile(
    r"^(?:(?P<ship>Ship |S)|(?P<booster>Booster |B)|(?P<flight>Flight |Vol )|(?P<pad>Pad ))"
    r"(?P<n>\d+(?:\.\d+)?)$"
)
FLIGHT_IN_NAME = re.compile(r"Starship Flight (\d+)")
FLOWN = {"Success": "success", "Failure": "failure", "Partial Failure": "partial"}
# Tests of the Starship Desk ledger. "proof" and "other" are too vague to be mapped.
DESK_TESTS = {"static-fire": "static_fire", "cryo": "cryo_test", "partial-tanking": "cryo_test"}
ENGINES = re.compile(r"\b(single|one|two|three|six|\d+)[- ]engine", re.I)
NUMBERS = {"single": 1, "one": 1, "two": 2, "three": 3, "six": 6}
PLACES = ("from_location", "to_location", "location")
STATUSES: dict[str, Literal["occurred", "planned", "cancelled"]] = {
    "occurred": "occurred",
    "planned": "planned",
    "cancelled": "cancelled",
}
OUTCOMES = {"success", "failure", "partial"}
# A claim carries only the attributes of its type. Another attribute is dropped, not rejected: a
# model that adds `count=3` to "the third cryo test" still reports a true cryo test.
OWN = {
    "transport": {"from_location", "to_location"},
    "road_delay": {"from_location", "to_location"},
    "cryo_test": {"location", "engines"},
    "wet_dress_rehearsal": {"location", "engines"},
    "static_fire": {"location", "engines"},
    "mounted": {"location"},
    "catch": {"outcome"},
    "payload_deploy": {"count"},
}
COUNTED = {"engines": ENGINES, "count": re.compile(r"\b(\d+)\b")}
KNOWN = {*PLACES, *COUNTED, "outcome"}
# A date given by a text is close to the day the text was written.
FARTHEST_DATE = timedelta(days=120)
LATE_ENTRY = timedelta(days=5)
# Content types of the generic Lemmy connector. Their names are all this pack knows about it.
LEMMY_POST, LEMMY_COMMENT = "lemmy.post", "lemmy.comment"
FOLDER = Path(__file__).parent


def _version() -> str:
    """Changes whenever a file of the pack changes: code, vocabulary, schema or prompt."""
    names = ("*.py", "*.json", "*.md", "*.yaml")
    files = sorted(f for name in names for f in FOLDER.rglob(name))
    return fingerprint(*(f.read_bytes() for f in files))


class StarshipPack:
    name = "starship"
    timezone = "America/Chicago"  # Starbase, where most events happen

    def __init__(self) -> None:
        self.version = _version()
        self.zone = ZoneInfo(self.timezone)
        self.schema: Mapping[str, Any] = json.loads(_text("schema.json"))
        self.prompt = _text("prompt.md")
        words = yaml.safe_load(_text("vocabulary.yaml"))
        self.publishers = Publishers(words["publishers"], words["ignored_labels"])
        self._places = [(p["key"], re.compile(p["pattern"], re.I)) for p in words["locations"]]
        self._within = {p["key"]: p.get("within") for p in words["locations"]}
        self._desk_sites = words["starship_desk_sites"]
        self.place_names = {p["key"]: p["name"] for p in words["locations"]}
        self._types = set(
            self.schema["properties"]["claims"]["items"]["properties"]["type"]["enum"]
        )

    # --- Reading ----------------------------------------------------------------------------

    def read(self, raw: RawItem) -> Reading:
        if raw.content_type == launch_library.LAUNCH:
            return Reading(claims=self._launch(raw))
        if raw.content_type == LEMMY_POST:
            return Reading(claims=self._status_tables(raw))
        if raw.content_type == LEMMY_COMMENT:
            return Reading(segments=reading.daily_update(raw.payload["text"]))
        if raw.content_type == starship_desk.ENTRY:
            return self._desk_entry(raw)
        return Reading()

    def extract_with_rules(self, segment: Segment) -> list[Draft]:
        return rules.extract(segment)

    # --- Checks -----------------------------------------------------------------------------

    def normalise(self, draft: Draft, segment: Segment, raw: RawItem, by: str) -> Claim | None:
        """Check a draft against the text it comes from. A model cannot bring its own facts."""
        entity = self._entity(draft.entity)
        source = f"{segment.context or ''} {segment.text}"
        status = STATUSES.get(draft.status)
        if draft.type not in self._types or status is None:
            return None
        if entity is None or not _mentioned(entity, source):
            return None
        related = []
        for name in draft.related:
            other = self._entity(name)
            if other is None or not _mentioned(other, source):
                return None
            related.append(other)
        when = segment.when
        if draft.occurred_on:
            try:
                day = date.fromisoformat(draft.occurred_on)
            except ValueError:
                return None
            if abs(day - segment.when.at.date()) > FARTHEST_DATE:
                return None
            when = as_when(day)
        attributes: dict[str, Scalar] = {}
        for key, value in draft.attributes.items():
            if value is None or (key in KNOWN and key not in OWN.get(draft.type, ())):
                continue
            if key in PLACES and isinstance(value, str):
                value = self.place(value)
            elif key in COUNTED:
                if not isinstance(value, int) or not _counted(key, value, segment.text):
                    return None
            elif key != "outcome" or value not in OUTCOMES:
                return None
            if value is not None:
                attributes[key] = value
        return Claim(
            kind="event",
            type=draft.type,
            entity=entity,
            related=tuple(related),
            status=status,
            when=when,
            attributes=attributes,
            origins=self.publishers.cited(segment.links),
            quote=draft.quote,
            source_id=raw.source_id,
            item_id=raw.item_id,
            revision=raw.revision,
            observed_at=raw.observed_at,
            extractor=by,
        )

    @staticmethod
    def _entity(name: str) -> str | None:
        if name.strip().lower() == "highway 4":
            return "road:highway-4"
        match = ENTITY.match(name.strip())
        if not match:
            return None
        prefix = {"ship": "ship:S", "booster": "booster:B", "flight": "flight:", "pad": "pad:"}
        return prefix[next(k for k in prefix if match[k])] + match["n"]

    def place(self, text: str) -> str | None:
        """Key of the first known place named in `text`."""
        found = [
            (m.start(), i, key) for i, (key, p) in enumerate(self._places) if (m := p.search(text))
        ]
        return min(found)[2] if found else None

    # --- Structured sources: no extraction needed ---------------------------------------------

    def _launch(self, raw: RawItem) -> list[Claim]:
        launch = raw.payload
        flight = FLIGHT_IN_NAME.search(launch["name"])
        if not flight:
            return []
        status = launch["status"]["abbrev"]
        outcome = FLOWN.get(status)
        source = Link(label="Launch Library 2", url=launch["url"])
        common = {
            "entity": f"flight:{flight[1]}",
            "when": When(
                at=datetime.fromisoformat(launch["net"]).astimezone(UTC),
                precision=_precision(launch["net_precision"]["name"]),
            ),
            "origins": self.publishers.cited([source]),
            "quote": launch["name"],
            "source_id": raw.source_id,
            "item_id": raw.item_id,
            "revision": raw.revision,
            "observed_at": raw.observed_at,
            "extractor": "structured",
        }
        pad = self.place(launch["pad"]["name"]) or launch["pad"]["name"]
        target = Claim(
            kind="state",
            type="launch_target",
            attributes={"status": status, "location": pad, "flown": outcome is not None},
            **common,
        )
        if outcome is None:
            return [target]
        return [
            target,
            Claim(kind="event", type="launch", attributes={"outcome": outcome}, **common),
        ]

    def _status_tables(self, raw: RawItem) -> list[Claim]:
        claims = []
        for as_of, vehicle, location, status in reading.status_tables(raw.payload["text"]):
            entity = self._entity(vehicle)
            if entity is None:
                continue
            when = as_when(as_of)
            claims.append(
                Claim(
                    kind="state",
                    type="vehicle_status",
                    entity=entity,
                    when=when,
                    attributes={"location": location, "status": status},
                    quote=f"{vehicle} | {location} | {status}",
                    source_id=raw.source_id,
                    item_id=raw.item_id,
                    revision=raw.revision,
                    observed_at=raw.observed_at,
                    extractor="structured",
                )
            )
        return claims

    def _desk_entry(self, raw: RawItem) -> Reading:
        """Use the structured effect when it says enough, the summary otherwise."""
        entry, effect = raw.payload, raw.payload["effect"]
        when = as_when(date.fromisoformat(entry["date"]))
        links = tuple(Link(label=s["by"], url=s["url"]) for s in entry["sources"])

        def claim(kind: str, vehicle: str, **attributes: Scalar) -> Claim | None:
            entity = self._entity(vehicle)
            if entity is None:
                return None
            return Claim(
                kind="event",
                type=kind,
                entity=entity,
                when=when,
                attributes={k: v for k, v in attributes.items() if v is not None},
                origins=self.publishers.cited(links),
                quote=entry["summary"],
                source_id=raw.source_id,
                item_id=raw.item_id,
                revision=raw.revision,
                observed_at=raw.observed_at,
                extractor="structured",
            )

        sites = self._desk_sites
        kind = effect.get("type")
        found: list[Claim | None] = []
        if kind == "move":
            # A piece of type "slot" is a section of a vehicle, not the vehicle.
            route = {
                "from_location": sites.get(effect.get("from")),
                "to_location": sites.get(effect.get("to")),
            }
            whole = [p for p in effect["pieces"] if p["type"] == "vehicle"]
            found = [claim("transport", p["vehicle"], **route) for p in whole]
        elif kind == "test" and effect["test"] in DESK_TESTS:
            engines = ENGINES.search(entry["summary"])
            count = engines and engines[1].lower()
            found = [
                claim(
                    DESK_TESTS[effect["test"]],
                    effect["vehicle"],
                    location=sites.get(effect.get("at")),
                    engines=NUMBERS.get(count) or int(count) if count else None,
                )
            ]
        elif kind == "assign":
            flight = int(effect["flight"].removeprefix("F"))
            found = [claim("assigned", effect["vehicle"], flight=flight)]
        elif kind == "outcome":
            vehicles = entry["vehicles"] or {}
            # The entry is dated when it was written. The catch happened on the flight day,
            # when the ledger gives one that is at most a few days older.
            flown = entry.get("flight_day")
            if flown and timedelta(0) <= when.at.date() - date.fromisoformat(flown) <= LATE_ENTRY:
                when = as_when(date.fromisoformat(flown))
            found = [
                claim("catch", vehicles[role], outcome="success")
                for role, caught in (("booster", "boosterCatch"), ("ship", "shipCatch"))
                if effect.get(caught) and role in vehicles
            ]
        elif kind == "note":
            return Reading(segments=[self._desk_note(entry, when, links)])
        return Reading(claims=[c for c in found if c])

    def _desk_note(self, entry: dict[str, Any], when: When, links: tuple[Link, ...]) -> Segment:
        effect = entry["effect"]
        about = effect.get("about") or {}
        flight = about.get("flight", "").replace("F", "Flight ")
        site = self.place_names.get(self._desk_sites.get(effect.get("at")), "")
        context = ", ".join(filter(None, (flight, about.get("vehicle"), site)))
        return Segment(text=entry["summary"], when=when, context=context or None, links=links)

    # --- Merging ------------------------------------------------------------------------------

    def date_tolerance(self, claim_type: str, same_source: bool) -> timedelta:
        if claim_type == "assigned":
            return timedelta(days=365)  # repeated from time to time, still the same decision
        # Rollouts happen overnight, and a flight can span two days.
        if claim_type in {"transport", "launch", "catch"}:
            return timedelta(days=1)
        # Some sources date in UTC, others in Texas time.
        return timedelta(days=0 if same_source else 1)

    def refine(self, key: str, a: Scalar, b: Scalar) -> Scalar:
        """Megabay 1 is more precise than the production site it belongs to."""
        if key in PLACES:
            if b in self._around(a):
                return a
            if a in self._around(b):
                return b
        return None

    def _around(self, place: Scalar) -> list[Scalar]:
        """The places that contain `place`, from the closest to the widest."""
        parents = []
        while place := self._within.get(place):
            parents.append(place)
        return parents

    def compatible(self, merged: Mapping[str, Scalar]) -> bool:
        # "Exits Megabay 1" and "enters Megabay 1" are two moves, not one.
        start, end = merged.get("from_location"), merged.get("to_location")
        return start is None or start != end

    # --- Wording --------------------------------------------------------------------------------

    def group(self, fact: Fact) -> tuple[int, str]:
        return wording.group(fact)

    def describe(self, fact: Fact, previous: Fact | None = None) -> str | None:
        return wording.describe(fact, previous, self.place_names, self.zone)


def _text(name: str) -> str:
    return (FOLDER / name).read_text(encoding="utf-8")


def _counted(key: str, value: int, text: str) -> bool:
    """The number must be written in the text, in digits or in letters."""
    written = {
        NUMBERS.get(m.lower()) or (int(m) if m.isdigit() else None)
        for m in COUNTED[key].findall(text)
    }
    return value in written


def _mentioned(entity: str, text: str) -> bool:
    """The entity must be named in the text, with its kind: "S43" is not "B43" or "Flight 43"."""
    kind, _, name = entity.partition(":")
    if kind == "road":
        return "road" in text.lower()
    number = re.escape(name.lstrip("SB"))
    words = {
        "ship": r"(?:Ship |S)",
        "booster": r"(?:Booster |B)",
        "flight": r"(?:Flight|Vol) ",
        "pad": r"Pad ",
    }[kind]
    return re.search(rf"(?<![A-Za-z\d.]){words}{number}(?!\d|\.\d)", text) is not None


def _precision(name: str) -> Precision:
    name = name.lower()
    for precision in Precision:
        if precision.value in name:
            return precision
    return Precision.DAY if name in {"morning", "afternoon"} else Precision.YEAR
