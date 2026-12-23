import random

import pytest

from hune.core.contracts import Reliability
from hune.core.ports import Batch, Draft
from hune.core.reconcile import reconcile
from hune.renderers.markdown import MarkdownRenderer

DAY, NEXT, LATER = "2026-01-09", "2026-01-10", "2026-01-11"
ARRIVES = "Ferry arrives at north dock"


def digest(log, **period) -> str:
    return MarkdownRenderer().render(log.view(**period), log.pipeline.pack)


# --- Storage --------------------------------------------------------------------------------------


def test_unchanged_document_is_stored_once(log):
    assert log.write([(DAY, ARRIVES, "alice")]) == 1
    assert log.write([(DAY, ARRIVES, "alice")], fetched="2026-01-10T08:00") == 0


def test_past_facts_can_be_rebuilt(log):
    log.write([(DAY, "Ferry sails", "alice")], fetched="2026-01-10T07:00")
    log.write([(DAY, ARRIVES, "alice")], fetched="2026-01-10T12:00")
    assert [f.type for f in log.facts("2026-01-10T08:00")] == ["sails"]
    assert [f.type for f in log.facts("2026-01-10T13:00")] == ["arrives"]


def test_document_missing_from_a_full_list_is_removed(log, at):
    store = log.pipeline.raw_store
    first = log.item([(DAY, ARRIVES, "alice")], "2026-01-10T07:00", item_id="a")
    second = log.item([(DAY, "Tug sails", "bob")], "2026-01-10T07:00", item_id="b")
    store.add("log", Batch([first, second], at("2026-01-10T07:00")))
    since = at("2026-01-01T00:00")
    again = log.item([(DAY, ARRIVES, "alice")], "2026-01-11T07:00", item_id="a")
    stored = store.add("log", Batch([again], at("2026-01-11T07:00"), complete_since=since))
    assert (stored.written, stored.removed) == (0, 1)
    assert [f.entity for f in log.facts("2026-01-10T08:00")] == ["Ferry", "Tug"]
    assert [f.entity for f in log.facts("2026-01-11T08:00")] == ["Ferry"]
    assert "Retiré par la source : Tug sails" in digest(log, since="2026-01-10T08:00")


def test_an_empty_answer_removes_nothing(log, at):
    log.write([(DAY, ARRIVES, "alice")])
    empty = Batch([], at("2026-01-11T07:00"), complete_since=at("2026-01-01T00:00"))
    assert log.pipeline.raw_store.add("log", empty).removed == 0


def test_a_document_older_than_the_list_is_kept(log, at):
    log.write([(DAY, ARRIVES, "alice")], item_id="old")  # published on 2026-01-10
    other = log.item([(DAY, "Tug sails", "bob")], "2026-01-11T07:00", item_id="new")
    recent = Batch([other], at("2026-01-11T07:00"), complete_since=at("2026-01-10T12:00"))
    assert log.pipeline.raw_store.add("log", recent).removed == 0


# --- Reliability ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("who", "expected"),
    [
        ("alice", Reliability.REPORTED),
        ("alice bob", Reliability.CORROBORATED),
        ("alice office", Reliability.OFFICIAL),
        ("", Reliability.REPORTED),
        ("stranger passer-by", Reliability.REPORTED),
    ],
)
def test_reliability_counts_publishers(log, who, expected):
    log.write([(DAY, ARRIVES, who)])
    [fact] = log.facts()
    assert fact.reliability is expected


def test_same_publisher_through_two_sources_counts_once(log):
    log.write([(DAY, ARRIVES, "alice")], source="one")
    log.write([(DAY, ARRIVES, "alice")], source="two")
    [fact] = log.facts()
    assert len(fact.claims) == 2
    assert fact.reliability is Reliability.REPORTED


def test_tentative_item_adds_no_weight(log):
    log.write([(DAY, ARRIVES, "alice bob")], source="rumours", tentative=True)
    [fact] = log.facts()
    assert fact.reliability is Reliability.REPORTED
    assert [o.key for o in fact.partial_origins] == ["alice", "bob"]
    log.write([(DAY, ARRIVES, "alice")], source="log")
    [fact] = log.facts()
    assert fact.reliability is Reliability.REPORTED
    assert [o.key for o in fact.origins] == ["alice"]


def test_only_those_who_say_everything_vouch_for_the_fact(log):
    log.write([(DAY, ARRIVES, "alice")], source="one")
    log.write([(DAY, "Ferry arrives", "bob office")], source="two")
    [fact] = log.facts()
    assert fact.attributes == {"dock": "north dock"}
    # Bob and the office saw the ferry arrive. Only Alice says where.
    assert fact.reliability is Reliability.REPORTED
    assert [o.key for o in fact.origins] == ["alice"]
    assert [o.key for o in fact.partial_origins] == ["bob", "office"]
    text = digest(log)
    assert "[non recoupé] ([Alice](https://alice.example) ; en partie : [Bob]" in text


