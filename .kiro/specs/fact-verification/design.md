# Design: verify facts live, then again after the fact

> **Status: draft of 2026-12-24, reviewed in the pull request that carries it.** Follows
> [ADR 0005](../../../docs/adr/0005-verify-live-and-after-the-fact.md) and the decisions D1 to D8 of
> `requirements.md`. Names marked *new* do not exist in the code yet. The others were read in the
> repository at commit `b373dbc`.

## Overview

```
raw items (immutable) --read--> claims --reconcile--> facts ----+
       |                                                         +--> verify --> facts with a verdict
       +--------evidence readers of the pack--> evidence --------+        (facts at T1, evidence at T2)
```

Verification is a pure step between merging and the view. It writes nothing: a later run, with
more evidence, simply computes another verdict (D1).

## Contracts, in `hune.core.contracts` (*new*)

```python
class Verdict(StrEnum):
    CONFIRMED = "confirmed"
    CONTRADICTED = "contradicted"
    PENDING = "pending"
    UNVERIFIABLE = "unverifiable"


class Evidence(Frozen):
    """One statement of one document, read by the pack as evidence."""

    kind: str  # the pack's word: "flight_restriction", "mishap_statement"
    publisher: Origin
    entity: str | None = None  # what it is about, in the pack's entity format, when it says
    start: date  # the days it bears on
    end: date
    quote: str  # copied from the document
    url: str
    source_id: str
    item_id: str
    revision: str


class Verification(Frozen):
    verdict: Verdict
    judge: str  # the name of the judge that decided, for audit
    by: tuple[Origin, ...] = ()  # publishers of the evidence that decided
    links: tuple[Link, ...] = ()  # where to read it
    deadline: date | None = None  # only when pending
    doubts: tuple[str, ...] = ()  # names of the doubt rules that fired
```

`Fact` gets `verification: Verification | None = None` (D2). `reconcile` never sets it.

## Ports, in `hune.core.ports` (*new*)

```python
class Finding(Frozen):
    """What a judge proposes. The engine checks it and decides (R6)."""

    verdict: Literal["confirmed", "contradicted"]
    evidence: tuple[Evidence, ...] = ()  # documents it rests on
    facts: tuple[Fact, ...] = ()  # or other facts it rests on


@dataclass(frozen=True)
class Context:
    today: date  # the local day of the evidence time, in the pack's time zone
    collected_since: Callable[[date], bool]  # a complete collection took place on or after that day


class Judge(Protocol):
    name: str
    deadline: timedelta

    def judge(
        self, fact: Fact, facts: Sequence[Fact], evidence: Sequence[Evidence], context: Context
    ) -> Finding | None: ...
```

`DomainPack` gets three methods. A pack with nothing to verify returns empty values, and its facts and
digest do not change (R1.5).

| Method | Returns | Role |
|---|---|---|
| `evidence(raw)` | `list[Evidence]` | what a stored document says as evidence. Empty for most documents |
| `judges()` | `Mapping[str, Judge]` | one judge per claim type |
| `doubts(fact, facts)` | `tuple[str, ...]` | names of the doubt rules that fire on this event (R5) |

## The step, in `hune.core.verify` (*new*)

`verify(facts, evidence, pack, context) -> tuple[list[Fact], list[Quarantined]]`, a pure function.
For each fact:

