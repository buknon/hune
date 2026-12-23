import json
from datetime import UTC, datetime

import httpx
import pytest

from hune.connectors.http import PoliteClient
from hune.core.contracts import Reliability
from hune.renderers.markdown import MarkdownRenderer
from hune_starship.connectors.starship_desk import StarshipDeskConnector

NOW = datetime(2026, 1, 10, 7, tzinfo=UTC)
NSF = {"by": "@NASASpaceflight", "url": "https://x.com/NASASpaceflight/status/1"}
VIX = {"by": "@VickiCocks15", "url": "https://x.com/VickiCocks15/status/2"}
CRYO = {"type": "test", "vehicle": "S99", "test": "cryo", "at": "masseys"}


def entry(effect, summary="Summary.", day="2026-01-09", confidence="confirmed", **fields):
    return {
        "id": "c-1",
        "date": day,
        "seq": 0,
        "summary": summary,
        "confidence": confidence,
        "sources": [NSF],
        "effect": effect,
        **fields,
    }


def move(vehicle, start, end, piece="vehicle"):
    pieces = [{"type": piece, "vehicle": vehicle}]
    return {"type": "move", "how": "roll", "pieces": pieces, "from": start, "to": end}


@pytest.fixture
def ledger(feed):
    """Store ledger entries in the pipeline, as fetched at NOW."""

    def store(*entries, at=NOW):
        feed.store(StarshipDeskConnector.parse("desk", {"claims": list(entries)}, at), "desk")
        return feed

    return store


def only_fact(feed):
    [fact] = feed.facts("2026-01-12T00:00")
    return fact


def test_connector_reads_one_file_and_skips_old_entries(root):
    page = json.loads(
        (root / "examples/december-2026/starship_desk/20261222T210000Z.json").read_text()
    )
    page["claims"].append(entry(CRYO, day="2020-01-01"))
    urls = []

    def handler(request):
        urls.append(str(request.url))
        return httpx.Response(200, json=page)

    client = PoliteClient("test", transport=httpx.MockTransport(handler))
    [batch] = StarshipDeskConnector("desk", client, max_age_days=365).fetch()
    items = batch.items
    assert batch.complete_since is not None  # the file is the full ledger
    assert urls == ["https://starshipdesk.com/data.json"]
    assert "2020-01-01" not in {i.payload["date"] for i in items}
    assert all(i.credit.label == "Starship Desk" for i in items)


def test_structured_effects_become_facts(ledger):
    feed = ledger(
        entry(move("S99", "mb2", "pad2"), id="c-1"),
        entry(move("S98", "sfc", "mb1", piece="slot"), id="c-2"),  # a section, not the vehicle
        entry({"type": "stack", "vehicle": "S98", "slot": "AX:4", "at": "mb2"}, id="c-3"),
    )
    fact = only_fact(feed)
    assert (fact.type, fact.entity) == ("transport", "ship:S99")
    assert fact.attributes == {"from_location": "megabay-2", "to_location": "pad-2"}


def test_two_static_fires_on_one_day_stay_apart(ledger):
    fire = {"type": "test", "vehicle": "S99", "test": "static-fire", "at": "masseys"}
    feed = ledger(
        entry(fire, "Ship 99 completed a single-engine static fire.", id="c-1"),
        entry(fire, "Ship 99 completed a six-engine static fire.", id="c-2"),
    )
    facts = feed.facts("2026-01-12T00:00")
    assert sorted(f.attributes["engines"] for f in facts) == [1, 6]


def test_outcome_names_the_vehicles_of_the_flight(ledger):
    feed = ledger(
        entry({"type": "assign", "flight": "F99", "vehicle": "S99", "role": "ship"}, id="c-1"),
        entry({"type": "assign", "flight": "F99", "vehicle": "B99", "role": "booster"}, id="c-2"),
        entry(
            {"type": "outcome", "flight": "F99", "boosterCatch": False, "shipCatch": True},
            id="c-3",
        ),
    )
    catches = [f for f in feed.facts("2026-01-12T00:00") if f.type == "catch"]
    assert [f.entity for f in catches] == ["ship:S99"]


