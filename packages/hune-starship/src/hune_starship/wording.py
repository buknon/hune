"""How a Starship fact reads in a digest, in French.

Every event is dated on its local day at Starbase. A clock time is given in Starbase time and in
UTC, so that no line of a digest uses another reference.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, date
from zoneinfo import ZoneInfo

from hune.core.contracts import Fact, Precision
from hune.toolkit.text import plain

MONTHS = [
    *("janvier", "février", "mars", "avril", "mai", "juin"),
    *("juillet", "août", "septembre", "octobre", "novembre", "décembre"),
]
GROUPS = {
    1: ("Vols", {"launch", "scrub", "catch", "payload_deploy", "launch_target", "assigned"}),
    2: ("Essais", {"cryo_test", "wet_dress_rehearsal", "static_fire", "deluge_test"}),
    3: ("Transferts et assemblages", {"transport", "stacked", "mounted"}),
}
# Stored and merged, but not worth a line: a road notice only hints at a move, and the status
# tables repeat what the events already say.
SILENT = {"road_delay", "vehicle_status"}


def group(fact: Fact) -> tuple[int, str]:
    return next((rank, title) for rank, (title, types) in GROUPS.items() if fact.type in types)


def _name(entity: str) -> str:
    kind, _, name = entity.partition(":")
    return {"flight": f"Vol {name}", "pad": f"Pad {name}", "road": "Highway 4"}.get(kind, name)


def _day(day: date) -> str:
    return f"{day:%d/%m}"


def _clock(fact: Fact, zone: ZoneInfo) -> str:
    local, utc = fact.when.at.astimezone(zone), fact.when.at.astimezone(UTC)
    return f"à {local:%H h %M}, heure de Starbase ({utc:%H h %M} UTC)"


def _target(fact: Fact, zone: ZoneInfo) -> str:
    at, precision = fact.when.at, fact.when.precision
    if precision.is_clock_time:
        return f"le {_day(fact.when.local_day(zone))} {_clock(fact, zone)}"
    if precision in (Precision.DAY, Precision.WEEK):
        return (
            f"le {_day(at.date())}" if precision is Precision.DAY else f"vers le {_day(at.date())}"
        )
    if precision is Precision.MONTH:
        return f"en {MONTHS[at.month - 1]} {at.year}"
    if precision is Precision.QUARTER:
        return f"au trimestre {(at.month - 1) // 3 + 1} de {at.year}"
    if precision is Precision.HALF:
        return f"au semestre {(at.month - 1) // 6 + 1} de {at.year}"
    return f"en {at.year}"


def describe(
    fact: Fact, previous: Fact | None, places: Mapping[str, str], zone: ZoneInfo
) -> str | None:
    if fact.type in SILENT:
        return None
    who = _name(fact.entity)
    a = fact.attributes
    day = _day(fact.when.local_day(zone))

    def place(key: str) -> str | None:
        value = a.get(key)
        if not value:
            return None
        # A place that the vocabulary does not know is copied from the source: escape it.
        return places.get(str(value)) or plain(value)

    if fact.type == "launch_target":
        if a["flown"]:
            return None  # the launch event says it better
        before = ""
        if previous is not None and previous.when != fact.when:
            before = f" (auparavant : {_target(previous, zone)})"
        return f"{who} : décollage visé {_target(fact, zone)}{before}, depuis {place('location')}"

    where = f" ({place('location')})" if place("location") else ""
    if fact.type == "transport":
        start, end = place("from_location"), place("to_location")
        route = (f" depuis {start}" if start else "") + (f" vers {end}" if end else "")
        text = f"transfert{route}"
    elif fact.type == "stacked":
        text = f"posé sur {', '.join(map(_name, fact.related))}"
    elif fact.type == "mounted":
        text = f"posé sur la table de lancement{where}"
    elif fact.type == "cryo_test":
        text = f"essai cryogénique{where}"
    elif fact.type == "wet_dress_rehearsal":
        text = f"répétition générale avec remplissage{where}"
    elif fact.type == "static_fire":
        count = a.get("engines")
        engines = f" à {count} moteur{'s' if count > 1 else ''}" if isinstance(count, int) else ""
        text = f"allumage statique{engines}{where}"
    elif fact.type == "assigned":
        text = f"affecté au vol {a['flight']}"
    elif fact.type == "deluge_test":
        text = "essai du système déluge"
    elif fact.type == "launch":
        outcome = {"success": ", succès", "failure": ", échec", "partial": ", succès partiel"}
        verb = "tentative annoncée" if fact.status == "planned" else "décollage"
        clock = f" {_clock(fact, zone)}" if fact.when.precision.is_clock_time else ""
        return f"**{day}** {who} : {verb}{clock}{outcome.get(str(a.get('outcome')), '')}"
    elif fact.type == "scrub":
        text = "tir reporté"
    elif fact.type == "catch":
        text = (
            "capture par la tour réussie"
            if a.get("outcome") == "success"
            else "capture par la tour"
        )
    elif fact.type == "payload_deploy":
        text = f"{a['count']} satellites déployés" if a.get("count") else "charge utile déployée"
    else:
        raise ValueError(f"no wording for '{fact.type}'")
    prefix = {"planned": "prévu : ", "cancelled": "annulé : "}.get(fact.status, "")
    return f"**{day}** {who} : {prefix}{text}"
