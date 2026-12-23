# Tasks: verify facts live, then again after the fact

> **Status: draft, to be validated by a maintainer.** Do not start before requirements and design are
> approved. Prerequisite from ADR 0005: the first run on the live APIs and the score of the Bedrock
> extractor.

- [ ] 1. Contracts and ports in `packages/hune`
  - [ ] 1.1 Add `Verdict` and `Verification` to `core/contracts.py`, with tests
  - [ ] 1.2 Add the `Judge` protocol and the pack hooks for judges and rules to `core/ports.py`
  - [ ] 1.3 Add the verification step (facts at T1, evidence at T2) to `core/pipeline.py`
  - [ ] 1.4 Test the mechanism with a judge and a rule in `tests/toy_pack.py`
  - _Requirements: R1, R3, R4.1, R6_

- [ ] 2. Evidence connectors in `packages/hune-starship`
  - [ ] 2.1 Read the FAA flight restrictions and statements connectors as evidence, with saved responses
  - [ ] 2.2 Add a connector for the city of Starbase, if a stable public source exists
  - [ ] 2.3 Add a connector for SpaceX, if a stable public source exists
  - [ ] 2.4 Add the evidence sources to `pipelines/live.yaml`, with polite `min_interval_seconds`
  - _Requirements: R2, R9.2_

- [ ] 3. Verdict live, with rules
  - [ ] 3.1 Rules: continuity of places, order of events, missed dates
  - [ ] 3.2 Judges: flight and catch, announced date, move, ground test
  - [ ] 3.3 Render a verdict only when it changes how a fact reads
  - [ ] 3.4 Error-injection set (wrong vehicle, shifted date, impossible place), count wrong `contradicted` apart
  - _Requirements: R1, R4, R5, R7.3, R8_

- [ ] 4. Verdict after the fact
  - [ ] 4.1 Recompute when evidence arrives or a deadline passes
  - [ ] 4.2 Show a changed verdict in the next digest as a change
  - [ ] 4.3 Replay a past flight by choosing the two times
  - _Requirements: R3, R7_

- [ ] 5. Documents
  - [ ] 5.1 Update `docs/glossary.md` (verdict and evidence are "Planned" today) and ADR 0005's status line
  - [ ] 5.2 Update the READMEs of both packages
  - _Requirements: R9.1_

- [ ] 6. Run `scripts/check.sh` and fix everything it reports
