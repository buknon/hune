# Design: verify facts live, then again after the fact

> **Status: draft, to be validated by a maintainer.** Follows
> [ADR 0005](../../../docs/adr/0005-verify-live-and-after-the-fact.md). Names marked *proposed* do not
> exist in the code yet; the others were read in the repository.

## Overview

```
evidence connectors -> raw items (immutable) ----+
                                                  +-> judge(claim type) + rules -> Verdict
facts (rebuilt at time T1) -----------------------+      (facts at T1, evidence at T2)
```

The mechanism is generic and goes in `packages/hune`. Judges, deadlines, rules and evidence
connectors go in `packages/hune-starship`.

## Components

| Component | Package | Role |
|---|---|---|
| `Verdict` (StrEnum), *proposed* | `hune.core.contracts` | `confirmed`, `contradicted`, `pending`, `unverifiable` |
| `Verification` (frozen model), *proposed* | `hune.core.contracts` | verdict, evidence references, deadline, rule that decided |
| `Judge` protocol, *proposed* | `hune.core.ports` | per claim type: given a fact and the evidence, returns a `Verification` |
| `DomainPack.judges()` / `DomainPack.rules()`, *proposed* | `hune.core.ports` | the pack declares its judges and rules, like it declares `date_tolerance` |
| verification step, *proposed* | `hune.core.pipeline` | pure function of (facts at T1, evidence at T2): no storage write needed to compute it |
| evidence connectors, *proposed* | `hune_starship.connectors` | FAA TFR and FAA statements already exist as connectors (`faa_tfr.py`, `page.py`); city of Starbase and SpaceX are new |
| Starship judges and rules, *proposed* | `hune_starship` (`judges.py`, `rules.py`) | the ADR's table, continuity, order, missed dates |

`FactView` gets a verdict per fact; the Markdown renderer prints it only when the verdict changes how
the fact reads.

## Data flow

1. `collect` reads evidence sources like any source and stores raw items (ADR 0002).
2. `facts(moment)` rebuilds facts as today.
3. The verification step takes `facts_at` and `evidence_at` (two instants) and returns one
   `Verification` per fact. Rules run on every fact. A judge runs only where a rule leaves the fact
   doubtful and evidence may exist.
4. A later run calls the same step with a later `evidence_at`. A changed verdict becomes a `Change`
   in the next digest.

## Decisions that follow the ADR

- Evidence from a publisher already among a fact's origins does not count (R4.2, R6.2).
- A break in continuity never gives `contradicted` alone (R5.2).
- A missed date counts only when the run reports of the period show the sources were read (R5.3).
  Run reports already exist in `runs/` (ADR 0007).
- Deadlines are per claim type, declared by the pack.

## Error handling

- An evidence source that fails or answers empty is flagged like any other source (exit code 2).
- A judge that raises is contained: the fact stays `pending` or `unverifiable`, the failure is counted
  as set aside (`Quarantined`).

## Testing

- Core: the toy pack (boats in a harbour) gets one judge and one rule, so the mechanism is tested
  without Starship.
- Starship: replay of Flight 16 from saved responses under `examples/`, once the evidence files exist.
- Rule quality: error injection set (wrong vehicle, shifted date, impossible place); the number of
  wrong `contradicted` is asserted to be zero on it.
- No test calls a live source.

## Open design points

- Storage of verdicts (computed on demand vs persisted): decide with the maintainer, then record it
  in the ADR.
- Whether `Verification` belongs in `Fact` or next to it in `FactView`.
