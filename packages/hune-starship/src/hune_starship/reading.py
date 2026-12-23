"""Reads the raw items this domain knows about. No interpretation here, only structure."""

from __future__ import annotations

import re
from datetime import date

from hune.core.contracts import Segment
from hune.toolkit.text import MD_LINK, as_when, day_mentioned, links_in, without_links

DATE_HEADER = re.compile(r"^\s*(\d{4})-(\d{2})-(\d{2})\s*:")
BULLET = re.compile(r"^\s*[-*]\s+(.*)$")
LABEL = re.compile(r"^\*\*(.+?):\*\*\s*")
ADDENDUM = re.compile(r"^\((\w{3,9} \d{1,2})(?:st|nd|rd|th)?\s+addendum\)\s*:?\s*", re.I)
AS_OF = re.compile(r"As of (\d{4}-\d{2}-\d{2})", re.I)
ROW = re.compile(r"^\s*\|(.+)\|\s*$")


def daily_update(text: str) -> list[Segment]:
    """Split a daily update into bullets. A bold label applies to the bullets that follow it."""
    header = DATE_HEADER.match(text)
    if not header:
        return []
    day = date(*map(int, header.groups()))
    segments: list[Segment] = []
    context: str | None = None
    for line in text.splitlines():
        bullet = BULLET.match(line)
        if not bullet:
            continue
        body, bullet_day = bullet[1], day
        if label := LABEL.match(body):
            context, body = label[1], body[label.end() :]
        if addendum := ADDENDUM.match(body):
            bullet_day = day_mentioned(addendum[1], day) or day
            body = body[addendum.end() :]
        if plain := without_links(body):
            when, links = as_when(bullet_day), links_in(body)
            segments.append(Segment(text=plain, when=when, context=context, links=links))
    return segments


def status_tables(text: str) -> list[tuple[date, str, str, str]]:
    """Rows of the "Ship" and "Booster" tables: (as of, vehicle, location, status)."""
    rows: list[tuple[date, str, str, str]] = []
    as_of: date | None = None
    columns: list[str] | None = None
    for line in text.splitlines():
        if found := AS_OF.search(line):
            as_of = date.fromisoformat(found[1])
        row = ROW.match(line)
        if not row:
            columns = None
            continue
        cells = [MD_LINK.sub(r"\1", c).replace("*", "").strip() for c in row[1].split("|")]
        if columns is None:
            columns = [c.lower() for c in cells]
        elif as_of and columns[0] in ("ship", "booster") and len(cells) == len(columns):
            named = dict(zip(columns, cells, strict=True))
            if set(cells[0]) <= set("-: "):
                continue
            rows.append((as_of, cells[0], named.get("location", ""), named.get("status", "")))
    return rows