def test_a_new_publisher_updates_the_fact(log):
    log.write([(DAY, ARRIVES, "alice")], source="one", fetched="2026-01-10T07:00")
    log.write([(DAY, ARRIVES, "bob")], source="two", fetched="2026-01-10T12:00")
    [change] = log.view("2026-01-10T08:00", "2026-01-10T13:00").changes
    assert change.action == "updated"
    assert change.previous.reliability is Reliability.REPORTED
    assert change.fact.reliability is Reliability.CORROBORATED
    assert "[recoupé, auparavant non recoupé]" in digest(log, since="2026-01-10T08:00")


# --- Merging --------------------------------------------------------------------------------------


def test_ambiguous_claim_is_held_back(log):
    log.write([(DAY, ARRIVES, "alice"), (DAY, "Ferry arrives at south dock", "alice")])
    log.write([(DAY, "Ferry arrives", "bob")], source="other")
    assert len(log.facts()) == 2
    assert len(log.view().held) == 1


def test_the_precise_value_wins(log):
    log.write([(DAY, "Ferry arrives at harbour", "alice")], source="one")
    log.write([(DAY, ARRIVES, "bob")], source="two")
    [fact] = log.facts()
    assert fact.attributes == {"dock": "north dock"}


@pytest.mark.parametrize("names", [("one", "two"), ("zzz", "aaa")])
def test_sources_may_disagree_by_one_day_but_not_with_themselves(log, names):
    first, second = names
    log.write([(DAY, ARRIVES, "alice"), (NEXT, ARRIVES, "alice")], source=first)
    log.write([(NEXT, ARRIVES, "bob")], source=second)
    assert [(f.when.at.day, len(f.claims)) for f in log.facts()] == [(9, 1), (10, 2)]


def test_a_chain_of_one_day_gaps_is_not_one_event(log):
    for source, day in (("one", DAY), ("two", NEXT), ("three", LATER)):
        log.write([(day, ARRIVES, "alice")], source=source)
    assert [(f.when.at.day, len(f.claims)) for f in log.facts()] == [(9, 2), (11, 1)]


def test_the_best_attested_day_is_the_one_shown(log):
    log.write([(DAY, ARRIVES, "alice")], source="one")
    log.write([(NEXT, ARRIVES, "bob")], source="two")
    log.write([(NEXT, ARRIVES, "office")], source="three")
    [fact] = log.facts()
    assert fact.when.at.day == 10


def test_the_result_does_not_depend_on_the_order_of_the_claims(log, pack):
    log.write([(DAY, ARRIVES, "alice"), (NEXT, ARRIVES, "alice")], source="one")
    log.write([(NEXT, "Ferry arrives", "bob"), (LATER, ARRIVES, "bob")], source="two")
    log.write(
        [(DAY, "Ferry arrives at harbour", "office"), (NEXT, "Tug sails", "")], source="three"
    )
    facts = log.facts()
    claims = [claim for fact in facts for claim in fact.claims]
    assert len(facts) > 2
    shuffle = random.Random(7)
    for _ in range(20):
        shuffle.shuffle(claims)
        assert reconcile(claims, pack)[0] == facts


def test_a_well_attested_day_gathers_its_two_neighbours(log):
    log.write([("2026-01-08", ARRIVES, "alice")], source="early")
    log.write([(DAY, ARRIVES, "bob")], source="one")
    log.write([(DAY, ARRIVES, "office")], source="two")
    log.write([(NEXT, ARRIVES, "alice")], source="late")
    # Read day by day, the 8th and the 9th would merge and leave the 10th alone.
    [fact] = log.facts()
    assert (fact.when.at.day, len(fact.claims)) == (9, 4)


def test_states_keep_their_latest_value(log, monkeypatch, pack, at):
    def as_state(draft, segment, raw, by):
        claim = type(pack).normalise(pack, draft, segment, raw, by)
        return claim.model_copy(update={"kind": "state"})

    def publish(day, text, item_id):
        item = log.item([(DAY, text, "alice")], f"{day}T07:00", item_id=item_id)
        item = item.model_copy(update={"published_at": at(f"{day}T06:00")})
        log.pipeline.raw_store._write(item)

    monkeypatch.setattr(pack, "normalise", as_state)
    # The document read last is the oldest one: what counts is when a value was published.
    publish("2026-01-11", "Ferry arrives at south dock", "b")
    assert [f.attributes["dock"] for f in log.facts("2026-01-11T08:00")] == ["south dock"]
    old = log.item([(DAY, ARRIVES, "alice")], "2026-01-12T07:00", item_id="a")
    log.pipeline.raw_store._write(old.model_copy(update={"published_at": at("2026-01-09T06:00")}))
    log.restart()
    monkeypatch.setattr(log.pipeline.pack, "normalise", as_state)
    assert [f.attributes["dock"] for f in log.facts("2026-01-12T08:00")] == ["south dock"]


