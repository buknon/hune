# Requirements: verify facts live, then again after the fact

> **Status: draft, to be validated by a maintainer.** Derived from
> [ADR 0005](../../../docs/adr/0005-verify-live-and-after-the-fact.md) (accepted, not implemented).
> The ADR wins over this file: if they disagree, fix this file or revise the ADR first.

## Scope

In scope: steps 2 to 4 of the ADR's "Order of work": evidence connectors, the verdict computed live
with rules, and the verdict computed again after the fact, with the track records of ADR 0006 left to
that ADR. Out of scope: the agent (step 5), Neptune Analytics, and the first live run and Bedrock
scoring (step 1), which are prerequisites.

## Glossary

Terms follow `docs/glossary.md`: fact, reliability, verdict, evidence, publisher, raw item.

## Requirements

### R1. A fact carries a verdict, separate from its reliability

**User story:** As a reader of the digest, I want to know whether independent evidence supports a
fact, so that "two observers saw it" and "the FAA confirms it" stay different statements.

1. WHEN a fact is built, THE SYSTEM SHALL attach one verdict among `confirmed`, `contradicted`,
   `pending` and `unverifiable`.
2. THE SYSTEM SHALL keep the verdict independent of the reliability of the fact.
3. WHEN a verdict is `pending`, THE SYSTEM SHALL carry the deadline after which it becomes
   `unverifiable`.

### R2. Evidence is collected like any other source

1. WHEN evidence is fetched, THE SYSTEM SHALL store it as immutable raw items, through the same
   connectors and storage as other sources.
2. WHEN evidence disappears from its source (for example an expired FAA flight restriction), THE
   SYSTEM SHALL keep the stored raw items.
3. THE SYSTEM SHALL provide evidence connectors for the FAA flight restrictions, the FAA statements
   page, the city of Starbase and SpaceX, as far as each has a usable public source.

### R3. The verdict is computed from two dates

1. WHEN a verdict is requested, THE SYSTEM SHALL take the facts known at one time and the evidence
   known at another time.
2. THE SYSTEM SHALL be able to replay any past flight by choosing those two times.

### R4. Each kind of claim has its own judge

1. THE SYSTEM SHALL let a domain pack declare, per claim type, which publisher settles it, and which
   statements are not proof of it.
2. WHEN a claim's publisher is the only judge of that claim (SpaceX calling a flight a success), THE
   SYSTEM SHALL NOT count it as independent evidence.
3. THE SYSTEM SHALL implement the judges of the ADR's Starship table: flight and catch, announced
   date, move, ground test.

### R5. Rules run first, on every fact, without a model

1. THE SYSTEM SHALL check continuity of places, order of events and missed dates on every fact.
2. WHEN a rule finds a break in continuity alone, THE SYSTEM SHALL NOT set `contradicted`.
3. WHEN a date was missed, THE SYSTEM SHALL count it only if the sources were read during the
   period, so that an outage on our side is not read as an error on theirs.

### R6. The code gives the verdict

1. WHEN an agent is later added, THE SYSTEM SHALL accept from it only references to evidence.
2. THE SYSTEM SHALL check that each reference exists and that its publisher is not already an origin
   of the fact.

### R7. A verdict can always be revised

1. WHEN new evidence arrives or a deadline passes, THE SYSTEM SHALL compute the verdict again.
2. WHEN a verdict changes, THE SYSTEM SHALL show it in the next digest.
3. THE SYSTEM SHALL show a verdict in the digest only when it changes how a fact should be read.

### R8. Quality is measured

1. THE SYSTEM SHALL measure the rules by injecting errors: wrong vehicle, shifted date, impossible
   place.
2. THE SYSTEM SHALL count a wrong `contradicted` apart, as the worst mistake.

### R9. Existing guarantees hold

1. THE SYSTEM SHALL keep the generic mechanism in `hune` and the judges, deadlines, rules and
   evidence connectors in `hune-starship` (ADR 0004, ADR 0005 point 7).
2. WHEN one evidence source fails, THE SYSTEM SHALL read the others, report it and exit with code 2
   (ADR 0007).
3. THE SYSTEM SHALL keep storage behind the `Files` interface (ADR 0008).

## Open questions for the maintainer

- Where does the verdict live: computed with each view, or stored per run? ADR 0005 says
  "a store of verdicts" later; ADR 0008 lists it as left out for now.
- Which of the city of Starbase and SpaceX pages have a stable, polite-to-fetch public format?
- How long is the deadline of each claim type?
