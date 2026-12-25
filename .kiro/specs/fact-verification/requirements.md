# Requirements: verify facts live, then again after the fact

> **Status: decisions D1 to D8 validated by the maintainer on 2026-12-24, D9 on 2026-12-25.** The rest of this file is
> reviewed in the pull request that carries it.
> Derived from [ADR 0005](../../../docs/adr/0005-verify-live-and-after-the-fact.md) (accepted, not
> implemented). The ADR wins over this file: if they disagree, fix this file or revise the ADR first.
> The open questions of the first draft are answered in "Decisions" below.

## Scope

In scope: steps 2 to 4 of the ADR's "Order of work". Evidence read from the sources already
collected, the verdict computed live by code, and the verdict computed again after the fact.

Out of scope, each with its own later spec:

- the agent of step 5, Strands and AgentCore. This spec prepares it: it leaves the facts it cannot
  settle marked as doubtful;
- the track records of [ADR 0006](../../../docs/adr/0006-track-record-of-sources.md);
- any store of verdicts, Neptune Analytics, and any change to `bootstrap/` or `infra/`.

Prerequisites of the ADR that are now met: the first run on the live sources, and a first score of
the model extractor.

## Glossary

Terms follow `docs/glossary.md`: fact, reliability, verdict, evidence, publisher, raw item. This spec
adds two words, to be written in the glossary by task 9:

- **judge**: the code that settles one type of claim for one subject.
- **doubt**: a reason, found by a rule, to look at a fact again. A doubt is never a verdict.

## Requirements

### R1. A fact carries a verdict, separate from its reliability

**User story:** As a reader of the digest, I want to know whether independent evidence supports a
fact, so that "two observers saw it" and "the FAA confirms it" stay different statements.

1. WHEN a fact has a type for which the pack declares a judge, THE SYSTEM SHALL attach one verdict
   among `confirmed`, `contradicted`, `pending` and `unverifiable`.
2. WHEN a fact has a type without a judge, THE SYSTEM SHALL attach no verdict.
3. THE SYSTEM SHALL keep the verdict independent of the reliability: computing one never changes
   the other.
4. WHEN a verdict is `pending`, THE SYSTEM SHALL carry the day after which it becomes
   `unverifiable`. It SHALL become `unverifiable` only after a complete collection since that day.
5. WHEN a pack declares no judge, or does not define the methods of verification at all, THE SYSTEM
   SHALL produce the same facts, the same digest and the same JSON of facts as before this spec: the
   field `verification` is left out of a dump when it is empty.
6. WHILE a segment is waiting to be read again (postponed at the ceiling of calls, or failed), THE
   SYSTEM SHALL NOT take a collection as complete (D9). A runaway segment does not count: it is not
   tried again, and would block the verdicts for good.

### R2. Evidence is read from what is already collected

1. THE SYSTEM SHALL read evidence from stored raw items, through the same connectors and storage
   as the other sources. No connector is written only for evidence in this spec.
2. WHEN a document has left its source (an expired FAA flight restriction), THE SYSTEM SHALL still
   read its last stored content as evidence.
3. THE SYSTEM SHALL read the FAA flight restrictions and the FAA statements page as evidence.
4. THE SYSTEM SHALL collect the page of the city of Starbase, and read nothing from it yet.
5. THE SYSTEM SHALL build evidence from every revision of a document known at the evidence time, not
   from the latest revision only, and count an item that several revisions repeat once.
6. WHEN a statement is trimmed from a page in a later revision, THE SYSTEM SHALL still give its
   evidence at any evidence time on or after the revision that held it.

### R3. The verdict is computed from two dates

1. WHEN a verdict is computed, THE SYSTEM SHALL take the facts known at one time and the evidence
   known at another time.
2. WHEN no evidence time is given, THE SYSTEM SHALL use the time of the facts.
3. THE SYSTEM SHALL let the command line choose the evidence time, so that a past flight can be
   replayed.

### R4. Each type of claim has its own judge

1. THE SYSTEM SHALL let a pack declare one judge per claim type. The judge gives a deadline for each
   fact it is given, so that one type can have several deadlines (a launch that took place, a launch
   announced for a day).
2. WHEN the only publisher that could confirm a fact is already a publisher of that fact, THE
   SYSTEM SHALL NOT give `confirmed`.
3. THE SYSTEM SHALL implement, for Starship, the judges of the table in `design.md`: flight result,
   announced date and move.

### R5. Doubts are raised on every fact, without a model

1. THE SYSTEM SHALL run the pack's doubt rules on every event: continuity of places and order of
   events.
2. A doubt SHALL NOT change a verdict. A break in continuity never gives `contradicted`.
3. WHEN an announced date is missed, THE SYSTEM SHALL give `contradicted` only if a complete
   collection took place on or after that date, so that an outage on our side is not read as an
   error on theirs.

### R6. The code gives the verdict

1. A judge SHALL return a finding: a proposed verdict and the evidence it rests on. The engine
   decides.
2. THE SYSTEM SHALL reject a finding whose evidence is not among the evidence it was given.
3. THE SYSTEM SHALL reject a `confirmed` finding whose evidence comes from a publisher of the fact.
4. WHEN a judge fails, THE SYSTEM SHALL set the fact aside as `Quarantined`, leave it without a
   verdict, keep it in the facts, and go on (ADR 0007).
5. WHEN a doubt rule fails, THE SYSTEM SHALL set it aside as `Quarantined`, keep the verdict and the
   other doubts of the fact, and go on.
6. WHEN a finding is rejected, THE SYSTEM SHALL count it apart from the rejected extractions.

### R7. A verdict can always be revised, and a revision is shown

1. WHEN new evidence arrives or a deadline passes, THE SYSTEM SHALL compute another verdict at the
   next run, without any stored state.
