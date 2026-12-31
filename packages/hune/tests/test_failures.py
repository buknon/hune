"""Everything fails: each test breaks one thing and checks that the run goes on and says so."""

import json

import pytest

from hune.core.ports import Batch, Draft, Postponed, Runaway
from hune.core.raw_store import RawStore
from hune.renderers.markdown import MarkdownRenderer

DAY = "2026-01-09"
ARRIVES = "Ferry arrives at north dock"


class Paid:
    """An extractor that costs money: each call is counted."""

    version = "paid"
    costly = True

    def __init__(self, fail_on: str | None = None) -> None:
        self.calls: list[str] = []
        self.fail_on = fail_on

    def extract(self, segment, pack):
        self.calls.append(segment.text)
        if segment.text == self.fail_on:
            raise RuntimeError("incomplete answer from the model: max_tokens")
        return pack.extract_with_rules(segment)


def digest(log, **period) -> str:
    return MarkdownRenderer().render(log.view(**period), log.pipeline.pack)


# --- Sources -------------------------------------------------------------------------------------


def test_a_failed_source_stops_nothing_and_shows_in_the_digest(log):
    class Broken:
        source_id = "broken"

        def fetch(self):
            raise RuntimeError("boom")

    class Empty:
        source_id = "empty"

        def fetch(self):
            return []

    log.pipeline.connectors = [Broken(), Empty()]
    collection = log.pipeline.collect()
    assert collection.sources["broken"].error == "RuntimeError: boom"
    assert (collection.unread, collection.silent) == (("broken",), ("empty",))
    # The report is kept: a digest written later, by another run, still knows.
    log.restart()
    text = digest(log)
    assert "digest incomplet. Source(s) non lue(s) : broken" in text
    assert "source(s) sans aucun document : empty" in text


def test_a_past_digest_ignores_what_was_collected_later(log):
    class Broken:
        source_id = "broken"

        def fetch(self):
            raise RuntimeError("boom")

    log.pipeline.connectors = [Broken()]
    log.pipeline.collect()  # at 2026-01-10T07:00, the clock of the fixture
    assert "Source(s) non lue(s)" in digest(log, until="2026-01-10T08:00")
    assert "Source(s) non lue(s)" not in digest(
        log, since="2026-01-08T00:00", until="2026-01-10T06:00"
    )


def test_a_digest_says_when_the_last_collection_is_old(log):
    log.pipeline.collect()  # at 2026-01-10T07:00, the clock of the fixture
    assert "dernière collecte" not in digest(log, until="2026-01-11T00:00")
    assert "la dernière collecte date du 10/01/2026 08:00" in digest(log, until="2026-01-12T00:00")


# --- Storage -------------------------------------------------------------------------------------


@pytest.mark.parametrize("damage", ["", '{"source_id": "log", "item_id"', '{"unknown": 1}'])
def test_an_unreadable_file_is_set_aside_and_named(log, damage):
    log.write([(DAY, ARRIVES, "alice")], item_id="good")
    log.write([(DAY, "Tug sails", "bob")], item_id="bad")
    [broken] = [p for p in log.folder.glob("raw/*/*/*.json") if "Tug" in p.read_text()]
    broken.write_text(damage)
    log.restart()
    assert [f.entity for f in log.facts()] == ["Ferry"]
    [problem] = log.pipeline.quarantined.values()
    assert problem.where == str(broken)
    assert "1 élément(s) illisible(s) mis de côté" in digest(log)


def test_a_damaged_file_does_not_hide_the_previous_revision_from_the_store(log, at):
    log.write([(DAY, ARRIVES, "alice")], fetched="2026-01-10T07:00")
    [first] = log.folder.glob("raw/*/*/*.json")
    (first.parent / "20260110T080000000000Z_ffff.json").write_text("{")
    log.restart()
    # The same content comes again: the store compares it to the last readable revision.
    assert log.write([(DAY, ARRIVES, "alice")], fetched="2026-01-10T09:00") == 0


def test_writes_leave_no_partial_file(log):
    log.write([(DAY, ARRIVES, "alice")])
    assert [p.suffix for p in log.folder.rglob("*") if p.is_file()] == [".json"]


def test_the_same_revision_stored_twice_counts_once(log, at):
    """Two runs at the same time can both store the same revision."""
    item = log.item([(DAY, ARRIVES, "alice")], "2026-01-10T07:00")
    store: RawStore = log.pipeline.raw_store
    store._write(item)
    store._write(item.model_copy(update={"fetched_at": at("2026-01-10T07:00:01")}))
    [fact] = log.facts()
    assert len(fact.claims) == 1


# --- Content -------------------------------------------------------------------------------------


