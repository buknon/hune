from hune.evaluation import evaluate
from hune.extractors.rules import RulesExtractor

GOLDEN = """
- date: 2026-01-10
  text: Ferry arrives at north dock
  expect:
    - {type: arrives, entity: Ferry, dock: north dock}
- date: 2026-01-10
  text: Tug arrives at north dock
  expect:
    - {type: arrives, entity: Tug}
- date: 2026-01-10
  text: Barge arrives at north dock
  expect:
    - {type: arrives, entity: Barge, dock: south dock}
- date: 2026-01-10
  text: Yacht sails from east dock
  expect:
    - {type: arrives, entity: Yacht}
"""


def test_superset_tolerates_extra_attributes_and_strict_does_not(pack, tmp_path):
    golden = tmp_path / "golden.yaml"
    golden.write_text(GOLDEN, encoding="utf-8")
    score = evaluate(RulesExtractor(), pack, golden)
    # Strict: only the ferry matches exactly.
    assert (score.found, len(score.wrong), len(score.missed)) == (1, 3, 3)
    # Superset: the tug also matches (an extra dock). The barge has the wrong dock and the yacht
    # the wrong type, so both stay wrong.
    assert (score.superset_right, score.superset_wrong) == (2, 2)
    assert (score.superset_found, score.superset_missed) == (2, 2)
    report = score.report()
    assert "precision 25% (1 right, 3 wrong)" in report
    assert "superset precision 50% (2 right, 2 wrong)" in report
    assert "superset recall    50% (2 found, 2 missed)" in report


def test_a_runaway_case_is_counted_and_its_facts_are_missed(pack, tmp_path):
    from hune.core.ports import Runaway

    class Cut:
        version = "cut-1"
        costly = True

        def extract(self, segment, pack):
            raise Runaway(4000)

    golden = tmp_path / "golden.yaml"
    golden.write_text(GOLDEN, encoding="utf-8")
    score = evaluate(Cut(), pack, golden)
    assert (score.segments, score.runaway, score.found, len(score.missed)) == (4, 4, 0, 4)
    assert "runaway   4 (cut at the ceiling" in score.report()
