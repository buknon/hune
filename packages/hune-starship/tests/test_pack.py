from datetime import UTC, date, datetime, timedelta

import pytest

from hune.core.contracts import RawItem, Segment, When
from hune.core.ports import Batch, Draft
from hune.evaluation import evaluate
from hune.extractors.rules import RulesExtractor
from hune.renderers.markdown import MarkdownRenderer
from hune_starship import reading
from hune_starship.connectors.launch_library import LaunchLibraryConnector

TABLE = """
As of 2026-01-08

| Ship | Location | Status | Comments |
|---|---|---|---|
| S99 | Megabay 2 | Stacked | [note](https://example.org) |

| Booster | Location | Status | Comment |
|:--|:--|:--|:--|
| B99 | Pad 2 | Testing | |
"""


def test_rules_do_not_regress(pack, root):
    score = evaluate(RulesExtractor(), pack, root / "evaluation/golden.yaml")
    assert score.precision == 1.0, score.report()
    assert score.recall >= 0.95, score.report()


def test_daily_update_structure():
    text = (
        "2026-01-09:\n\n"
        "- **Florida:** First. ([NSF 1](https://x.com/NASASpaceflight/status/1), [archive](https://web.archive.org/x))\n"
        "- Second, under the same heading.\n"
        "- **Pad 2:** (Jan 8th addendum) Third.\n"
    )
    first, second, third = reading.daily_update(text)
    assert (first.context, first.text) == ("Florida", "First.")
    assert len(first.links) == 2
    assert second.context == "Florida"
    assert (third.context, third.text, third.when.at.day) == ("Pad 2", "Third.", 8)


def test_comment_without_a_date_header_is_ignored():
    assert reading.daily_update("Great pictures!\n- S99 static fire") == []


def test_status_tables():
    assert reading.status_tables(TABLE) == [
        (date(2026, 1, 8), "S99", "Megabay 2", "Stacked"),
        (date(2026, 1, 8), "B99", "Pad 2", "Testing"),
    ]


def test_publisher_comes_from_the_address_before_the_label(pack):
    from hune.core.contracts import Link

    links = (
        Link(label="ViX", url="https://x.com/NASASpaceflight/status/1"),
        Link(label="archive", url="https://web.archive.org/web/1"),
        Link(label="FAA", url="https://www.faa.gov/x"),
    )
    assert [o.key for o in pack.publishers.cited(links)] == ["nsf", "faa"]


@pytest.mark.parametrize(
    ("entity", "text", "accepted"),
    [
        ("S43", "Ship 43 cryo test", True),
        ("S43", "S42 cryo test", False),
        ("S4", "S43 cryo test", False),
        ("B18", "B18.1 cryo test", False),
        ("B43", "S43 cryo test", False),  # the right number, the wrong kind of vehicle
        ("Flight 43", "S43 cryo test", False),
        ("Falcon 9", "Falcon 9 static fire", False),
    ],
)
def test_entity_must_be_in_the_text(pack, entity, text, accepted):
    draft = Draft(type="cryo_test", entity=entity, quote=text)
    assert (normalise(pack, draft, text) is not None) == accepted


def normalise(pack, draft, text, day=9):
    now = datetime(2026, 1, day, tzinfo=UTC)
    raw = RawItem(
        source_id="s",
        item_id="i",
        revision="1",
        content_type="t",
        url="",
        published_at=now,
        fetched_at=now,
        payload={},
    )
    return pack.normalise(draft, Segment(text=text, when=When(at=now)), raw, "test")


@pytest.mark.parametrize(
    ("fields", "accepted"),
    [
        ({}, True),
        ({"type": "explosion"}, False),  # not a type of the schema
        ({"status": "maybe"}, False),
        ({"occurred_on": "2026-01-12"}, True),
        ({"occurred_on": "2031-07-04"}, False),  # a text talks about days close to its own
        ({"occurred_on": "next week"}, False),
        ({"attributes": {"engines": 6}}, True),
        ({"attributes": {"engines": 33}}, False),  # a number the text does not give
        ({"attributes": {"engines": "six"}}, False),
        ({"type": "catch", "attributes": {"outcome": "glorious"}}, False),
        ({"attributes": {"mood": "tense"}}, False),
        ({"attributes": {"location": "the Moon"}}, True),  # unknown place: dropped, claim kept
    ],
)
def test_a_draft_cannot_bring_what_the_text_does_not_say(pack, fields, accepted):
    text = "S99 six-engine static fire at Massey's."
    draft = Draft(**{"type": "static_fire", "entity": "S99", "quote": text} | fields)
    claim = normalise(pack, draft, text)
    assert (claim is not None) == accepted
    if claim is not None:
        assert "location" not in claim.attributes or claim.attributes["location"] == "masseys"


