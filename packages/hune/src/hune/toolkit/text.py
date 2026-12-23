"""Small readers and writers for dates, Markdown links and text, useful to any domain pack."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime

from hune.core.contracts import Link, When

MD_LINK = re.compile(r"\[([^\]]+)\]\((https?://[^\s)]+)\)")
LINKS_IN_BRACKETS = re.compile(r"\s*\((?:[^()]*\[[^\]]+\]\([^)]+\))+[^()]*\)\s*")
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
MONTH_DAY = re.compile(r"\b(" + "|".join(MONTHS) + r")[a-z]*\.? (\d{1,2})\b", re.I)


def as_when(day: date) -> When:
    return When(at=datetime(day.year, day.month, day.day, tzinfo=UTC))


def day_mentioned(text: str, near: date) -> date | None:
    """First "Dec 20" of an English text, in the year that brings it closest to `near`."""
    match = MONTH_DAY.search(text)
    if not match:
        return None
    month, day = MONTHS.index(match[1].lower()) + 1, int(match[2])
    candidates = []
    for year in (near.year - 1, near.year, near.year + 1):
        try:
            candidates.append(date(year, month, day))
        except ValueError:
            continue
    return min(candidates, key=lambda d: abs(d - near), default=None)


def links_in(markdown: str) -> tuple[Link, ...]:
    return tuple(Link(label=label, url=url) for label, url in MD_LINK.findall(markdown))


def without_links(markdown: str) -> str:
    """Plain sentence: bracketed groups of links are dropped, inline links keep their label."""
    text = MD_LINK.sub(r"\1", LINKS_IN_BRACKETS.sub(" ", markdown))
    return re.sub(r"\s+", " ", text).strip()


def plain(text: object) -> str:
    """Text copied from a source, made harmless inside a Markdown or HTML page."""
    escaped = str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return re.sub(r"([\\`*_\[\]()|])", r"\\\1", escaped)


def safe_url(url: str | None) -> str | None:
    """The address when it is a plain web link that cannot break out of a Markdown link."""
    if not url or not re.match(r"https?://[^\s<>\"]+$", url):
        return None
    return url.replace("(", "%28").replace(")", "%29")
