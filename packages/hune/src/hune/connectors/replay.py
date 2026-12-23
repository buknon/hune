"""Replays API responses saved on disk. Used by the examples, the tests and any backfill.

Each folder holds files named `<fetch time>.json`, for example `20261220T070000Z.json`. `format`
names the connector that knows how to read them, as "package.module:Class".
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path

from hune.config import load
from hune.core.ports import Batch


class ReplayConnector:
    def __init__(self, source_id: str, folder: str, format: str, base_dir: Path = Path()) -> None:
        self.source_id = source_id
        self._folder = base_dir / folder
        self._parse = load(format).parse

    def fetch(self) -> Iterable[Batch]:
        files = sorted(self._folder.glob("*.json"))
        if not files:
            raise FileNotFoundError(f"no saved response in {self._folder}")
        for file in files:
            now = datetime.strptime(file.stem, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
            yield self._parse(self.source_id, json.loads(file.read_text(encoding="utf-8")), now)
