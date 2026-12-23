from datetime import UTC, datetime

import pytest

from hune.core.contracts import Link, RawItem
from hune.core.files import LocalFiles
from hune.core.pipeline import Pipeline
from hune.core.ports import Batch
from hune.extractors.rules import RulesExtractor
from toy_pack import HarbourPack


@pytest.fixture
def at():
    return lambda text: datetime.fromisoformat(text).replace(tzinfo=UTC)


@pytest.fixture
def pack():
    return HarbourPack()


@pytest.fixture
def log(tmp_path, pack, at):
    """A harbour log written by hand: log.write([(day, text, who), ...], fetched=...)."""

    class Log:
        folder = tmp_path

        def __init__(self) -> None:
            self.restart()

        def restart(self, extractor=None) -> None:
            """A new run on the same data: nothing is kept in memory between two runs."""
            self.pipeline = Pipeline(
                pack,
                [],
                extractor or RulesExtractor(),
                LocalFiles(tmp_path),
                clock=lambda: at("2026-01-10T07:00"),
            )

        def item(self, lines, fetched, source="log", tentative=False, item_id="page") -> RawItem:
            payload = {
                "lines": [{"day": day, "text": text, "by": who.split()} for day, text, who in lines]
            }
            return RawItem(
                source_id=source,
                item_id=item_id,
                revision=str(payload) + str(tentative),
                content_type="log",
                url=f"https://example.org/{item_id}",
                published_at=at("2026-01-10T06:00"),
                fetched_at=at(fetched),
                payload=payload,
                credit=Link(label=source.capitalize(), url="https://example.org/page"),
                tentative=tentative,
            )

        def write(self, lines, fetched="2026-01-10T07:00", source="log", **options) -> int:
            item = self.item(lines, fetched, source, **options)
            return self.pipeline.raw_store.add(source, Batch([item], at(fetched))).written

        def facts(self, moment="2026-01-12T00:00"):
            return self.pipeline.facts(at(moment))[0]

        def view(self, since="2026-01-10T00:00", until="2026-01-12T00:00"):
            return self.pipeline.view(at(since), at(until))

    return Log()