def test_a_document_the_pack_cannot_read_is_set_aside(log, at):
    log.write([(DAY, ARRIVES, "alice")], item_id="good")
    bad = log.item([], "2026-01-10T07:00", item_id="bad").model_copy(
        update={"payload": {"lines": [{"day": "2026-02-30", "text": "Tug sails", "by": []}]}}
    )
    log.pipeline.raw_store._write(bad)
    assert [f.entity for f in log.facts()] == ["Ferry"]
    [problem] = log.pipeline.quarantined.values()
    assert problem.where == "log: https://example.org/bad"
    assert "ValueError" in problem.reason


def test_a_corrected_document_is_read_again(log):
    """The bad revision is replaced: nothing stays blocked once the author fixes it."""
    log.write([(DAY, ARRIVES, "alice")], fetched="2026-01-10T07:00")
    [stored] = log.folder.glob("raw/*/*/*.json")
    stored.write_text(stored.read_text().replace(DAY, "2026-02-30"))
    log.restart()
    assert log.facts() == []
    log.restart()
    log.write([(DAY, ARRIVES, "alice")], fetched="2026-01-11T07:00")
    assert [f.entity for f in log.facts()] == ["Ferry"]
    assert log.pipeline.quarantined == {}


def test_a_draft_the_pack_chokes_on_is_rejected(log, monkeypatch, pack):
    def choke(draft, segment, raw, by):
        raise ValueError("status 'maybe' is not allowed")

    log.write([(DAY, ARRIVES, "alice")])
    monkeypatch.setattr(pack, "normalise", choke)
    assert log.facts() == []
    assert log.pipeline.rejected == {"draft the domain pack cannot read": 1}


# --- Extraction ----------------------------------------------------------------------------------


def test_a_failed_extraction_sets_one_segment_aside_and_is_tried_again(log):
    log.restart(Paid(fail_on="Tug sails"))
    log.write([(DAY, ARRIVES, "alice"), (DAY, "Tug sails", "bob")])
    view = log.view()
    assert [c.fact.entity for c in view.changes] == ["Ferry"]
    assert "not extracted, RuntimeError: incomplete answer" in view.quarantined[0].reason
    # Two readings of the facts in one run, one attempt.
    assert log.pipeline.extractor.calls == [ARRIVES, "Tug sails"]
    # The failure is not kept: the next run pays for that segment only.
    log.restart(Paid())
    assert [f.entity for f in log.facts()] == ["Ferry", "Tug"]
    assert log.pipeline.extractor.calls == ["Tug sails"]


def test_a_costly_extraction_is_kept_and_follows_the_prompt(log, pack, monkeypatch):
    log.write([(DAY, ARRIVES, "alice")], fetched="2026-01-10T07:00")
    log.restart(Paid())
    log.facts()
    log.write([(DAY, ARRIVES, "alice"), (DAY, "Tug sails", "bob")], fetched="2026-01-10T12:00")
    log.facts()
    assert log.pipeline.extractor.calls == [ARRIVES, "Tug sails"]  # only the new line is paid
    log.restart(Paid())
    log.facts()
    assert log.pipeline.extractor.calls == []
    monkeypatch.setattr(pack, "prompt", "Extract the boats, and nothing else.")
    log.restart(Paid())
    log.facts()
    assert log.pipeline.extractor.calls == [ARRIVES, "Tug sails"]


def test_a_runaway_segment_is_shown_and_not_paid_again(log):
    from hune.extractors.bedrock import BedrockExtractor
    from test_components import converse

    log.write([(DAY, ARRIVES, "alice"), (DAY, "Tug sails", "bob")])
    first = BedrockExtractor("m", client=converse(stop="max_tokens"), max_calls=1)
    log.restart(first)
    assert log.facts() == []
    assert not log.pipeline.quarantined
    assert (first.usage["runaway"], log.view().runaway) == (1, 1)
    assert "1 passage(s) non analysé(s) : le modèle n'a pas abouti" in digest(log)
    second = BedrockExtractor("m", client=converse())  # a second call would be a new response
    log.restart(second)
    assert log.facts() == []
    assert second.usage["calls"] == 1  # only the segment the first run postponed
    assert log.view().runaway == 1  # a kept runaway is still shown
    third = BedrockExtractor("another", client=converse())  # another model asks again
    log.restart(third)
    log.facts()
    assert third.usage["calls"] == 2