@pytest.mark.parametrize(
    ("kind", "text", "given", "kept"),
    [
        # "third" is not a count: the cryo test stays, the count is dropped.
        ("cryo_test", "S45 undergoes its third cryo test.", {"count": 3}, {}),
        ("launch", "Flight 14 liftoff.", {"outcome": "success"}, {}),
        ("deluge_test", "Two deluge tests at Pad 2.", {"count": 2}, {}),
        (
            "transport",
            "S99 rolls to Pad 2.",
            {"location": "Pad 2", "to_location": "Pad 2"},
            {"to_location": "pad-2"},
        ),
        (
            "payload_deploy",
            "Flight 14: 24 satellites.",
            {"count": 24, "outcome": "success"},
            {"count": 24},
        ),
        ("catch", "S99 is caught.", {"outcome": "success", "count": 2}, {"outcome": "success"}),
    ],
)
def test_a_claim_keeps_only_the_attributes_of_its_type(pack, kind, text, given, kept):
    entity = {"launch": "Flight 14", "payload_deploy": "Flight 14", "deluge_test": "Pad 2"}.get(
        kind, "S99" if "S99" in text else "S45"
    )
    claim = normalise(pack, Draft(type=kind, entity=entity, quote=text, attributes=given), text)
    assert claim is not None
    assert claim.attributes == kept


def test_the_pack_version_follows_its_files(pack, monkeypatch, tmp_path):
    import shutil

    from hune_starship import pack as module

    copy = tmp_path / "pack"
    shutil.copytree(module.FOLDER, copy)
    monkeypatch.setattr(module, "FOLDER", copy)
    assert module._version() == pack.version
    (copy / "prompt.md").write_text("Another prompt.")
    assert module._version() != pack.version


def test_a_part_of_a_vehicle_is_not_the_vehicle(pack):
    when = When(at=datetime(2026, 1, 9, tzinfo=UTC))
    for text in ("S99 common dome enters Megabay 2.", "The aft section of B99 enters Megabay 1."):
        assert pack.extract_with_rules(Segment(text=text, when=when)) == []


NSF = "[NSF](https://x.com/NASASpaceflight/status/1)"
VIX = "[ViX](https://x.com/VickiCocks15/status/2)"


def test_exit_and_return_are_two_moves(feed):
    feed.comment(
        f"2026-01-09:\n- S99 exits Megabay 1. ({NSF})\n- S99 enters Megabay 1. ({NSF})",
        "2026-01-10T07:00",
    )
    assert len(feed.facts("2026-01-11T00:00")) == 2


def test_overnight_rollout_reported_on_two_days_is_one_move(feed):
    feed.comment(f"2026-01-09:\n- S99 exits Megabay 2. ({NSF})", "2026-01-10T07:00", "c1")
    feed.comment(
        f"2026-01-10:\n- S99 moves from Megabay 2 to Pad 2. ({VIX})", "2026-01-11T07:00", "c2"
    )
    [fact] = feed.facts("2026-01-12T00:00")
    assert fact.attributes == {"from_location": "megabay-2", "to_location": "pad-2"}


def test_schema_respects_bedrock_limits(pack):
    """Limits read in the Bedrock user guide on 2026-12-22."""
    optional = unions = 0

    def visit(node):
        nonlocal optional, unions
        if isinstance(node, list):
            for child in node:
                visit(child)
        if not isinstance(node, dict):
            return
        assert not node.keys() & {"minimum", "maximum", "multipleOf", "minLength", "maxLength"}
        # Bedrock rejects an enum next to a type list ("Enum value ... does not match declared
        # type"): a nullable enum is written as anyOf [{type, enum}, {type: null}].
        assert not (isinstance(node.get("type"), list) and "enum" in node)
        assert not node.keys() & {"$ref", "$defs", "pattern", "format", "const"}
        if node.get("type") == "object":
            assert node["additionalProperties"] is False
            optional += len(node["properties"].keys() - set(node["required"]))
        unions += isinstance(node.get("type"), list) or "anyOf" in node
        for child in node.values():
            visit(child)

    visit(pack.schema)
    assert optional <= 12
    assert unions <= 16


# --- Dates ----------------------------------------------------------------------------------------


def launch(status, last_updated, net="2026-01-10T02:30:00Z"):
    return {
        "id": "launch-99",
        "url": "https://ll.thespacedevs.com/2.3.0/launches/launch-99/",
        "name": "Starship | Demo (Starship Flight 99)",
        "status": {"abbrev": status},
        "net": net,
        "net_precision": {"name": "Minute"},
        "last_updated": last_updated,
        "pad": {"name": "Pad 2"},
    }


