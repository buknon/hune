# Tasks: verify facts live, then again after the fact

> **Status: draft of 2026-12-24.** Decisions D1 to D8 of `requirements.md` were validated by the
> maintainer on that day, and D9 on 2026-12-25. Start when the maintainer says so in the pull request that carries it.

## How to work through this list

- The whole lot is one pull request, on the branch `feature/fact-verification`. It is opened as a
  draft with this spec alone, and the code is added to it.
- One numbered task is one commit on that branch, in order. Do not start a task before the previous
  one is committed with its tests passing.
- Each task is done when its listed tests exist and pass, and `scripts/check.sh` passes.
- The pull request is merged once, when task 9 is done. A merge to `main` is a deployment (ADR 0009):
  `main` must never hold half of this lot.
- Until task 6, the Starship pack declares no judge. `examples/december-2026/digest.md` must stay
  byte for byte the same through tasks 1 to 5, and `test_example_end_to_end` is the guard. It keeps
  each commit readable on its own.
- Keep the description of the pull request up to date: the tasks done, and what could not be checked.
  Mark it ready for review after task 9, and not before.
- If a task needs a decision that this spec does not give, stop and ask. Do not choose.
- The merge is a deployment, and the first scheduled run after it is the first production run of the
  verdicts, with one more source and the evidence built at each run. No memory or timeout figure is
  known for the Lambda: task 8 measures the run time of the example and writes it in the pull
  request.
- Nothing here touches `bootstrap/` or `infra/`. If you think a task needs it, stop and ask.

## Before the first task: steps for a person

- [x] H1. Validate decisions D1 to D8 in `requirements.md`. Done on 2026-12-24.
- [ ] H2. Copy real FAA documents from the data bucket to
  `packages/hune-starship/examples/evidence/`: at least three stored `faa-tfr` raw items, one of
  them naming Brownsville, and one stored revision of `faa-statements` that holds a statement about
  a Starship flight. The agent has no access to AWS and must not fetch these pages itself. If the
  bucket holds no such statement yet, say so: task 5 then uses the Flight 12 statement of
  27 May 2026, copied by hand from the FAA page with its date.
- [ ] H3. Have the checks run on pull requests, or else put in the description of the pull request
  the output of `scripts/check.sh` and of a run of the example pipeline on the final commit, before
  task 9 is marked done. CodeBuild runs on a push to `main` only (ADR 0009): a red check there stops
  the deploy but leaves `main` red.

**H2 blocks tasks 5 to 8.** The agent may not mark any of them done without the real documents.
What can go on without them, with the toy pack and hand-built `Evidence` objects:

- task 5.2 (the source `starbase-city`) needs no document;
- the code of 5.1 and its tests on small synthetic documents may be written, and the real-document
  tests listed in 5 stay open;
- the judges of 6.1 may be tested on `Evidence` objects built by hand, with the real-document
  scenario tests left open;
- 7 and 8 wait: they rest on real documents (7.2 and 8.1 could only be invented).

If the bucket holds no `faa-tfr` raw item that names Brownsville, task 5 does not invent one: the
tests of the flight restriction stay open and the agent reports it in the pull request.

## Tasks

- [ ] 1. Record the decisions in ADR 0005
  - [ ] 1.1 Add `Revised on <date>` to the status line of `docs/adr/0005-...md`, and a section
    "Revision" that states D1 to D9 in the ADR's own style (see the `writing-adr` steering file),
    and the list "Decisions to record in an ADR" of `requirements.md`. The owner may prefer a new
    ADR that supersedes the two rows of ADR 0005, and says so in the pull request
  - [ ] 1.2 In that section, say that the table row "ground test: SpaceX" and point 6 cannot both
    hold, and that ground tests and catches get no judge for now (D8)
  - [ ] 1.3 `docs/glossary.md`: add judge, evidence and doubt in the same commit as the ADR, with
    the wording of `design.md` (evidence is any statement read by the pack, independence is judged
    later). Verdict and evidence stay "Planned" until task 9
  - Done when: `git diff --name-only origin/main...HEAD` lists no file outside `docs/` and
    `.kiro/specs/fact-verification/`; `grep -c "Revised on" docs/adr/0005-verify-live-and-after-the-fact.md`
    prints a number above zero; `grep -n "doubt" docs/glossary.md` finds an entry
  - _Requirements: all, through the decisions_