def test_a_runaway_segment_is_named_apart_from_the_postponed_ones(log, caplog):
    from hune.extractors.bedrock import BedrockExtractor
    from test_components import converse

    log.write([(DAY, ARRIVES, "alice"), (DAY, "Tug sails", "bob")])
    first = BedrockExtractor("m", client=converse(stop="max_tokens"), max_calls=1, max_tokens=100)
    log.restart(first)
    with caplog.at_level("WARNING", logger="hune"):
        view = log.view()
    [found] = view.runaway_segments
    assert found.max_tokens == 100
    assert found.source and found.url and found.item_id and found.revision
    assert found.fingerprint in view.unread_segments
    assert (view.runaway, view.postponed) == (1, 1)  # the postponed one is not listed
    assert any(found.fingerprint in m and found.url in m for m in caplog.messages)
    [marker] = (log.folder / "extractions").glob("*.runaway")
    assert json.loads(marker.read_text()) == found.model_dump()
    # A later run meets the kept marker and names the segment again.
    log.restart(BedrockExtractor("m", client=converse(), max_calls=0, max_tokens=100))
    assert log.view().runaway_segments == (found,)


def test_a_marker_with_only_the_ceiling_is_still_read(log):
    from hune.extractors.bedrock import BedrockExtractor
    from test_components import converse

    log.write([(DAY, ARRIVES, "alice")])
    log.restart(BedrockExtractor("m", client=converse(stop="max_tokens"), max_tokens=100))
    log.facts()
    [marker] = (log.folder / "extractions").glob("*.runaway")
    marker.write_text("100")  # what an older run left
    same = BedrockExtractor("m", client=converse(), max_tokens=100)
    log.restart(same)
    [found] = log.view().runaway_segments
    assert (same.usage["calls"], found.max_tokens, found.source) == (0, 100, "log")


def test_an_archive_without_the_runaway_segments_is_accepted():
    from hune.core.contracts import FactView

    kept = {"subject": "s", "since": "2026-01-01T00:00:00Z", "until": "2026-01-02T00:00:00Z"}
    assert FactView.model_validate({**kept, "changes": []}).runaway_segments == ()


def test_a_higher_ceiling_asks_a_runaway_segment_again_and_keeps_the_others(log):
    from hune.extractors.bedrock import BedrockExtractor
    from test_components import converse

    log.write([(DAY, ARRIVES, "alice")])
    log.restart(BedrockExtractor("m", client=converse(stop="max_tokens"), max_tokens=100))
    log.facts()
    same = BedrockExtractor("m", client=converse(), max_tokens=100)
    log.restart(same)
    log.facts()
    assert same.usage["calls"] == 0
    higher = BedrockExtractor("m", client=converse(), max_tokens=200)
    log.restart(higher)
    log.facts()
    assert (higher.usage["calls"], log.view().runaway) == (1, 0)
    lower = BedrockExtractor("m", client=converse(), max_tokens=50)  # the answer is kept now
    log.restart(lower)
    log.facts()
    assert lower.usage["calls"] == 0


def test_a_normal_extraction_is_kept_whatever_the_ceiling(log):
    from hune.extractors.bedrock import BedrockExtractor
    from test_components import converse

    log.write([(DAY, ARRIVES, "alice")])
    log.restart(BedrockExtractor("m", client=converse(), max_tokens=100))
    log.facts()
    other = BedrockExtractor("m", client=converse(), max_tokens=9000)
    log.restart(other)
    log.facts()
    assert other.usage["calls"] == 0


def test_another_model_does_not_reuse_the_extractions_of_the_first(log):
    log.write([(DAY, ARRIVES, "alice")])
    log.restart(Paid())
    log.facts()
    other = Paid()
    other.version = "paid-2"
    log.restart(other)
    log.facts()
    assert other.calls == [ARRIVES]


def test_a_free_extraction_is_not_kept(log):
    log.write([(DAY, ARRIVES, "alice")])
    log.facts()
    assert not (log.folder / "extractions").exists()


def test_a_damaged_cache_entry_is_extracted_again(log):
    log.write([(DAY, ARRIVES, "alice")])
    log.restart(Paid())
    log.facts()
    [entry] = (log.folder / "extractions").glob("*.json")
    assert json.loads(entry.read_text())[0]["entity"] == "Ferry"
    entry.write_text('[{"type": 3')
    log.restart(Paid())
    assert [f.entity for f in log.facts()] == ["Ferry"]
    assert log.pipeline.extractor.calls == [ARRIVES]


def test_an_invalid_draft_never_reaches_the_cache(log):
    class Sloppy(Paid):
        def extract(self, segment, pack):
            self.calls.append(segment.text)
            return [Draft.model_validate({"type": "arrives", "entity": None, "quote": "x"})]

    log.write([(DAY, ARRIVES, "alice")])
    log.restart(Sloppy())
    assert log.facts() == []
    assert not list((log.folder / "extractions").glob("*.json"))
    assert len(log.pipeline.quarantined) == 1


