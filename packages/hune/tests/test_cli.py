import json

import pytest

from hune.cli import main

PIPELINE = """
pack: "toy_pack:HarbourPack"
sources:
  - id: log
    use: hune.connectors.replay:ReplayConnector
    with: { folder: pages, format: "toy_pack:LogConnector" }
  {more}
extractor: { use: "hune.extractors.rules:RulesExtractor" }
renderer: { use: "hune.renderers.markdown:MarkdownRenderer" }
"""
BROKEN = """- id: absent
    use: hune.connectors.replay:ReplayConnector
    with: { folder: nowhere, format: "toy_pack:LogConnector" }"""


@pytest.fixture
def harbour(tmp_path, monkeypatch, capsys):
    """A harbour followed from the command line: harbour.page(...), then harbour.run(...)."""
    monkeypatch.setenv("HUNE_DATA_DIR", str(tmp_path / "data"))
    (tmp_path / "pages").mkdir()

    class Harbour:
        data = tmp_path / "data"
        file = tmp_path / "pipeline.yaml"

        def configure(self, more: str = "") -> None:
            self.file.write_text(PIPELINE.replace("{more}", more))

        def page(self, stamp: str, *lines: tuple[str, str, str]) -> None:
            body = [{"day": day, "text": text, "by": who.split()} for day, text, who in lines]
            (tmp_path / "pages" / f"{stamp}.json").write_text(
                json.dumps({"id": "p", "lines": body})
            )

        def run(self, command: str, *options: str) -> tuple[int, str, dict]:
            code = main([command, str(self.file), *options])
            out, err = capsys.readouterr()
            lines = [line for line in err.splitlines() if line.startswith("{")]
            return code, out, json.loads(lines[-1]) if lines else {"stderr": err}

    harbour = Harbour()
    harbour.configure()
    harbour.page("20260110T070000Z", ("2026-01-09", "Ferry arrives at north dock", "alice"))
    return harbour


def test_run_collects_writes_and_archives(harbour):
    code, text, summary = harbour.run("run", "--until", "2026-01-10T08:00")
    assert code == 0
    assert "- Ferry arrives at north dock [non recoupé]" in text
    assert summary["result"] == "complete"
    assert summary["sources"] == {"log": {"status": "ok", "seen": 1, "written": 1, "removed": 0}}
    assert (summary["documents"], summary["facts"], summary["changes"]) == (1, 1, 1)
    archive = harbour.data / "digests"
    assert (archive / "20260110T080000Z.md").read_text() == text.removesuffix("\n")
    view = json.loads((archive / "20260110T080000Z.json").read_text())
    assert (view["pack_version"], view["extractor_version"]) == ("1", "rules")


def test_the_next_digest_starts_where_the_last_one_stopped(harbour):
    harbour.run("run", "--until", "2026-01-10T08:00")
    harbour.page(
        "20260111T070000Z",
        ("2026-01-09", "Ferry arrives at north dock", "alice"),
        ("2026-01-10", "Tug sails", "bob"),
    )
    # The run of the 11th did not happen. The one of the 13th covers three days, not one.
    code, text, summary = harbour.run("run", "--until", "2026-01-13T08:00")
    assert code == 0
    assert summary["since"] == "2026-01-10T08:00:00+00:00"
    assert "entre le 10/01/2026 09:00 et le 13/01/2026 09:00" in text
    assert "Tug sails" in text
    assert "Ferry" not in text  # already told


def test_a_one_off_digest_is_not_archived(harbour):
    harbour.run("run", "--until", "2026-01-10T08:00")
    _, text, summary = harbour.run(
        "digest", "--since", "2026-01-01T00:00", "--until", "2026-01-20T00:00"
    )
    assert "Ferry arrives" in text
    assert "archived" not in summary
    assert len(list((harbour.data / "digests").glob("*.md"))) == 1
    _, _, summary = harbour.run("digest", "--until", "2026-01-11T08:00")
    assert summary["since"] == "2026-01-10T08:00:00+00:00"


def test_without_a_previous_digest_the_period_is_one_day(harbour):
    _, _, summary = harbour.run("run", "--until", "2026-01-10T08:00")
    assert summary["since"] == "2026-01-09T08:00:00+00:00"


def test_a_failed_source_gives_a_partial_result(harbour):
    harbour.configure(BROKEN)
    code, text, summary = harbour.run("run", "--until", "2026-01-10T08:00")
    assert code == 2
    assert summary["result"] == "partial"
    assert summary["sources"]["absent"]["status"] == "failed"
    assert "Source(s) non lue(s) : absent" in text
    assert "Ferry arrives" in text


def test_collect_then_digest_keeps_the_warning(harbour):
    harbour.configure(BROKEN)
    assert harbour.run("collect")[0] == 2
    code, text, _ = harbour.run("digest")
    assert code == 2
    assert "Source(s) non lue(s) : absent" in text


def test_something_set_aside_gives_a_partial_result(harbour):
    harbour.page("20260111T070000Z", ("2026-02-30", "Tug sails", "bob"))
    code, text, summary = harbour.run("run", "--until", "2026-01-12T00:00")
    assert code == 2
    assert "1 élément(s) illisible(s) mis de côté" in text
    assert summary["set_aside"][0]["where"] == "log: https://example.org/page"


@pytest.mark.parametrize(
    ("options", "message"),
    [
        (["--since", "2026-01-10T08:00", "--until", "2026-01-10T08:00"], "nothing to report"),
        (["--since", "2026-01-11T00:00", "--until", "2026-01-10T00:00"], "nothing to report"),
    ],
)
def test_an_empty_period_is_refused(harbour, options, message):
    code, text, summary = harbour.run("digest", *options)
    assert (code, text) == (1, "")
    assert message in summary["stderr"]


def test_a_wrong_pipeline_file_fails_with_one_line(harbour):
    harbour.file.write_text("pack: [")
    code, _, summary = harbour.run("run")
    assert code == 1
    assert summary["stderr"].startswith("error: ")
    assert "Traceback" not in summary["stderr"]


def test_an_unexpected_failure_is_a_failure(harbour, monkeypatch, caplog):
    monkeypatch.setattr("hune.core.pipeline.Pipeline.collect", lambda self: 1 / 0)
    code, text, _ = harbour.run("run")
    assert (code, text) == (1, "")
    assert "ZeroDivisionError" in caplog.text


def test_facts_and_out(harbour, tmp_path):
    harbour.run("collect")
    code, text, _ = harbour.run("facts", "--until", "2026-01-10T08:00")
    assert code == 0
    assert [f["entity"] for f in json.loads(text)["facts"]] == ["Ferry"]
    target = tmp_path / "out" / "digest.md"
    code, text, _ = harbour.run(
        "digest", "--since", "2026-01-09T00:00", "--until", "2026-01-11T00:00", "--out", str(target)
    )
    assert (code, text) == (0, "")
    assert "Ferry arrives" in target.read_text()


def test_eval_scores_the_extractor(harbour, tmp_path):
    golden = tmp_path / "golden.yaml"
    golden.write_text(
        "- date: 2026-01-09\n  text: Ferry arrives at north dock\n"
        "  expect: [{type: arrives, entity: Ferry, dock: north dock}]\n"
        "- date: 2026-01-09\n  text: Nothing moves\n  expect: [{type: sails, entity: Tug}]\n"
    )
    code = main(["eval", str(harbour.file), str(golden)])
    assert code == 0