- [ ] 2. Contracts and ports in `packages/hune`
  - [ ] 2.1 Add `Verdict`, `Evidence` and `Verification` to `core/contracts.py`, and
    `verification: Verification | None = None` to `Fact`
  - [ ] 2.2 Add `Finding`, `Context`, the `Judge` protocol (with `deadline(fact)`) and the `Verifying`
    protocol (`evidence`, `judges`, `doubts`) to `core/ports.py`. `DomainPack` does not change.
    Add `verification_of(pack)` to `core/verify.py`: it reads each method with `getattr` and gives
    an empty one for a missing method. Leave `verification` out of the JSON dump of a fact when
    it is `None`, and write in the pull request who reads the JSON archives (`journal.py`, `cli.py`,
    `aws.py`, `evaluation.py`)
  - [ ] 2.3 Define nothing in `StarshipPack` yet: it relies on the empty defaults. In
    `tests/toy_pack.py`, implement one evidence reader, one judge and one doubt rule (a harbour office
    notice confirms that a boat arrived), and add a second toy pack without the three methods (the
    0.6 shape)
  - [ ] 2.4 Set both packages and the root `pyproject.toml` (line 4) to version 0.7.0, and the
    dependency of `hune-starship` to `hune>=0.7,<0.8`
  - Tests: `test_a_fact_has_no_verdict_by_default`,
    `test_a_pack_without_the_three_methods_gives_the_same_facts_and_digest` (the second toy pack),
    `test_the_json_of_a_fact_without_verdict_is_unchanged` (R1.5: no `verification` key),
    and every existing test unchanged
  - _Requirements: R1.2, R1.5, R4.1, R9.1, R9.2_

- [ ] 3. The verification step
  - [ ] 3.1 Write `core/verify.py` as the pure function of `design.md`, steps 1 to 6
  - [ ] 3.2 Wire it in `Pipeline.facts(moment, evidence_at=None)` and `Pipeline.view`; read evidence
    from every revision of each document known at the evidence time, removed documents included,
    deduplicated as in `design.md`
  - [ ] 3.3 Add `Journal.collections(until)` and `FactView.to_retry`, and build
    `Context.collected_since` from them (D9). It needs `main` at #16 or later in this branch
  - [ ] 3.4 Add `Pipeline.rejected_findings`, counted for the `until` facts only, and a line in the
    run report
  - Tests, all on the toy pack, in a new `tests/test_verify.py`:
    `test_evidence_from_another_publisher_confirms`,
    `test_a_publisher_of_the_fact_cannot_confirm_it`,
    `test_a_finding_on_unknown_evidence_is_rejected`,
    `test_without_a_finding_the_fact_is_pending_then_unverifiable`,
    `test_a_judge_that_fails_is_set_aside_and_the_run_goes_on` (the fact stays in the facts),
    `test_a_doubt_rule_that_fails_is_set_aside_and_the_run_goes_on` (verdict and other doubts kept),
    `test_one_claim_type_can_have_two_deadlines` (a judge returning 14 days then 1 day by fact),
    `test_unverifiable_needs_a_complete_collection_after_the_deadline`,
    `test_collected_since_ignores_a_collection_with_a_failed_source`,
    `test_a_postponed_or_failed_segment_holds_back_a_verdict_that_rests_on_an_absence`,
    `test_a_runaway_segment_does_not_hold_back_a_verdict`,
    `test_a_verdict_found_in_evidence_does_not_wait_for_unread_segments`,
    `test_a_verdict_held_back_is_announced_by_the_first_run_that_reads_everything`,
    `test_a_rejected_finding_is_counted_once_and_apart_from_the_rejected_extractions`,
    `test_evidence_of_a_removed_document_still_counts`,
    `test_evidence_of_an_older_revision_still_counts` (a statement trimmed from a later revision
    still gives its evidence),
    `test_a_statement_repeated_by_several_revisions_counts_once`,
    `test_an_evidence_source_that_fails_is_reported_and_the_others_are_read` (R9.3, exit code 2),
    `test_a_doubt_never_changes_a_verdict`,
    `test_the_verdict_follows_the_evidence_time`
  - _Requirements: R1.1, R1.3, R1.4, R1.6, R4.1, R6.5, R6.6, R2.1, R2.2, R2.5, R2.6, R3.1, R3.2, R5.2, R6, R9.4_

- [ ] 4. Changes, command line and digest
  - [ ] 4.1 `reconcile.compare`: a changed verdict is an update; a changed doubt or deadline is not
  - [ ] 4.2 `--evidence-until` on `facts`, `digest` and `run`; a digest asked with it is not archived
  - [ ] 4.3 `renderers/markdown.py`: the strings of the "Digest" table in `design.md`, and the two
    counters in `FactView`. Change the two guards of `render`, as "Two guards of `render`" in
    `design.md` says: the skip of a non-occurred event whose day has passed (line 50 on `main`) does
    not apply to a `contradicted` verdict; the skip of an unchanged sentence and reliability (lines
    61-62) does not apply when the verdict changed to `confirmed` or `contradicted`; and a
    `contradicted` branch is placed before the "Auparavant" branch
  - Tests: `test_a_new_confirmation_shows_on_the_line`,
    `test_a_contradiction_is_a_correction_however_old_the_fact`,
    `test_pending_and_unverifiable_are_not_printed`,
    `test_the_foot_counts_pending_and_doubtful_facts`,
    `test_a_missed_announced_day_is_a_correction` (planned event, day in the past, verdict becomes
    `contradicted`),
    `test_a_verdict_alone_changing_is_shown` (an occurred event with the same sentence and
    reliability, verdict becomes `confirmed`, then another with `contradicted`),
    `test_a_plan_with_a_past_day_and_no_contradiction_is_still_skipped`,
    `test_a_fact_whose_text_and_verdict_changed_is_shown_once`,
    `test_a_past_event_is_replayed_with_two_times` (command line)
  - _Requirements: R3.3, R7_

