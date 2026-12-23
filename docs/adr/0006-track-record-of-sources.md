# ADR 0006: Weigh sources by their track record, keep individuals private

Status: accepted, 2026-12-23. Not implemented.

## Context

Verdicts given after the fact (ADR 0005) show which publishers were right. This can qualify the facts
that a single publisher reports. Hune will be a public project, and many observers are individuals,
some of them known by their real name.

## Decision

**1. One score per publisher and per kind of claim.** Someone can be excellent on moves and poor on
dates.

**2. Only settled claims count.** `pending` and `unverifiable` claims are left out. The number of
settled claims is always shown next to the score.

**3. Small samples are tempered.** The score is `(right + 2) / (settled + 4)`. Three out of three gives
0.71, and 95 out of 100 gives 0.93.

**4. No publisher is judged by itself**, nor by evidence it supplied.

**5. A score is dated.** A fact is weighed with the score its publisher had at that time, so that a
replay does not use the future.

**6. A score never creates evidence.** It only qualifies facts rated `reported`. It does not turn them
into `corroborated` facts or `confirmed` verdicts.

**7. Scores of individuals stay private.** The vocabulary marks each publisher as `organisation` or
`person`, and an unmarked publisher is treated as a person. Public output, including the repository,
the digest and the demonstration, shows scores for organisations only. The method is public.

## Consequences

- The scores will look too good. SpaceX confirms what happened and rarely denies a rumour, so errors
  tend to stay `unverifiable`. Dated announcements and contradictions of place are the best way to
  catch one. This limit is stated wherever a score is shown.
- Scores mostly reflect flights, where evidence exists, and say little about ground tests.
- Keeping scores private does not settle the legal question. Processing data about identifiable people
  needs a review by a data protection officer before publication.

## Alternatives considered

- **A public leaderboard**: rejected, because of the harm it could do to individuals.
- **Inferring reliability from agreement between sources**: postponed. It suits sources that do not copy
  each other, which is not our case.

## Open questions

- The licence of the project, and whether the code belongs to its author or to Ippon.
- The minimum number of settled claims before a score is used.
