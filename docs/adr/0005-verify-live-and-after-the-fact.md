# ADR 0005: Verify facts live, then again after the fact

Status: accepted, 2026-12-23. Not implemented: no verdict, no judge, no agent exists. Revised on
2026-12-24: the first two steps of the order of work below are partly done. The two FAA sources are
collected and stored, and the Bedrock extractor has been scored on two annotated files. Nothing reads
this evidence yet, and the city of Starbase and SpaceX are not collected.

## Context

Reliability (ADR 0003) says who reports a fact. It does not say whether the fact is true. Our sources
relay the same observers, so checking a fact against them would measure their agreement, not its
accuracy.

Independent evidence exists, but it is uneven. In the December 2026 example, an official publisher
backs 9 events out of 25: 5 out of 5 for flights, 4 out of 15 for moves and assembly, 0 out of 5 for
ground tests. The sample is small.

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
| `unverifiable` | no evidence is expected, or the deadline has passed |

**2. The same check runs twice.** Live, a fact is checked against the evidence known when it is
collected. Later, it is checked again whenever evidence arrives or its deadline passes. A verdict can
always be revised.

**3. Evidence is collected like any other source.** Connectors store it as immutable raw items.
A verdict is then computed from two dates: the facts known at one time, the evidence known at another.
This extends ADR 0002, and allows any past flight to be replayed.

**4. Each kind of claim has its own judge**, declared by the domain pack. For Starship:

| Claim | Settled by | Not proof of it |
|---|---|---|
| flight, catch | SpaceX, then the FAA | SpaceX calling the flight a success: it judges itself |
| announced date | the actual date | the announcement, even official |
| move | the next known position of the vehicle | a road closure, which only makes it plausible |
| ground test | SpaceX, when it mentions it | its silence |

**5. Rules come first, an agent second.** Rules run on every fact, without a model: continuity of
places, order of events, missed dates. An agent only handles the doubtful facts that rules leave open
and for which evidence may exist.

**6. The code gives the verdict.** The agent returns references to evidence. The code checks that they
exist, and that their publisher is not already an origin of the fact.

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
2. Evidence connectors: FAA, city of Starbase, SpaceX.
3. Verdict live, with rules.
4. Verdict after the fact, and track records (ADR 0006).
5. Agent, and replay of Flight 16 as the demonstration.
