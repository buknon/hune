"""Starship Desk connector: the open ledger published at starshipdesk.com/data.json.

Reuse is free with credit to Starship Desk and a link to the page used
(https://starshipdesk.com/method/, read on 2026-12-22). Every item therefore carries its credit.

One run downloads one file of about 4 MB. Each ledger entry becomes one raw item. The file is the
full ledger: an entry that is no longer in it has been removed by its editors.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta
from typing import Any

from hune.connectors.http import PoliteClient
from hune.core.contracts import Link, RawItem, fingerprint
from hune.core.ports import Batch

ENTRY = "starship_desk.entry"
SITE = "https://starshipdesk.com"
CONFIRMED = "confirmed"


class StarshipDeskConnector:
    def __init__(
        self,
        source_id: str,
        client: PoliteClient,
        base_url: str = SITE,
        max_age_days: int = 30,
    ) -> None:
        self.source_id = source_id
        self._client = client
        self._url = base_url.rstrip("/") + "/data.json"
        self._max_age = timedelta(days=max_age_days)

    def fetch(self) -> Iterable[Batch]:
        ledger = self._client.get_json(self._url)
        return [self.parse(self.source_id, ledger, datetime.now(UTC), self._max_age)]

    @staticmethod
    def parse(
        source_id: str,
        response: dict[str, Any],
        now: datetime,
        max_age: timedelta = timedelta(days=30),
    ) -> Batch:
        crews = _vehicles_by_flight(response["claims"])
        targets = _target_day_by_flight(response["claims"])
        oldest = now.date() - max_age
        items = [
            _to_item(source_id, entry, crews, targets, now)
            for entry in response["claims"]
            if date.fromisoformat(entry["date"]) >= oldest
        ]
        since = datetime(oldest.year, oldest.month, oldest.day, tzinfo=UTC)
        return Batch(items, now, complete_since=since)


def _to_item(
    source_id: str,
    entry: dict[str, Any],
    crews: dict[str, dict[str, str]],
    targets: dict[str, str],
    now: datetime,
) -> RawItem:
    effect = entry.get("effect") or {}
    sources = [{"by": s.get("by") or "", "url": s["url"]} for s in entry.get("sources") or []]
    flight = effect.get("flight") or ""
    content = {
        "date": entry["date"],
        "summary": entry["summary"],
        "confidence": entry["confidence"],
        "effect": effect,
        "sources": sources,
        "vehicles": crews.get(flight),
        # An outcome is written after the flight: the flight day is the last one targeted.
        "flight_day": targets.get(flight),
    }
    page = _page(entry, effect)
    return RawItem(
        source_id=source_id,
        item_id=entry["id"],
        revision=fingerprint(sorted(content.items(), key=lambda kv: kv[0])),
        content_type=ENTRY,
        url=page,
        published_at=datetime.fromisoformat(entry["date"]).replace(tzinfo=UTC),
        fetched_at=now,
        payload=content,
        credit=Link(label="Starship Desk", url=page),
        tentative=entry["confidence"] != CONFIRMED,
    )


def _vehicles_by_flight(entries: list[dict[str, Any]]) -> dict[str, dict[str, str]]:
    """Latest confirmed assignments: {"F16": {"ship": "S43", "booster": "B23"}}."""
    crews: dict[str, dict[str, str]] = {}
    for entry in sorted(entries, key=lambda e: (e["date"], e.get("seq") or 0)):
        effect = entry.get("effect") or {}
        if effect.get("type") == "assign" and entry["confidence"] == CONFIRMED:
            crews.setdefault(effect["flight"], {})[effect["role"]] = effect["vehicle"]
    return crews


def _target_day_by_flight(entries: list[dict[str, Any]]) -> dict[str, str]:
    """Latest confirmed target day of each flight: {"F16": "2026-12-21"}."""
    targets: dict[str, str] = {}
    for entry in sorted(entries, key=lambda e: (e["date"], e.get("seq") or 0)):
        effect = entry.get("effect") or {}
        scheduled = effect.get("type") == "schedule" and entry["confidence"] == CONFIRMED
        if scheduled and isinstance(effect.get("net"), str) and effect.get("flight"):
            targets[effect["flight"]] = effect["net"][:10]
    return targets


def _page(entry: dict[str, Any], effect: dict[str, Any]) -> str:
    """Page that shows the entry, following the links of the site's own Atom feed."""
    about = effect.get("about") or {}
    pieces = effect.get("pieces") or [{}]
    vehicle = effect.get("vehicle") or about.get("vehicle") or pieces[0].get("vehicle")
    if vehicle:
        path = f"/v/{vehicle}/"
    elif effect.get("flight"):
        path = f"/flights/{effect['flight']}/"
    else:
        year, week, _ = date.fromisoformat(entry["date"]).isocalendar()
        path = f"/week/{year}-W{week:02d}/"
    return f"{SITE}{path}#{entry['id']}"
