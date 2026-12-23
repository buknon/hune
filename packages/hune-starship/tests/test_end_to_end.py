import json

import httpx
import pytest

from hune.cli import main
from hune.config import ConfigError, build
from hune.connectors.http import PoliteClient
from hune_starship.connectors.launch_library import LaunchLibraryConnector


def test_launch_library_reads_the_coming_launches_and_the_last_flown_ones(root):
    page = json.loads((root / "examples/december-2026/ll2/20261222T210000Z.json").read_text())
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json=page)

    client = PoliteClient("test", transport=httpx.MockTransport(handler), min_interval_seconds=0)
    batches = list(LaunchLibraryConnector("ll2", client, "starship").fetch())
    assert [len(batch.items) for batch in batches] == [3, 3]
    assert [c.url.path.rsplit("/", 2)[1] for c in calls] == ["upcoming", "previous"]
    assert calls[1].url.params["limit"] == "3"


@pytest.mark.parametrize("name", ["live.yaml", "live-bedrock.yaml"])
def test_live_pipeline_files_are_valid(root, tmp_path, name):
    pytest.importorskip("boto3")
    env = {
        "HUNE_CONTACT": "me@example.org",
        "HUNE_DATA_DIR": str(tmp_path),
        "AWS_ACCESS_KEY_ID": "x",
    }
    pipeline, _ = build(root / "pipelines" / name, env=env)
    assert [c.source_id for c in pipeline.connectors] == [
        "lemmy-starship",
        "ll2-starship",
        "starship-desk",
        "faa-tfr",
        "faa-statements",
    ]
    assert pipeline.extractor.costly == (name == "live-bedrock.yaml")


def test_the_two_live_pipelines_only_differ_by_their_extractor(root):
    import yaml

    plain, model = (
        yaml.safe_load((root / "pipelines" / name).read_text())
        for name in ("live.yaml", "live-bedrock.yaml")
    )
    assert model.pop("extractor")["with"]["max_calls"] > 0
    plain.pop("extractor")
    assert plain == model


def test_live_pipeline_refuses_to_call_anonymously(root, tmp_path):
    with pytest.raises(ConfigError, match="HUNE_CONTACT"):
        build(root / "pipelines/live.yaml", env={"HUNE_DATA_DIR": str(tmp_path)})


def test_example_end_to_end(root, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HUNE_DATA_DIR", str(tmp_path))
    monkeypatch.chdir(tmp_path)  # the example runs from anywhere
    file = str(root / "pipelines/example.yaml")
    period = ["--since", "2026-12-20T08:00", "--until", "2026-12-22T21:05"]
    assert main(["run", file, *period]) == 0
    text = capsys.readouterr().out
    assert text == (root / "examples/december-2026/digest.md").read_text() + "\n"
    assert "S47" not in text  # a part of S47 moved, not S47
    assert "S42" not in text  # an engine "flown on S42" is not S42
    assert "Highway" not in text  # road notices are kept as hints, not shown
    assert main(["digest", file, *period]) == 0
    assert capsys.readouterr().out == text  # same data, same digest


def notice(number, kind, state, description, created, facility="ZHU"):
    fields = ("notam_id", "type", "facility", "state", "description", "creation_date")
    return dict(zip(fields, (number, kind, facility, state, description, created), strict=True))


NOTICES = [
    notice("6/9827", "HAZARDS", "TX", "BROWNSVILLE, TX, May 12, 2026 through May 15", "05/12/2026"),
    notice("6/0284", "SPACE OPERATIONS", "FL", "Cape Canaveral, FL, May 17, 2026", "05/13/2026"),
    notice("6/1111", "VIP", "DC", "Washington, DC, Monday, May 18, 2026 Local", "05/14/2026"),
    notice("6/2222", "SECURITY", "TX", "Houston, TX, until further notice", "01/02/2026"),
]


def test_faa_keeps_the_notices_near_the_launch_sites_and_sees_them_expire(feed):
    from datetime import UTC, datetime

    from hune_starship.connectors.faa_tfr import FaaTfrConnector

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=NOTICES)

    client = PoliteClient("test", transport=httpx.MockTransport(handler))
    connector = FaaTfrConnector("faa", client, ["TX", "FL"], ["HAZARDS", "SPACE OPERATIONS"])
    [batch] = connector.fetch()
    assert [i.item_id for i in batch.items] == ["6/9827", "6/0284"]
    assert batch.answered == 4
    assert batch.items[0].published_at == datetime(2026, 5, 12, tzinfo=UTC)
    assert batch.items[0].payload["description"].startswith("BROWNSVILLE, TX")
    store = feed.pipeline.raw_store
    assert store.add("faa", batch) == (4, 2, 0)
    # Two days later the Brownsville notice has expired: it left the list.
    later = FaaTfrConnector.parse(
        "faa", NOTICES[1:], datetime(2026, 5, 16, tzinfo=UTC), ["TX", "FL"], ["HAZARDS"]
    )
    assert store.add("faa", later).removed == 2  # one expired, one no longer of a kept type
    # The notices are evidence for later: they are stored, and say nothing in a digest yet.
    assert feed.facts("2026-06-01T00:00") == []
    assert feed.pipeline.quarantined == {}