- [ ] 5. Starship evidence readers
  - [ ] 5.1 Write `hune_starship/evidence.py`: flight restrictions and FAA mishap statements, as in
    `design.md`. A document that cannot be read gives no evidence, and never a guess
  - [ ] 5.2 Add the source `starbase-city` to `pipelines/live.yaml` and `live-bedrock.yaml`, with
    `min_interval_seconds: 5`. The two files must still differ by their extractor only
  - Tests, on the documents of H2: `test_a_restriction_gives_its_days_and_its_site`,
    `test_a_restriction_without_readable_days_gives_nothing`,
    `test_a_statement_names_its_flight_and_its_date`,
    `test_a_page_without_starship_gives_nothing`
  - Done when: `StarshipPack.evidence` returns evidence, `judges()` is still empty, and the example
    digest is unchanged
  - _Requirements: R2.3, R2.4, R9.3_

- [ ] 6. Starship judges and doubt rules
  - [ ] 6.1 Write `hune_starship/judges.py`: the three judges and the two doubt rules of `design.md`
  - [ ] 6.2 Return them from `StarshipPack.judges()` and `StarshipPack.doubts()`
  - Tests: `test_a_success_is_contradicted_by_a_mishap_statement`,
    `test_a_failure_is_confirmed_by_a_mishap_statement`,
    `test_a_success_without_statement_ends_unverifiable`,
    `test_a_restriction_confirms_the_announced_day`,
    `test_a_florida_restriction_never_confirms_a_starship_plan`,
    `test_the_launch_judge_gives_14_days_to_a_flight_and_1_day_to_a_plan`,
    `test_a_liftoff_on_another_day_contradicts_the_announced_day`,
    `test_a_missed_day_needs_a_complete_collection`,
    `test_a_move_is_confirmed_by_another_publisher_at_the_destination`,
    `test_a_move_seen_by_its_own_publishers_only_stays_pending`,
    `test_a_break_in_continuity_is_a_doubt_not_a_contradiction`
  - This task changes the digest: regenerate `examples/december-2026/digest.md`, and list in the
    description of the pull request each line that changed, with the reason
  - _Requirements: R4, R5_

- [ ] 7. Replay, live then after the fact
  - [ ] 7.1 Add evidence files to `examples/december-2026/` so that Flight 16 has a flight
    restriction, and extend `pipelines/example.yaml`
  - [ ] 7.2 Add `examples/after-the-fact/`: a flight reported as a success, then an FAA mishap
    statement five days later, with the two expected digests
  - Tests: `test_example_end_to_end` with the new digest, and
    `test_a_flight_is_requalified_by_the_faa_after_the_fact`: the first digest shows the success, the
    second shows it under "Corrections" as `Contredit par`
  - _Requirements: R3, R7_

- [ ] 8. Measure with injected errors
  - [ ] 8.1 Write `evaluation/injected.yaml`: at least 15 facts of the example, each altered once
    (wrong vehicle, date shifted by 2 to 10 days, impossible place), with the kind of alteration
  - [ ] 8.2 A test that asserts zero wrong `contradicted`, on the altered and the unaltered facts, and
    asserts that at least 10 of the altered facts raise a doubt or a verdict (so that the test
    cannot pass by measuring nothing), and prints the count. `injected.yaml` names the evidence
    files that the altered facts rest on
  - [ ] 8.3 Write the measured numbers in `packages/hune-starship/README.md`, with their date, and the run time of the example pipeline
  - _Requirements: R8_

- [ ] 9. Documents
  - [ ] 9.1 `docs/glossary.md`: verdict and evidence are no longer "Planned" (judge and doubt were
    added by task 1)
  - [ ] 9.2 READMEs of both packages: the verdict, `--evidence-until`, the new source
  - [ ] 9.3 ADR 0005: status line, with what is implemented and what is not (the agent)
  - [ ] 9.4 `docs/kiro-workflow.md`: this spec is done; the next one is the agent
  - [ ] 9.5 `.kiro/skills/add-subject/SKILL.md` (line 15): the pin `hune>=0.6,<0.7` becomes
    `hune>=0.7,<0.8`, and the skill says that the three methods of verification are optional
  - [ ] 9.6 The diagram of the architecture, where it lives in the repository: an arrow from the raw
    store to verification, and "six of the seven steps". Only if the file is in the repository
  - Done when: `grep -n "Planned" docs/glossary.md` finds neither verdict nor evidence;
    `grep -rn "hune>=0.6" .kiro packages README.md` prints nothing; `scripts/check.sh` passes; H3 is
    done
  - _Requirements: R9.1_
