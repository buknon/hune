# ADR 0005: Verify facts live, then again after the fact

Status: accepted, 2026-12-23. Not implemented: no verdict, no judge, no agent exists. Revised on
2026-12-24: the first two steps of the order of work below are partly done. The two FAA sources are
collected and stored, and the Bedrock extractor has been scored on two annotated files. Nothing reads
this evidence yet. The city of Starbase is to be collected and not read, and SpaceX is not a source of
evidence. Revised again on 2026-12-24: SpaceX is not a judge, a verdict is computed and carried by the
fact, and `unverifiable` needs a complete collection. See "Revision of 2026-12-24" below.

## Context

Reliability (ADR 0003) says who reports a fact. It does not say whether the fact is true. Our sources
relay the same observers, so checking a fact against them would measure their agreement, not its
accuracy.

Independent evidence exists, but it is uneven. In the December 2026 example, an official publisher
backs 9 events out of 25: 5 out of 5 for flights, 4 out of 15 for moves and assembly, 0 out of 5 for
ground tests. The sample is small. The one publisher that mentions ground tests and catches is SpaceX,
which reports them itself, so its statements are not evidence of them (see the revision below).

Evidence can also arrive late. Starship Flight 12 flew on 22 May 2026, and the FAA classified it as a
mishap five days later
([Space.com](https://www.space.com/space-exploration/launches-spacecraft/faa-grounds-spacexs-starship-v3-megarocket-after-flight-12-mishap)).

## Decision

**1. A fact carries a verdict, separate from its reliability.**

| Verdict | Meaning |
|---|---|
| `confirmed` | independent evidence supports it |
| `contradicted` | independent evidence, or a later fact, excludes it |
| `pending` | evidence may still arrive before a deadline |
| `unverifiable` | no evidence is expected, or the deadline has passed after a complete collection |

**2. The same check runs twice.** Live, a fact is checked against the evidence known when it is
collected. Later, it is checked again whenever evidence arrives or its deadline passes. A verdict can
always be revised.

**3. Evidence is collected like any other source.** Connectors store it as immutable raw items.
A verdict is then computed from two dates: the facts known at one time, the evidence known at another.
This extends ADR 0002, and allows any past flight to be replayed.

**4. Each kind of claim has its own judge**, declared by the domain pack. For Starship:

| Claim | Settled by | Not proof of it |
|---|---|---|
| flight | the FAA, by a mishap statement | SpaceX calling the flight a success: it judges itself |
| announced date | the actual date, or a flight restriction for the site the flight is planned from | the announcement, even official |
| move | the next known position of the vehicle, reported by a publisher that did not report the move | a road closure, which only makes it plausible |
| catch, ground test | nobody, for now | SpaceX saying so: it is the publisher of the fact |

**5. Rules come first, an agent second.** Rules run on every fact, without a model: continuity of
places, order of events, missed dates. An agent only handles the doubtful facts that rules leave open
and for which evidence may exist.

**6. The code gives the verdict.** The agent returns references to evidence. The code checks that they
exist, and that their publisher is not already an origin of the fact. This holds for every judge,
including SpaceX (see the revision below).

**7. The mechanism goes in `hune`; judges, deadlines, rules and evidence connectors go in the subject
package.**

## Consequences

- Many Starship facts will stay `unverifiable`. The digest shows a verdict only when it changes how a
  fact should be read.
- Collection must start before the rest: the FAA removes its flight restrictions from the public list
  soon after they expire ([FAA](https://tfr.faa.gov/tfr3/AboutTFRWebsite.pdf)).
- A break in continuity often reveals a missing fact, not a false one. Alone, it never gives
  `contradicted`.
- A missed date only counts when the sources were read during the period. Otherwise an outage on our
  side would look like an error on theirs.
- Rules are measured by injecting errors: wrong vehicle, shifted date, impossible place. A wrong
  `contradicted` is the worst mistake, and is counted apart.

## Technology

- **Storage**: SQLite, behind an interface that can be replaced.
- **Agent**: a Strands graph on Amazon Bedrock AgentCore, whose nodes are plain code except one. This
  is a choice for the demonstration. A function would do for a single agent.
- **Neptune Analytics**: later, if finding out which source copies which becomes a real need. The
  current volume does not justify it.

## Alternatives considered

- **Four agents, as in the AWS example that inspired this step**: rejected. Hune already resolves
  context, extracts claims and writes the result without them.
- **One verdict merged with reliability**: rejected. "Two observers saw it" and "the FAA confirms it"
  are different statements.

## Order of work

1. First run on the live APIs, and score of the Bedrock extractor.
2. Evidence connectors: FAA, and the city of Starbase (collected, not read). No SpaceX connector.
3. Verdict live, with rules.
4. Verdict after the fact, and track records (ADR 0006).
5. Agent, and replay of Flight 16 as the demonstration.

## Revision of 2026-12-24

The spec `.kiro/specs/fact-verification` turned this ADR into design. These decisions come from it.
They change the table and point 6 above, and add to the rest.

**8. SpaceX is not a judge.** Decision 4 named SpaceX as the judge of flights, catches and ground
tests. SpaceX reaches Hune as a publisher of facts about its own flights, so it is already an origin of
them, and point 6 forbids an origin to confirm a fact. The two points cannot both hold, and point 6
wins: a publisher cannot confirm its own fact. A flight is settled by an FAA mishap statement only. A
success with no statement ends `unverifiable`, because silence is not evidence. Catches and ground
tests have no judge, and no verdict, until a publisher that is not SpaceX exists. No SpaceX connector
is built: no official feed was found, and its statement would be an origin, not evidence.

**9. A verdict is computed, never stored.** It is derived from the facts known at one time and the
evidence known at another (point 3), like a fact (ADR 0002). The archived digest keeps the verdicts it
showed, as ADR 0007 asks for what a reader was told.

**10. The fact carries its verdict.** `verification` is a field of `Fact`, left out of the JSON when
empty, so a change of verdict is an update for `compare`. An archive written with verdicts cannot be
read back by the version before it (`extra="forbid"`): after a rollback it is read as Markdown only.

**11. One judge per claim type, and doubt rules.** A judge settles a fact and returns its deadline for
that fact. The rules of point 5 that only raise a suspicion are doubt rules, and they never give a
verdict. The pack returns its judges and doubt rules in code. A pipeline file never names one, so a
judge is not a fourth extension point of ADR 0001. The three methods are optional, so a pack without
them keeps working.

**12. Subject knowledge stays in the subject package** (ADR 0001, ADR 0004). The evidence readers,
judges, deadlines and doubt rules go in `hune-starship`. The contracts and the step that applies them
go in `hune`, and `hune` runs and passes its tests with a pack that has no judge.

**13. Evidence is read from every revision.** It includes removed documents. A page that is trimmed
or a notice that is edited must not remove the evidence it once held. This extends ADR 0002, "only the
latest version counts", for evidence and not for claims.

**14. `unverifiable` needs a complete collection after the deadline.** A source that failed during
the period would otherwise read as silence, and an outage on our side as an absence of evidence. Until
the collection is complete, the fact stays `pending`. This goes beyond the deadline rule of point 1.

**15. A flight restriction confirms a planned day for the site it names.** For Starship that site is
Starbase. A notice for Florida does not confirm a Starship plan, even for the same day. A restriction
never confirms that the flight took place. The announced date is also settled by the day of liftoff.

**16. A move needs a second publisher.** The next position of the vehicle confirms a move only when a
publisher that did not report the move reports it. Without one the move stays `pending`.

Not decided here: the deadline values (14 days for a flight result and a move, one day for an
announced date) are first values to tune with real data.
