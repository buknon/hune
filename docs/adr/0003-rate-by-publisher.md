# ADR 0003: Rate facts by publisher, and only by those who say everything

Status: accepted, 2026-12-22. Revised on 2026-12-23 after the review of version 0.4.

## Context

The Lemmy thread and Starship Desk both compile the same photographers, channels and official
accounts. Counting sources would turn one post into two confirmations.

Version 0.4 rated the merged fact as a whole. A liftoff reported by SpaceX, merged with a time and a
"success" given by Launch Library 2 alone, came out as "official". A link labelled "SpaceX" was
enough to be official, whatever its address.

## Decision

**1. A claim lists its publishers**: the accounts or bodies that first published the information.
The sources are only credited.

**2. Three levels**, computed from the distinct publishers:

| Level | Shown as | Meaning |
|---|---|---|
| `official` | officiel | at least one official publisher |
| `corroborated` | recoupé | two or more observers |
| `reported` | non recoupé | anything less: one observer, unknown publishers, or nobody named |

**3. Only the claims that say everything the fact says can vouch for it.** A claim that gives a part
(the event without the place, the liftoff without the result) is kept and its publishers are shown
after "en partie", but it adds no weight.

**4. An official publisher is recognised by its account or its host name, never by a label.** A label
is free text typed by the source. It can name an observer.

**5. A document that its own source calls tentative adds no weight.**

**6. Merging.** Claims of the same type, subject and status are first grouped by day. Groups on
neighbouring days are then merged, starting from the best attested one, when:

- they are at most one day apart, since two sources may use different time zones;
- no source gives both days, since one source that gives two dates means two events. Moves, launches
  and catches are the exception: they span the night. An assignment repeated within a year is the
  same decision;
- their attributes do not contradict each other. A precise place agrees with the wider place that
  contains it, and the precise one is kept.

Each group is compared to the day its event is anchored on, so a chain of one-day gaps cannot merge
three days into one. The day shown is the one most claims give. The result does not depend on the
order in which the claims arrive.

**7. A clock time is shown on its local day**, in the time zone the pack declares.

## Consequences

- Fewer facts are rated "officiel" or "recoupé" than in version 0.4, and the label means what it
  says. In the December 2026 example, the liftoff line becomes "non recoupé": only Launch Library 2
  gives its time and its result.
- Starship Desk cannot serve as an independent answer key. Extractors are measured on the annotated
  files.
- Two channels of the same publisher count once. The list lives in `vocabulary.yaml`.
- Two similar events on consecutive days, each seen by a different source, are still merged by
  mistake. Rule 3 limits the damage: they are corroborated only when both sources say the same thing.
- `unsourced` and `unconfirmed`, never seen in the example, are merged into `reported`. To be
  confirmed on live data.