# --- Corrections ----------------------------------------------------------------------------------


def test_removing_a_line_retracts_its_fact(log):
    log.write(
        [(DAY, "Ferry sails", "alice"), (DAY, "Tug sails", "bob")], fetched="2026-01-10T07:00"
    )
    log.write([(DAY, "Tug sails", "bob")], fetched="2026-01-10T12:00")
    [change] = log.view("2026-01-10T08:00", "2026-01-10T13:00").changes
    assert (change.action, change.fact.entity) == ("retracted", "Ferry")


def test_changing_a_line_is_a_correction_that_shows_both_versions(log):
    log.write([(DAY, ARRIVES, "alice")], fetched="2026-01-10T07:00")
    log.write([(DAY, "Ferry arrives at south dock", "alice")], fetched="2026-01-10T12:00")
    [change] = log.view("2026-01-10T08:00", "2026-01-10T13:00").changes
    assert change.action == "updated"
    assert change.previous.attributes == {"dock": "north dock"}
    text = digest(log, since="2026-01-10T08:00", until="2026-01-10T13:00")
    assert "## Corrections" in text
    assert "Ferry arrives at south dock [non recoupé]" in text
    assert "Auparavant : Ferry arrives at north dock" in text


@pytest.mark.parametrize(
    ("after", "expected"),
    [
        ("Tug sails", "Retiré par la source : Ferry arrives at north dock"),
        ("Ferry arrives at south dock", "Auparavant : Ferry arrives at north dock"),
    ],
)
def test_a_late_correction_is_shown_however_old_the_fact(log, after, expected):
    old = "2025-12-01"
    log.write([(old, ARRIVES, "alice")], fetched="2026-01-10T07:00")
    log.write([(old, after, "alice")], fetched="2026-01-20T07:00")
    text = digest(log, since="2026-01-19T00:00", until="2026-01-21T00:00")
    assert "## Corrections" in text
    assert expected in text


def test_an_update_that_changes_nothing_visible_is_not_shown(log):
    log.write([(DAY, ARRIVES, "alice")], source="one", fetched="2026-01-10T07:00")
    log.write([(DAY, ARRIVES, "alice")], source="two", fetched="2026-01-10T12:00")
    assert "Rien de nouveau." in digest(log, since="2026-01-10T08:00", until="2026-01-10T13:00")


# --- Extraction -----------------------------------------------------------------------------------


@pytest.mark.parametrize("quote", ["Ferry arrives on fire", "", "   "])
def test_invented_or_empty_quote_is_rejected(log, monkeypatch, quote):
    invented = Draft(type="arrives", entity="Ferry", quote=quote)
    monkeypatch.setattr(log.pipeline.extractor, "extract", lambda segment, pack: [invented])
    log.write([(DAY, ARRIVES, "alice")])
    assert log.facts() == []
    assert sum(log.pipeline.rejected.values()) == 1


def test_rejections_are_counted_once_per_run(log, monkeypatch):
    invented = Draft(type="arrives", entity="Ferry", quote="Ferry arrives on fire")
    monkeypatch.setattr(log.pipeline.extractor, "extract", lambda segment, pack: [invented])
    log.write([(DAY, ARRIVES, "alice")])
    assert log.view().rejected == 1


# --- Digest ---------------------------------------------------------------------------------------


def test_digest_names_publishers_and_credits_sources(log):
    log.write([(DAY, ARRIVES, "alice bob")])
    text = digest(log)
    assert "- Ferry arrives at north dock [recoupé] ([Alice](https://alice.example), [Bob]" in text
    assert "via [Log](https://example.org/page)" in text
    assert "1 document(s) lu(s), 1 fait(s) connu(s), 0 extraction(s) rejetée(s)." in text


def test_text_copied_from_a_source_cannot_inject_markup(log):
    nasty = "<img/src=x>[x](javascript:alert)"
    log.write([(DAY, ARRIVES, nasty)])
    text = digest(log)
    assert "<img" not in text
    assert "](javascript" not in text


def test_an_old_new_fact_is_counted_not_listed(log):
    log.write([("2025-12-01", ARRIVES, "alice")])
    text = digest(log)
    assert "Rien de nouveau." in text
    assert "1 fait(s) antérieur(s) au 07/01/2026" in text
