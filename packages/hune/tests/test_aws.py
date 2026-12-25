"""Storage in S3 and the Lambda entry point, against a bucket and a topic kept in memory."""

import io
import json

import pytest

from hune.aws import S3Files, handler
from hune.config import build
from hune.core.files import LocalFiles
from hune.core.pipeline import Pipeline
from hune.core.ports import Batch
from hune.extractors.rules import RulesExtractor

PIPELINE = """
pack: "toy_pack:HarbourPack"
sources:
  - id: log
    use: hune.connectors.replay:ReplayConnector
    with: {{ folder: {folder}, format: "toy_pack:LogConnector" }}
extractor: {{ use: "hune.extractors.rules:RulesExtractor" }}
renderer: {{ use: "hune.renderers.markdown:MarkdownRenderer" }}
"""


class Bucket:
    """The four S3 calls Hune makes."""

    class exceptions:
        class NoSuchKey(Exception):
            pass

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.calls: list[str] = []

    def get_paginator(self, name):
        assert name == "list_objects_v2"
        bucket = self

        class Pages:
            def paginate(self, Bucket, Prefix):
                bucket.calls.append("list")
                keys = sorted(k for k in bucket.objects if k.startswith(Prefix))
                # Two pages, to check that all of them are read.
                half = len(keys) // 2
                return [
                    {"Contents": [{"Key": k} for k in keys[:half]]} if half else {},
                    {"Contents": [{"Key": k} for k in keys[half:]]},
                ]

        return Pages()

    def get_object(self, Bucket, Key):
        self.calls.append("get")
        if Key not in self.objects:
            raise self.exceptions.NoSuchKey(Key)
        return {"Body": io.BytesIO(self.objects[Key])}

    def put_object(self, Bucket, Key, Body, ContentType):
        self.calls.append("put")
        self.objects[Key] = Body


class Topic:
    def __init__(self) -> None:
        self.messages: list[dict] = []

    def publish(self, **message) -> None:
        self.messages.append(message)


@pytest.fixture(params=["folder", "bucket"])
def files(request, tmp_path):
    if request.param == "folder":
        return LocalFiles(tmp_path)
    return S3Files("bucket", "harbour/", client=Bucket())


def test_both_stores_behave_the_same(files):
    assert files.read("raw/a/1.json") is None
    assert files.keys("raw/") == []
    files.write("raw/b/2.json", "two")
    files.write("raw/a/1.json", "un é")
    files.write("runs/3.json", "three")
    assert files.keys("raw/") == ["raw/a/1.json", "raw/b/2.json"]
    assert files.read("raw/a/1.json") == "un é"
    assert files.read_many(["raw/a/1.json", "raw/zzz.json"]) == {"raw/a/1.json": "un é"}
    files.write("raw/a/1.json", "replaced")
    assert files.read("raw/a/1.json") == "replaced"
    assert files.describe("raw/a/1.json").endswith("raw/a/1.json")


def test_s3_address_and_prefix():
    bucket = Bucket()
    files = S3Files.at("s3://my-bucket/harbour", client=bucket)
    files.write("runs/1.json", "{}")
    assert list(bucket.objects) == ["harbour/runs/1.json"]
    assert files.describe("runs/1.json") == "s3://my-bucket/harbour/runs/1.json"
    assert S3Files.at("s3://my-bucket", client=bucket).describe("x") == "s3://my-bucket/x"
    with pytest.raises(ValueError, match="not an S3 address"):
        S3Files.at("s3://", client=bucket)


def test_a_run_reads_the_bucket_in_one_pass(log, pack, at):
    """Each stored revision is read once per run, however many times the facts are computed."""
    bucket = Bucket()

    def new_run() -> Pipeline:
        return Pipeline(pack, [], RulesExtractor(), S3Files("b", client=bucket))

    store = new_run().raw_store
    for n in range(5):
        item = log.item(
            [("2026-01-09", f"Boat{n} sails", "alice")], "2026-01-10T07:00", item_id=f"page{n}"
        )
        store.add("log", Batch([item], item.fetched_at))
    pipeline = new_run()
    bucket.calls.clear()
    for _ in range(2):
        view = pipeline.view(at("2026-01-10T00:00"), at("2026-01-12T00:00"))
    assert len(view.changes) == 5
    assert bucket.calls.count("get") == 5
    assert bucket.calls.count("list") == 5  # raw/ once, runs/ and digests/ for each view


@pytest.fixture
def function(tmp_path, monkeypatch):
    """What the Lambda function finds: its code folder and its environment."""
    pages = tmp_path / "pages"
    pages.mkdir()
    line = {"day": "2026-01-09", "text": "Ferry arrives at north dock", "by": ["alice"]}
    (pages / "20260110T070000Z.json").write_text(json.dumps({"id": "p", "lines": [line]}))
    (tmp_path / "pipeline.yaml").write_text(PIPELINE.format(folder="pages"))
    monkeypatch.setenv("LAMBDA_TASK_ROOT", str(tmp_path))
    monkeypatch.setenv("HUNE_PIPELINE", "pipeline.yaml")
    monkeypatch.setenv("HUNE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("HUNE_TOPIC_ARN", "arn:aws:sns:us-east-1:123456789012:hune")
    return tmp_path


def test_the_function_runs_archives_and_sends_the_digest(function, capsys):
    topic = Topic()
    summary = handler({}, None, sns=topic)
    assert summary["result"] == "complete"
    assert json.loads(capsys.readouterr().out)["sources"]["log"]["written"] == 1
    [message] = topic.messages
    assert message["TopicArn"].endswith(":hune")
    assert message["Subject"].startswith("Hune harbour 20") and message["Subject"].endswith(
        "complet"
    )
    assert message["Message"].startswith("# Digest Harbour")
    assert len(list((function / "data" / "digests").glob("*.md"))) == 1


def test_a_partial_run_is_sent_and_says_so(function):
    (function / "pipeline.yaml").write_text(PIPELINE.format(folder="nowhere"))
    topic = Topic()
    assert handler({}, None, sns=topic)["result"] == "partial"
    assert topic.messages[0]["Subject"].endswith("partiel")
    assert "Source(s) non lue(s) : log" in topic.messages[0]["Message"]


def test_a_failed_run_puts_the_function_in_error(function):
    (function / "pipeline.yaml").write_text("pack: [")
    topic = Topic()
    with pytest.raises(ValueError, match="not a valid pipeline file"):
        handler({}, None, sns=topic)
    assert topic.messages == []


def test_without_a_topic_nothing_is_sent(function, monkeypatch):
    monkeypatch.delenv("HUNE_TOPIC_ARN")
    assert handler({}, None, sns=None)["result"] == "complete"


def test_a_long_digest_fits_in_a_message(function, monkeypatch):
    monkeypatch.setattr("hune.aws.SNS_LIMIT", 40)
    topic = Topic()
    handler({}, None, sns=topic)
    assert len(topic.messages[0]["Message"].encode()) <= 40


def test_the_data_address_chooses_the_store(function, monkeypatch):
    monkeypatch.setattr("hune.aws.S3Files.at", classmethod(lambda cls, address: ("s3", address)))
    pipeline, _ = build(function / "pipeline.yaml", env={"HUNE_DATA_DIR": "s3://bucket/harbour"})
    assert pipeline.files == ("s3", "s3://bucket/harbour")