2. WHEN a verdict becomes `contradicted`, THE SYSTEM SHALL show the fact under "Corrections" in the
   next digest, however old the fact is. This holds for an announced date
   whose day has passed, and for a fact whose sentence and reliability did not change.
3. WHEN a verdict becomes `confirmed`, THE SYSTEM SHALL show it on the line of the fact, if the fact
   is recent enough to be listed. This holds when
   the sentence and the reliability did not change.
4. THE SYSTEM SHALL NOT print `pending` or `unverifiable` on a line. It SHALL count the pending and
   the doubtful facts at the foot of the digest.

### R8. Quality is measured

1. THE SYSTEM SHALL measure the judges and the doubt rules on a set of injected errors: wrong
   vehicle, shifted date, impossible place.
2. THE SYSTEM SHALL count a wrong `contradicted` apart. The test set SHALL contain none.

### R9. Existing guarantees hold

1. THE SYSTEM SHALL keep the mechanism in `hune`, and the judges, deadlines, doubt rules and
   evidence readers in `hune-starship` (ADR 0004, ADR 0005 point 7).
2. `packages/hune` SHALL pass its tests without any subject package.
3. WHEN an evidence source fails, THE SYSTEM SHALL read the others, report it and exit with code 2
   (ADR 0007).
4. THE SYSTEM SHALL keep storage behind the `Files` interface (ADR 0008), and add no stored file.
5. No test SHALL call a live source or a model.

## Decisions

D1, D2, D4 and D5 answer the open questions of the first draft. The others were found while
completing it. D1 to D8 were validated by the maintainer on 2026-12-24, and D9, found after the switch
to the model extractor, on 2026-12-25. Task 1 records them in ADR 0005.

| # | Question | Proposed decision | Why |
|---|---|---|---|
| D1 | Where does the verdict live? | Computed with each view, never stored on its own. The archived digest keeps the verdicts it showed | A verdict is derived data, like a fact (ADR 0002). The archive already records what a reader was told (ADR 0007) |
| D2 | Where does it sit in the contracts? | A field of `Fact`, `verification`, empty when the type has no judge. The pipeline fills it after merging | A fact has no identifier to hang a separate list on. `compare` then sees a changed verdict as an update, with the previous one |
| D3 | Are "rules" and "judges" two mechanisms? | One judge per claim type, written in code. The rules of the ADR that only raise a suspicion become doubt rules, which never give a verdict | One way to settle, one way to suspect. The agent of step 5 will start from the doubts |
| D4 | Which city and SpaceX pages can be read? | City of Starbase: collect its page with the existing page connector, read nothing from it yet. SpaceX: no connector | The city page is plain text, with no year, no time zone and entries that contradict each other (read on 2026-12-21). No official SpaceX feed was found: SpaceX already reaches Hune as a publisher cited by the sources |
| D5 | How long is each deadline? | Flight result: 14 days. Move: 14 days. Announced date: one day after the date | The FAA statement on Flight 12 came 5 days after the flight. These are first values, to tune with real data |
| D6 | How does a verdict read in French? | `confirmé par <publishers>` next to the reliability label; `Contredit par <publishers>` under "Corrections"; nothing for the two others | R7. The exact strings are in `design.md` |
| D7 | Does the absence of an FAA statement confirm a success? | No. A success with no statement ends `unverifiable` | Silence is not evidence (ADR 0005, point 4) |
| D8 | Who judges a ground test or a catch? | Nobody, in this spec. They get no verdict | The ADR names SpaceX. But SpaceX reaches Hune as a publisher of the fact, which the reliability `officiel` already says, and point 6 of the ADR forbids a publisher of a fact to confirm it. The two points of the ADR cannot both hold: task 1 writes this in the ADR |
| D9 | Is a collection complete when the model has not read everything? | No. While a segment is postponed or failed, no collection counts as complete: a missed date stays `pending`, and so does a fact past its deadline. A runaway segment does not count | These two verdicts rest on an absence. The missing fact may be in a segment that was collected and not read. A wrong `contradicted` is the worst mistake (ADR 0005). A runaway is not tried again (ADR 0010), so one would block these verdicts until the ceiling is raised |

## Decisions to record in an ADR

D8 amends ADR 0005, and the amendment is its own job. D1 to D3 and the choices below have no ADR yet,
and `conventions.md` asks for one decision, one ADR. To write, in the ADR revision of task 1 or in a
new ADR that supersedes the two table rows of ADR 0005 (the owner chooses, see the pull request):

- D1: a verdict is computed with each view, never stored. Archives written with verdicts cannot be
  read by 0.6 (`extra="forbid"`): a rollback reads them as Markdown only.
- D2: `verification` is a field of `Fact`, left out of the JSON when empty.
- D3: a judge per claim type, deadline per fact, and doubt rules that never give a verdict. A judge
  is returned by the pack, never named in a pipeline file: it is not a fourth extension point of ADR
  0001, and nobody may add a `judge:` key. The trigger is ADR 0005, not a second subject.
- D9: "complete collection" in ADR 0005 also means that no segment waits to be read again.
- The three methods of verification are optional, so a pack of 0.6 keeps working.
- Evidence is read from every revision and from removed documents, which extends ADR 0002 ("only
  the latest version counts") for evidence and not for claims.
- Two additions to ADR 0005: a flight restriction of the Starbase confirms a planned day (table row
  3 names the actual date), and a move needs a publisher that did not report it.

## Not verified

- The FAA statements page was read once, as a summary. Its exact text layout must come from a
  stored revision (human step H2 in `tasks.md`).
- The flight-restriction format comes from a stored copy of the list. Real stored notices are
  needed for the same reason.