1. No judge for its type and no doubt: the fact is returned as it is.
2. Call the judge inside a `try`. A judge that raises sets the fact aside (`Quarantined`, with the
   judge's name) and leaves it without a verdict (R6.4).
3. Check the finding (R6.2, R6.3):
   - each item of `finding.evidence` must be one of the evidence items given to the judge;
   - for `confirmed`, no evidence may come from a publisher of the fact (`origins` and
     `partial_origins`), and each fact used as proof must have at least one publisher that the
     judged fact does not have;
   - `contradicted` by another fact needs no independence: a publisher can contradict itself.
   A rejected finding counts as no finding, and is counted in `Pipeline.rejected`.
4. No finding: `pending` with `deadline = day of the fact + judge.deadline`, or `unverifiable` once
   `context.today` is after that day.
5. Attach the `Verification`, with the doubts.

`by` and `links` are filled from the evidence, or from the publishers of the proving facts.

## Pipeline, comparison and command line

- `Pipeline.facts(moment, evidence_at=None)`: after `reconcile`, when `pack.judges()` is not empty,
  build the evidence and call `verify`. `evidence_at` defaults to `moment` (R3.2).
- Evidence is built from **every revision** of each document known at `evidence_at`, not from the
  latest one only, and **including documents marked `removed`**. Two cases need it. A document that
  left its source keeps its stored content: an expired flight restriction is still evidence (R2.2).
  A document that stays but loses text does not forget what it said: the FAA statements page is one
  document whose `revision` is the hash of the whole text, so when the FAA trims an old statement,
  the latest revision no longer holds it, `removed` is not set, and the contradiction of a flight
  would vanish at a later `evidence_at` although it was collected (R2.6). The same holds for a
  notice whose description is edited. This differs on purpose from claims, which read the latest
  revision only and ignore removed documents (`Pipeline.facts`, ADR 0002). Evidence is a record of
  what a publisher said, and what was said does not become false when it is edited out.
- The evidence items of all revisions are deduplicated on `(source_id, item_id, kind, entity, start,
  quote)`, keeping the earliest revision, so a statement present in ten revisions counts once. The
  cost is one `evidence(raw)` call per revision of each document: a source that stores a full text
  at each change grows linearly, and `shortcut: no cache of evidence, rebuilt per view; add one if a
  view takes too long`.
- `Pipeline.view(since, until)`: the facts before use the evidence known at `since`, the facts after
  the evidence known at `until`. A verdict that changed between the two is then a change.
- `Context.collected_since(day)` reads the collection reports of `Journal` (*new* method
  `collections(until)`): true when a collection without any failed source started on or after `day`.
- `hune.core.reconcile.compare`: a fact whose `verification.verdict` changed is `updated`. A change
  of `doubts` or `deadline` alone is not a change.
- Command line: `--evidence-until` on `facts`, `digest` and `run` (R3.3). A digest asked with it is a
  one-off, like `--since`: not archived.
- `FactView` gets two counters, `pending` and `doubtful`, for the foot of the digest.

## Digest, in `hune.renderers.markdown`

French strings, exact (D6). `<names>` is the list of publishers, linked like the others.

| Case | Output |
|---|---|
| `confirmed`, fact listed | the label becomes `[non recoupé ; confirmé par <names>]` (same for `officiel` and `recoupé`) |
| `confirmed`, fact too old to be listed | counted with the older facts, as today |
| verdict becomes `contradicted`, any age | under "Corrections": `- Contredit par <names> : <sentence> [<label>]<cited>` |
| `pending`, `unverifiable`, no verdict | nothing on the line |
| foot | `_<n> fait(s) en attente de preuve, <m> fait(s) douteux à relire._`, only when one is not zero |

An update whose only visible change is a verdict that becomes `pending` or `unverifiable` is not
shown: the rule "nothing the reader can see has changed" already covers it.

### Two guards of `render` that hide a verdict today

Read on `main` at `b373dbc`, `packages/hune/src/hune/renderers/markdown.py`. Both guards run
before any place where a verdict could be printed, so the table above is not enough:

1. Line 50, `if fact.kind == "event" and fact.status != "occurred" and day < today: continue`
   ("a plan or a notice whose date has passed is no longer news"). An announced date that was missed
   is exactly a planned event whose day has passed, and that is the case the judge of the announced
   day contradicts (R5.3). The guard drops it, so R7.2 ("however old") fails for it. **Change:** the
   guard does not apply when `fact.verification` is `contradicted`. A plan whose day has passed with
   any other verdict is still skipped.
2. Lines 61-62, `if before == now and previous.reliability == fact.reliability: continue`
   ("nothing the reader can see has changed"). A verdict that moves to `confirmed` or `contradicted`
   changes neither the sentence nor the reliability: Flight 12 is "success" before and after the FAA
   statement. The guard drops it. **Change:** the guard does not apply when the verdict of `fact`
   differs from the verdict of `previous` and the new one is `confirmed` or `contradicted`. A change
   to or from `pending` and `unverifiable` stays covered by the guard, as the paragraph above says.

The order of the branches then becomes: retracted; verdict `contradicted` (new, below); the text
changed (the existing "Auparavant" correction); the reliability changed; the listing of the fact.
The new `contradicted` branch comes **before** "the text changed", so that a fact whose text and
verdict both changed is shown once, as `Contredit par`, and not twice. It applies to an `added`
fact as well as an `updated` one (a fact first seen already contradicted), and to a fact older than
`cutoff`: it is never counted among the "antérieurs", whatever its age.

## Starship, in `hune_starship`

### Evidence readers, `evidence.py` (*new*)

| Content type | Kind | Publisher | Reads |
|---|---|---|---|
| `faa.tfr` | `flight_restriction` | FAA | the days of `description`, and the site: Starbase when it names Brownsville, Florida when the state is `FL`. A notice whose days cannot be read gives no evidence |
| `page.text` from the source `faa-statements` | `mishap_statement` | FAA | each statement that names a Starship flight number and a mishap: the flight as `entity`, the date of the statement |

The city page is collected and not read (D4): add it to both live pipeline files with
`hune.connectors.page:PageConnector`, source id `starbase-city`.

### Judges, `judges.py` (*new*)

| Claim type | Judged statement | `confirmed` when | `contradicted` when | Deadline |
|---|---|---|---|---|
| `launch`, occurred, with an outcome | the outcome | the outcome is `failure` or `partial`, and an FAA mishap statement names the flight | the outcome is `success`, and an FAA mishap statement names the flight | 14 days |
| `launch`, planned, and `launch_target` | the day | a flight restriction for the right site covers that day; or the flight lifted off on that day | the flight lifted off on another day; or the day has passed by more than one day, with a complete collection since, and no liftoff is known | 1 day |
| `transport`, occurred, with a destination | the vehicle is there | the next event of the vehicle starts from that place or happens there, and a publisher that did not report the move reports it | never | 14 days |

No judge for the other types. For ground tests and catches this is decision D8: the ADR names SpaceX
as their judge, but SpaceX reaches Hune as a publisher of the fact itself, which the reliability
`officiel` already says, and a publisher of a fact cannot confirm it (ADR 0005, point 6).

Three points follow from the ADR and must hold in tests:

- a success with no FAA statement ends `unverifiable`, never `confirmed` (D7);
- a move that only its own publishers place at its destination stays `pending` (R4.2);
- a flight restriction confirms that a flight is planned for a day. It does not confirm that the
  flight took place.

### Doubt rules, in `judges.py`

| Name | Fires when |
|---|---|
| `place continuity` | an event places a vehicle somewhere, and its previous known place is neither that place nor the start of a move in between |
| `order of events` | a vehicle has a ground event dated after its own flight, and no catch of that vehicle is known |

A doubt changes no verdict (R5.2). It marks the facts that the agent of step 5 will look at.

## Error handling

- An evidence source that fails or answers nothing is flagged like any source (exit code 2).
- A document the pack cannot read as evidence is set aside, like a document it cannot read as claims.
- A judge that raises: see step 2 above.

## Testing

- Core: the toy pack (boats in a harbour) gets one evidence reader, one judge and one doubt rule, so
  the mechanism is tested without Starship. The existing digest tests must pass unchanged with a
  pack that declares nothing.
- Starship: stored FAA documents under `examples/` (human step H2), a replay of Flight 16 with a
  flight restriction, and a scenario shaped like Flight 12: a success, then an FAA mishap statement
  five days later, shown under "Corrections", and the same scenario with the statement trimmed from
  the page in a later revision, which must give the same evidence.
- Quality: `evaluation/injected.yaml`, a list of altered facts. The test asserts zero wrong
  `contradicted` and reports how many injected errors raise a doubt or a verdict.
- No test calls a live source or a model.

## Left out, on purpose

| Not there | Why | When it comes back |
|---|---|---|
| A store of verdicts | D1: computed with each view | with the track records of ADR 0006, if recomputing the history becomes too slow |
| A SpaceX connector | D4: no official feed found | if SpaceX publishes one |
| A reader of the city page | D4: no year, no time zone, contradictory entries | when a road delay is needed as a hint for a move |
| The agent, Strands, AgentCore | step 5 of the ADR | next spec, starting from the doubts and the `pending` facts |