def library(feed, *launches, at):
    moment = datetime.fromisoformat(at).replace(tzinfo=UTC)
    feed.store(LaunchLibraryConnector.parse("ll2", {"results": list(launches)}, moment), "ll2")


def digest(feed, since, until) -> str:
    return MarkdownRenderer().render(feed.view(since, until), feed.pipeline.pack)


def test_an_evening_launch_stays_on_its_local_day(feed):
    """02:30 UTC on the 10th is 20:30 on the 9th at Starbase, where the catch is dated."""
    library(feed, launch("Success", "2026-01-10T04:00:00Z"), at="2026-01-10T07:00")
    feed.comment(
        f"2026-01-09:\n- **Flight 99:** Liftoff. ({NSF})\n- B99 is caught by the tower. ({NSF})",
        "2026-01-10T07:00",
    )
    facts = feed.facts("2026-01-11T00:00")
    [flight] = [f for f in facts if f.type == "launch"]
    assert len(flight.claims) == 2  # the two sources talk about the same liftoff
    text = digest(feed, "2026-01-09T00:00", "2026-01-11T00:00")
    assert "**09/01** Vol 99 : décollage à 20 h 30, heure de Starbase (02 h 30 UTC), succès" in text
    assert "**09/01** B99 : capture par la tour réussie" in text
    assert "Paris)." in text.splitlines()[2]  # the period, and nothing else, is in reader time


def test_a_flight_requalified_days_later_is_a_correction(feed):
    library(feed, launch("Success", "2026-01-10T04:00:00Z"), at="2026-01-10T07:00")
    library(feed, launch("Failure", "2026-01-15T12:00:00Z"), at="2026-01-16T07:00")
    text = digest(feed, "2026-01-15T08:00", "2026-01-16T08:00")
    assert "## Corrections" in text
    assert "UTC), échec [non recoupé]" in text
    assert "Auparavant : **09/01** Vol 99 : décollage à 20 h 30" in text
    assert "UTC), succès" in text


def test_a_moved_target_shows_the_previous_one(feed):
    library(feed, launch("Go", "2026-01-05T04:00:00Z"), at="2026-01-05T07:00")
    later = launch("Go", "2026-01-06T04:00:00Z", net="2026-01-12T02:30:00Z")
    library(feed, later, at="2026-01-06T07:00")
    text = digest(feed, "2026-01-05T08:00", "2026-01-06T08:00")
    assert "Vol 99 : décollage visé le 11/01 à 20 h 30, heure de Starbase (02 h 30 UTC)" in text
    assert "(auparavant : le 09/01 à 20 h 30" in text
    # A change of status that leaves the sentence as it was is not news.
    hold = launch("TBC", "2026-01-07T04:00:00Z", net="2026-01-12T02:30:00Z")
    library(feed, hold, at="2026-01-07T07:00")
    [change] = feed.view("2026-01-06T08:00", "2026-01-07T08:00").changes
    assert change.fact.attributes["status"] == "TBC"
    assert "Rien de nouveau." in digest(feed, "2026-01-06T08:00", "2026-01-07T08:00")


def test_road_notices_and_status_tables_are_kept_but_not_shown(feed):
    feed.comment(
        "2026-01-09:\n- Road delay 'Pad to Production' posted for Jan 10. "
        "([starbase.texas.gov](https://starbase.texas.gov/x))",
        "2026-01-10T07:00",
    )
    item = RawItem(
        source_id="lemmy",
        item_id="thread",
        revision="1",
        content_type="lemmy.post",
        url="https://example.org/post/1",
        published_at=datetime(2026, 1, 8, tzinfo=UTC),
        fetched_at=datetime(2026, 1, 10, 7, tzinfo=UTC),
        payload={"text": TABLE},
    )
    feed.store(Batch([item], item.fetched_at), "lemmy")
    assert {f.type for f in feed.facts("2026-01-11T00:00")} == {"road_delay", "vehicle_status"}
    assert "Rien de nouveau." in digest(feed, "2026-01-09T00:00", "2026-01-11T00:00")


def test_an_assignment_repeated_months_later_is_the_same_decision(pack):
    assert pack.date_tolerance("assigned", True) == timedelta(days=365)
    assert pack.date_tolerance("cryo_test", True) == timedelta(0)
    assert pack.date_tolerance("cryo_test", False) == timedelta(days=1)
    assert pack.date_tolerance("transport", True) == timedelta(days=1)


def test_the_model_may_report_a_partial_success(pack):
    outcome = pack.schema["properties"]["claims"]["items"]["properties"]["outcome"]
    [strings] = [b for b in outcome["anyOf"] if b["type"] == "string"]
    assert set(strings["enum"]) == {"success", "failure", "partial"}
    assert {"type": "null"} in outcome["anyOf"]