def test_an_extractor_at_its_ceiling_postpones_the_rest(log):
    class Capped(Paid):
        def extract(self, segment, pack):
            if len(self.calls) >= 1:
                raise Postponed("ceiling of 1 call reached")
            return super().extract(segment, pack)

    log.restart(Capped())
    log.write([(DAY, ARRIVES, "alice"), (DAY, "Tug sails", "bob"), (DAY, "Barge sails", "bob")])
    view = log.view()
    assert [c.fact.entity for c in view.changes] == ["Ferry"]
    assert (view.postponed, view.quarantined) == (2, ())
    assert "2 passage(s) non analysé(s) : le plafond d'appels" in digest(log)
    # The next run goes on where this one stopped.
    log.restart(Capped())
    assert [f.entity for f in log.facts()] == ["Ferry", "Tug"]


class Capped(Paid):
    """Stops at its ceiling of calls, as the Bedrock extractor does."""

    def __init__(self, ceiling: int) -> None:
        super().__init__()
        self.ceiling = ceiling

    def extract(self, segment, pack):
        if len(self.calls) >= self.ceiling:
            raise Postponed("ceiling reached")
        return super().extract(segment, pack)


def deliver(log, extractor, since, until) -> list[str]:
    """One scheduled run: a new process, a digest, its archive. Returns what it announces."""
    log.restart(extractor)
    view = log.view(since, until)
    log.pipeline.journal.archive(view, "")
    return [change.fact.entity for change in view.changes]


NIGHT, MORNING = "2026-01-10T00:00", "2026-01-10T08:00"
NEXT, LAST = "2026-01-11T08:00", "2026-01-12T08:00"


def test_a_postponed_segment_is_announced_once_when_it_is_read(log):
    log.write([(DAY, ARRIVES, "alice"), (DAY, "Tug sails", "bob")])
    assert deliver(log, Capped(1), NIGHT, MORNING) == ["Ferry"]
    assert deliver(log, Capped(1), MORNING, NEXT) == ["Tug"]
    assert deliver(log, Capped(1), NEXT, LAST) == []


def test_a_segment_that_failed_is_announced_when_it_is_read(log):
    log.write([(DAY, ARRIVES, "alice"), (DAY, "Tug sails", "bob")])
    assert deliver(log, Paid(fail_on="Tug sails"), NIGHT, MORNING) == ["Ferry"]
    assert deliver(log, Paid(), MORNING, NEXT) == ["Tug"]


def test_a_runaway_segment_is_announced_when_a_higher_ceiling_reads_it(log):
    class Bounded(Paid):
        def __init__(self, max_tokens):
            super().__init__()
            self.max_tokens = max_tokens

        def extract(self, segment, pack):
            if self.max_tokens < 200:
                raise Runaway(self.max_tokens)
            return super().extract(segment, pack)

    log.write([(DAY, ARRIVES, "alice")])
    assert deliver(log, Bounded(100), NIGHT, MORNING) == []
    assert deliver(log, Bounded(100), MORNING, NEXT) == []  # kept as a runaway, still unread
    assert deliver(log, Bounded(200), NEXT, LAST) == ["Ferry"]


def test_a_backlog_never_delays_the_news(log):
    log.write([(DAY, "Tug sails", "bob"), (DAY, "Barge sails", "bob")], item_id="old")
    log.write([(DAY, ARRIVES, "alice")], fetched="2026-01-10T12:00", item_id="new")
    extractor = Capped(1)
    assert deliver(log, extractor, MORNING, NEXT) == ["Ferry"]
    assert extractor.calls == [ARRIVES]


def test_an_archive_without_the_list_of_unread_segments_is_accepted(log):
    log.write([(DAY, ARRIVES, "alice")])
    deliver(log, Capped(0), NIGHT, MORNING)
    [archive] = (log.folder / "digests").glob("*.json")
    kept = json.loads(archive.read_text())
    del kept["unread_segments"]
    archive.write_text(json.dumps(kept))
    assert deliver(log, Paid(), MORNING, NEXT) == []  # what 0.6 left unread stays silent


def test_a_source_with_nothing_for_us_today_is_not_silent(log, at):
    """The answer held 86 records, none of them kept: the source answered."""
    stored = log.pipeline.raw_store.add("notices", Batch([], at("2026-01-10T07:00"), answered=86))
    assert stored.seen == 86


def test_a_notice_that_left_a_filtered_list_is_removed(log, at):
    since = at("2026-01-01T00:00")
    item = log.item([(DAY, ARRIVES, "alice")], "2026-01-10T07:00", source="notices")
    log.pipeline.raw_store.add("notices", Batch([item], at("2026-01-10T07:00"), since, answered=86))
    later = Batch([], at("2026-01-11T07:00"), complete_since=since, answered=85)
    assert log.pipeline.raw_store.add("notices", later).removed == 1