def test_unconfirmed_entry_adds_no_weight(ledger):
    feed = ledger(entry(CRYO, confidence="unconfirmed", sources=[NSF, VIX]))
    fact = only_fact(feed)
    assert fact.reliability is Reliability.REPORTED  # two observers, but the ledger is not sure
    assert (fact.origins, len(fact.partial_origins)) == ((), 2)
    feed.comment(
        "2026-01-09:\n- S99 cryo test. ([NSF](https://x.com/NASASpaceflight/status/1))",
        "2026-01-10T08:00",
    )
    assert only_fact(feed).reliability is Reliability.REPORTED


def test_same_post_through_two_sources_counts_once(ledger):
    feed = ledger(entry(CRYO))
    feed.comment(
        "2026-01-09:\n- S99 cryo test. ([NSF 2](https://x.com/NASASpaceflight/status/1))",
        "2026-01-10T08:00",
    )
    fact = only_fact(feed)
    assert len(fact.claims) == 2
    assert fact.reliability is Reliability.REPORTED


def test_sources_may_disagree_by_one_day(ledger):
    feed = ledger(entry(CRYO, day="2026-01-09"))
    feed.comment("2026-01-08:\n- S99 cryo test.", "2026-01-10T08:00")
    assert len(only_fact(feed).claims) == 2


def test_one_source_with_two_dates_reports_two_events(ledger):
    feed = ledger(entry(CRYO, day="2026-01-08", id="c-1"), entry(CRYO, day="2026-01-09", id="c-2"))
    feed.comment("2026-01-09:\n- S99 cryo test.", "2026-01-10T08:00")
    facts = feed.facts("2026-01-12T00:00")
    assert [len(f.claims) for f in facts] == [1, 2]  # the comment joins the exact date


def test_precise_place_agrees_with_the_wider_one(ledger):
    feed = ledger(entry(move("S99", "pad2", "mb2")))
    feed.comment(
        "2026-01-09:\n- S99 moves from the launch site to the production site.", "2026-01-10T08:00"
    )
    assert only_fact(feed).attributes == {"from_location": "pad-2", "to_location": "megabay-2"}


def test_digest_credits_the_ledger(ledger):
    feed = ledger(entry(CRYO))
    view = feed.view("2026-01-10T00:00", "2026-01-11T00:00")
    text = MarkdownRenderer().render(view, feed.pipeline.pack)
    assert "via [Starship Desk](https://starshipdesk.com/v/S99/#c-1)" in text


def test_a_corrected_date_is_a_new_revision(ledger):
    feed = ledger(entry(CRYO, day="2026-01-08"))
    feed = ledger(entry(CRYO, day="2026-01-05"), at=datetime(2026, 1, 11, 7, tzinfo=UTC))
    assert only_fact(feed).when.at.day == 5


def test_an_entry_removed_from_the_ledger_retracts_its_fact(ledger):
    fire = {"type": "test", "vehicle": "S98", "test": "static-fire", "at": "masseys"}
    feed = ledger(entry(CRYO, id="c-1"), entry(fire, id="c-2"))
    assert len(feed.facts("2026-01-10T08:00")) == 2
    ledger(entry(CRYO, id="c-1"), at=datetime(2026, 1, 11, 7, tzinfo=UTC))
    assert [f.type for f in feed.facts("2026-01-12T00:00")] == ["cryo_test"]
    text = MarkdownRenderer().render(
        feed.view("2026-01-10T08:00", "2026-01-12T00:00"), feed.pipeline.pack
    )
    assert "Retiré par la source : **09/01** S98 : allumage statique" in text


@pytest.mark.parametrize(
    "effect",
    [
        {"type": "move", "how": "roll", "from": "mb2", "to": "pad2"},  # no "pieces"
        {"type": "assign", "flight": "TBD", "vehicle": "S99", "role": "ship"},
        {"type": "test", "vehicle": "S99"},  # no "test"
    ],
)
def test_a_malformed_entry_is_set_aside_without_stopping_the_rest(ledger, effect):
    feed = ledger(entry(CRYO, id="c-1"), entry(effect, id="c-2"))
    assert [f.type for f in feed.facts("2026-01-12T00:00")] == ["cryo_test"]
    assert len(feed.pipeline.quarantined) == 1
