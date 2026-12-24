"""Markdown digest, in French: what changed during a period, grouped by section.

Corrections are always shown, however old the fact: a reader who was told something must be told
when it stops being true.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from hune.core.contracts import Fact, FactView, Origin, Reliability
from hune.core.ports import DomainPack
from hune.toolkit.text import plain, safe_url

LOOKBACK_DAYS = 3  # older facts learned during the period are counted, not listed
MAX_ORIGINS = 4
STALE_AFTER = timedelta(hours=36)
LABELS = {
    Reliability.OFFICIAL: "officiel",
    Reliability.CORROBORATED: "recoupé",
    Reliability.REPORTED: "non recoupé",
}


class MarkdownRenderer:
    def __init__(self, timezone: str = "Europe/Paris") -> None:
        self._zone = ZoneInfo(timezone)
        self._timezone = timezone

    def render(self, view: FactView, pack: DomainPack) -> str:
        site = ZoneInfo(pack.timezone)
        lines = [
            f"# Digest {plain(view.subject.capitalize())}",
            "",
            f"Ce qui a changé entre le {self._moment(view.since)} et le "
            f"{self._moment(view.until)} ({self._timezone}). "
            f"Les événements sont datés au jour local ({pack.timezone}).",
        ]
        lines += [f"\n**{warning}**" for warning in self._warnings(view)]

        sections: dict[tuple[int, str], list[str]] = {}
        corrections: list[str] = []
        older = 0
        today = view.until.astimezone(site).date()
        cutoff = (view.since - timedelta(days=LOOKBACK_DAYS)).astimezone(site).date()
        for change in view.changes:
            fact, previous = change.fact, change.previous
            day = fact.when.local_day(site)
            if fact.kind == "event" and fact.status != "occurred" and day < today:
                continue  # a plan or a notice whose date has passed is no longer news
            sentence = pack.describe(fact, previous)
            if sentence is None:
                continue
            label = LABELS[fact.reliability]
            if change.action == "retracted":
                corrections.append(f"- Retiré par la source : {sentence}")
                continue
            if change.action == "updated" and previous is not None:
                before, now = pack.describe(previous), pack.describe(fact)
                if before == now and previous.reliability == fact.reliability:
                    continue  # nothing the reader can see has changed
                if before != now and fact.kind == "event":
                    line = f"- {sentence} [{label}]{self._cited(fact)}"
                    corrections.append(f"{line}. Auparavant : {before}")
                    continue
                if previous.reliability != fact.reliability:
                    label = f"{label}, auparavant {LABELS[previous.reliability]}"
            if fact.kind == "event" and day < cutoff:
                older += 1
            else:
                line = f"- {sentence} [{label}]{self._cited(fact)}"
                sections.setdefault(pack.group(fact), []).append(line)

        for (_, title), section in sorted(sections.items()):
            lines += ["", f"## {title}", "", *section]
        if corrections:
            lines += ["", "## Corrections", "", *corrections]
        if not sections and not corrections:
            lines += ["", "Rien de nouveau."]

        notes = []
        if older:
            notes.append(
                f"{older} fait(s) antérieur(s) au {cutoff:%d/%m/%Y} appris ou recoupé(s) pendant "
                "la période, non affiché(s)."
            )
        if view.held:
            notes.append(f"{len(view.held)} affirmation(s) ambiguë(s) mise(s) de côté, à relire.")
        notes.append(
            f"{view.documents} document(s) lu(s), {view.facts} fait(s) connu(s), "
            f"{view.rejected} extraction(s) rejetée(s)."
        )
        lines += ["", "---", "", *[f"_{note}_" for note in notes]]
        return "\n".join(lines) + "\n"

    def _warnings(self, view: FactView) -> list[str]:
        warnings = []
        if view.unread_sources:
            names = ", ".join(map(plain, view.unread_sources))
            warnings.append(f"Attention, digest incomplet. Source(s) non lue(s) : {names}.")
        if view.silent_sources:
            names = ", ".join(map(plain, view.silent_sources))
            warnings.append(f"Attention, source(s) sans aucun document : {names}.")
        if view.quarantined:
            warnings.append(
                f"Attention, {len(view.quarantined)} élément(s) illisible(s) mis de côté : "
                "le détail est dans le compte rendu d'exécution."
            )
        if view.postponed:
            warnings.append(
                f"Attention, {view.postponed} passage(s) non analysé(s) : le plafond d'appels au "
                "modèle est atteint, la suite à la prochaine exécution."
            )
        if view.runaway:
            warnings.append(
                f"Attention, {view.runaway} passage(s) non analysé(s) : le modèle n'a pas abouti "
                "dans la limite de sa réponse. Ce n'est pas une absence de nouvelles."
            )
        if view.collected_at and view.until - view.collected_at > STALE_AFTER:
            warnings.append(
                f"Attention, la dernière collecte date du {self._moment(view.collected_at)}."
            )
        return warnings

    def _cited(self, fact: Fact) -> str:
        """Who states the whole fact, who states a part of it, and through which sources."""
        whole = self._names(fact.origins)
        part = self._names(fact.partial_origins)
        cited = whole
        if part:
            cited = f"{whole} ; en partie : {part}" if whole else f"en partie : {part}"
        cited = f" ({cited})" if cited else ""
        sources = {c.credit.label: c.credit for c in reversed(fact.claims) if c.credit}
        if sources:
            names = [self._link(name, sources[name].url) for name in sorted(sources)]
            cited += " via " + ", ".join(names)
        return cited

    def _names(self, origins: tuple[Origin, ...]) -> str:
        shown = [self._link(o.name, o.url) for o in origins[:MAX_ORIGINS]]
        if len(origins) > len(shown):
            shown.append(f"+{len(origins) - len(shown)}")
        return ", ".join(shown)

    @staticmethod
    def _link(name: str, url: str | None) -> str:
        address = safe_url(url)
        return f"[{plain(name)}]({address})" if address else plain(name)

    def _moment(self, moment: datetime) -> str:
        return f"{moment.astimezone(self._zone):%d/%m/%Y %H:%M}"
