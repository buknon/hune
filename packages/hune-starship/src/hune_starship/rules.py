"""Regular expressions that find the common events. Deliberately strict: silence beats an error."""

from __future__ import annotations

import re

from hune.core.contracts import Segment
from hune.core.ports import Draft
from hune.toolkit.text import day_mentioned

SHIP = r"(?:Ship |S)\d{2}(?:\.\d)?"
BOOSTER = r"(?:Booster |B)\d{2}(?:\.\d)?"
# The vehicle must be the subject: "S47 common dome enters" and "the aft section of B23 enters"
# are about parts.
FILLER = r"(?:\s+(?:is|has|was|then|also|briefly|successfully|begins?|completes?|undergoes))*\s+"
VEHICLE = rf"(?<!of )(?P<vehicle>\b(?:{SHIP}|{BOOSTER}))\b{FILLER}"
ORDINAL = r"(?:(?:its|a|an|the|first|second|third|fourth|another)\s+)*"

MOVES = re.compile(
    VEHICLE + r"(?P<verb>moves?|moved|rolls?(?: (?:back|out))?|rolled(?: (?:back|out))?"
    r"|rollout|exits?|exited|leaves?|left|enters?|entered|arrives?|arrived|returns?|returned)\b"
    r"(?P<rest>[^;]*)"
)
STACKED = re.compile(
    rf"(?P<vehicle>\b{SHIP}) (?:is |was )?(?:placed|lifted|stacked|set) "
    rf"on(?:to)? (?P<other>{BOOSTER})\b"
)
MOUNTED = re.compile(
    rf"(?P<vehicle>\b{BOOSTER}) (?:is |was )?(?:placed|lifted|lowered|set) (?:on|into)(?:to)? "
    r"(?:the )?(?P<rest>.*?)launch mount"
)
CRYO = re.compile(VEHICLE + ORDINAL + r"cryo(?:genic)?(?: proof)? test")
WET_DRESS = re.compile(VEHICLE + ORDINAL + r"wet dress rehearsal(?P<planned> scheduled)?")
STATIC_FIRE = re.compile(
    VEHICLE
    + ORDINAL
    + r"(?:(?P<engines>\d+|single)[- ]engine )?static fire(?P<planned> scheduled)?"
)
DELAYED_ROLLOUT = re.compile(
    rf"(?P<vehicle>\b(?:{SHIP}|{BOOSTER})) rollout delayed to (?P<rest>.*)"
)
DELUGE = re.compile(r"\bdeluge\b.*\btests?\b|\btests?\b.*\bdeluge\b", re.I)
PAD = re.compile(r"\bPad \d\b")
ROAD = re.compile(r"Road delays? ['\"“‘](?P<a>[\w'’ ]+?) to (?P<b>[\w'’ ]+?)['\"”’] (?P<rest>.*)")
FLIGHT = re.compile(r"\b(?:Flight|Vol) \d+\b")
LIFTOFF = re.compile(r"^Liftoff\b|\bFlight \d+ lifted off\b")
SCRUB = re.compile(r"\bScrub(?:bed)?\b|\bwas scrubbed\b")
CATCH = re.compile(rf"(?P<vehicle>\b(?:{SHIP}|{BOOSTER})) (?:is |was )?caught\b")
DEPLOYED = re.compile(r"\bAll (?P<count>\d+) [\w ]*satellites deployed")
NEXT_ATTEMPT = re.compile(r"\bnext attempt targeted for (?P<rest>.*)")
FROM = re.compile(r"\bfrom (?P<place>.+?)(?= (?:to|into|for)\b|$)")
TO = re.compile(r"\b(?:to|into|at) (?P<place>.+)$")


def extract(segment: Segment) -> list[Draft]:
    drafts: list[Draft] = []
    for sentence in re.split(r";\s+", segment.text):
        drafts += _sentence(sentence, segment)
    return drafts


def _sentence(text: str, segment: Segment) -> list[Draft]:
    context = segment.context or ""
    flight = FLIGHT.search(text) or FLIGHT.search(context)
    mentioned = day_mentioned(text, segment.when.at.date())
    later = mentioned.isoformat() if mentioned else None

    def draft(kind: str, entity: str, **fields) -> Draft:
        return Draft(type=kind, entity=entity, quote=text, **fields)

    if m := ROAD.search(text):
        removed = re.search(r"\bremoved\b", m["rest"])
        route = {"from_location": m["a"], "to_location": m["b"]}
        status = "cancelled" if removed else "planned"
        return [
            draft("road_delay", "Highway 4", status=status, occurred_on=later, attributes=route)
        ]
    if m := DELAYED_ROLLOUT.search(text):
        return [draft("transport", m["vehicle"], status="planned", occurred_on=later)]
    if m := STACKED.search(text):
        return [draft("stacked", m["vehicle"], related=(m["other"],))]
    if m := MOUNTED.search(text):
        return [draft("mounted", m["vehicle"], attributes={"location": m["rest"].strip() or None})]
    if m := CRYO.search(text):
        return [draft("cryo_test", m["vehicle"], attributes=_where(text[m.end() :], context))]
    if m := WET_DRESS.search(text):
        status = "planned" if m["planned"] else "occurred"
        return [draft("wet_dress_rehearsal", m["vehicle"], status=status, occurred_on=later)]
    if m := STATIC_FIRE.search(text):
        engines = {"single": 1}.get(m["engines"]) or (int(m["engines"]) if m["engines"] else None)
        status = "planned" if m["planned"] else "occurred"
        found = {"engines": engines, **_where(text[m.end() :], context)}
        return [
            draft("static_fire", m["vehicle"], status=status, occurred_on=later, attributes=found)
        ]
    if m := CATCH.search(text):
        return [draft("catch", m["vehicle"], attributes={"outcome": "success"})]
    if m := MOVES.search(text):
        return [draft("transport", m["vehicle"], attributes=_route(m["verb"], m["rest"]))]
    if DELUGE.search(text) and (pad := PAD.search(text) or PAD.search(context)):
        return [draft("deluge_test", pad[0])]
    if flight and LIFTOFF.search(text):
        return [draft("launch", flight[0])]
    if flight and SCRUB.search(text):
        return [draft("scrub", flight[0])]
    if flight and (m := DEPLOYED.search(text)):
        return [draft("payload_deploy", flight[0], attributes={"count": int(m["count"])})]
    if flight and NEXT_ATTEMPT.search(text) and later:
        return [draft("launch", flight[0], status="planned", occurred_on=later)]
    return []


def _where(rest: str, context: str) -> dict[str, str]:
    """Text to search for a place: what follows the event first, then the heading."""
    return {"location": f"{rest} | {context}"}


def _route(verb: str, rest: str) -> dict[str, str | None]:
    if verb.startswith(("exit", "lea", "left")) and not re.search(r"\bfrom\b", rest):
        return {"from_location": rest, "to_location": None}
    if verb.startswith("enter"):
        return {"from_location": None, "to_location": rest}
    start, end = FROM.search(rest), TO.search(rest)
    return {
        "from_location": start["place"] if start else None,
        "to_location": end["place"] if end else None,
    }
