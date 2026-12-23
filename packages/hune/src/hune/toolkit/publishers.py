"""Recognises who published an information from the links that cite it."""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any
from urllib.parse import urlsplit

from hune.core.contracts import Link, Origin

SOCIAL = {"x.com", "twitter.com", "bsky.app", "youtube.com"}


class Publishers:
    """A directory of publishers.

    Each entry has a `key`, a `name`, a `tier` and a list `match` of lower-case account names,
    labels and host names. `ignored` lists what points to a copy rather than to a publisher.

    A publisher is recognised by the account or the host of the address. The label typed next to
    a link is free text: it can name an observer, never an official publisher.
    """

    def __init__(self, entries: Iterable[dict[str, Any]], ignored: Iterable[str] = ()) -> None:
        self._known = {
            alias: Origin(key=e["key"], name=e["name"], tier=e["tier"])
            for e in entries
            for alias in e["match"]
        }
        self._ignored = set(ignored)

    def cited(self, links: Iterable[Link]) -> tuple[Origin, ...]:
        """One origin per publisher, in the order of the links."""
        origins: dict[str, Origin] = {}
        for link in links:
            if origin := self._origin(link):
                origins.setdefault(origin.key, origin.model_copy(update={"url": link.url}))
        return tuple(origins.values())

    def _origin(self, link: Link) -> Origin | None:
        shown = link.label.strip().removeprefix("@")
        label = re.sub(r"\s+\d+$", "", shown).lower()  # "NSF 2" is the second link to NSF
        parts = urlsplit(link.url)
        host = (parts.hostname or "").removeprefix("www.")
        if label in self._ignored or host in self._ignored:
            return None
        handle = ""
        if host in SOCIAL:
            first = parts.path.strip("/").removeprefix("profile/").split("/")[0].lower()
            # On YouTube only "/@name" is an account: "/watch" names nobody.
            handle = first.removeprefix("@") if host != "youtube.com" or "@" in first else ""
        for address in (handle, host):
            if address in self._known:
                return self._known[address]
        named = self._known.get(label)
        if named is not None and named.tier != "official":
            return named
        # Unknown, or an official name carried by an address that is not the official one.
        key = (handle or host or label) if named is not None else (handle or label)
        return Origin(key=key, name=shown)
