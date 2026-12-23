"""Where Hune keeps its files: a local folder, or an S3 bucket (see `hune.aws`).

Everything Hune stores goes through these four operations, on keys such as
`raw/<source>/<document>/<time>_<revision>.json`. A file is written whole or not at all.
"""

from __future__ import annotations

import os
from collections.abc import Iterable
from pathlib import Path
from typing import Protocol


class Files(Protocol):
    def keys(self, prefix: str) -> list[str]:
        """Keys that start with `prefix`, sorted."""
        ...

    def read(self, key: str) -> str | None:
        """Content of a key, or None when it does not exist."""
        ...

    def read_many(self, keys: Iterable[str]) -> dict[str, str]: ...

    def write(self, key: str, text: str) -> None: ...

    def describe(self, key: str) -> str:
        """The full address of a key, for a message a person will read."""
        ...


def write_atomic(path: Path, text: str) -> None:
    """Write next to the target, then rename: the file is either absent or complete."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


class LocalFiles:
    def __init__(self, root: Path) -> None:
        self.root = root

    def keys(self, prefix: str) -> list[str]:
        folder = self.root / prefix
        found = [p for p in folder.rglob("*") if p.is_file() and not p.name.startswith(".")]
        return sorted(p.relative_to(self.root).as_posix() for p in found)

    def read(self, key: str) -> str | None:
        try:
            return (self.root / key).read_text(encoding="utf-8")
        except FileNotFoundError:
            return None

    def read_many(self, keys: Iterable[str]) -> dict[str, str]:
        texts = {key: self.read(key) for key in keys}
        return {key: text for key, text in texts.items() if text is not None}

    def write(self, key: str, text: str) -> None:
        write_atomic(self.root / key, text)

    def describe(self, key: str) -> str:
        return str(self.root / key)
