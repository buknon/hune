from datetime import UTC, datetime
from pathlib import Path

import pytest

from hune.core.contracts import RawItem
from hune.core.files import LocalFiles
from hune.core.pipeline import Pipeline
from hune.core.ports import Batch
from hune.extractors.rules import RulesExtractor
from hune_starship.pack import StarshipPack


def _at(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


@pytest.fixture(scope="session")
def root() -> Path:
    return Path(__file__).parent.parent


@pytest.fixture(scope="session")
def pack() -> StarshipPack:
    return StarshipPack()


@pytest.fixture
def feed(tmp_path, pack):
    """A pipeline fed by hand. Vehicles numbered 9x are invented for the tests."""

    class Feed:
        def __init__(self) -> None:
            self.pipeline = Pipeline(pack, [], RulesExtractor(), LocalFiles(tmp_path))

        def comment(self, text: str, fetched: str, item_id: str = "c1") -> int:
            item = RawItem(
                source_id="lemmy",
                item_id=item_id,
                revision=text,
                content_type="lemmy.comment",
                url="https://example.org/c1",
                published_at=_at("2026-01-10T06:00"),
                fetched_at=_at(fetched),
                payload={"text": text},
            )
            return self.store(Batch([item], item.fetched_at), "lemmy")

        def store(self, batch: Batch, source: str) -> int:
            return self.pipeline.raw_store.add(source, batch).written

        def facts(self, moment: str):
            return self.pipeline.facts(_at(moment))[0]

        def view(self, since: str, until: str):
            return self.pipeline.view(_at(since), _at(until))

    return Feed()
