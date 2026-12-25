# hune-starship: the Starship subject

Everything [Hune](../hune/README.md) needs to follow SpaceX's Starship program. Run the commands below
from this folder, after `uv sync` at the root of the repository. Data goes to `pipelines/data/`, or
to `HUNE_DATA_DIR`.

## Try it offline

```bash
uv run hune run pipelines/example.yaml --since 2026-12-20T08:00 --until 2026-12-22T21:05
```

The digest is in French. Events are dated on their local day at Starbase, and a clock time is given
in Starbase time and in UTC. The expected result is in
[`examples/december-2026/digest.md`](examples/december-2026/digest.md).

The example data covers the days around Flight 16:

- Launch Library 2: real values, reduced to the fields in use.
- Lemmy: reworded from the [community thread](https://sh.itjust.works/post/70803763) maintained by
  threelonmusketeers. The source links are placeholders: they name the right account or host, and
  end with `EXAMPLE` instead of a post.
- Starship Desk: a selection of ledger entries from [Starship Desk](https://starshipdesk.com/), with
  reworded summaries. The source links point to the account, not to the post.

## First real run

1. Tell the sources who is calling: `export HUNE_CONTACT="you@example.org"`. The run is refused
   without it.
2. Run `uv run hune run pipelines/live.yaml`. It takes two to three minutes, because the Lemmy
   connector waits 60 seconds between calls, as `lemmy.world/robots.txt` asks.
3. The first digest covers the last 24 hours and lists the events of the last four days. It only
   counts the older facts it has just learned. Each later digest starts where the last one stopped.
4. Read the line of JSON printed at the end: a source with `"seen": 0` answered with nothing. For
   Lemmy, it means that no thread with the expected title was posted by the expected author
   (`authors`, or `thread_authors` if the threads are posted by another account).

The exit code is 0 when everything was read, 2 when the digest is partial, 1 on failure.

`pipelines/live-bedrock.yaml` is the same pipeline with extraction by a model. It is the one deployed on
AWS; `pipelines/live.yaml` (rules, no model) is the fallback. To run either one every day on AWS, see [`infra/README.md`](../../infra/README.md).

The Lemmy update is posted around 06:00 to 07:30 UTC for the day before. One run a day at about
08:00 UTC is enough for it.

## What each source brings

| Source | Rhythm | Strength | Weakness |
|---|---|---|---|
| Lemmy thread (generic connector) | once a day | every small event, with its sources | known the next morning |
| Starship Desk | several times a day | structured entries, confidence level | most entries are free text |
| Launch Library 2 | continuous | target dates, liftoff time, result revised after the flight | launches only |
| FAA flight restrictions | once a day | evidence of a planned flight, from an authority | gone soon after they expire |
| FAA statements page | when it changes | mishap investigations opened and closed | one page of text, not read yet |

The two FAA sources are evidence for the verification step
([ADR 0005](../../docs/adr/0005-verify-live-and-after-the-fact.md)). They are stored and say nothing
in a digest yet: collecting them cannot wait, reading them can.

The first three relay the same observers. Facts are therefore rated by publisher, never by source: one
post seen through Lemmy and Starship Desk counts once. A publisher only counts for a line when it
says everything the line says: the others are listed after "en partie".

Launch Library 2 is read twice per run: the coming launches, and the last three flown ones, whose
result can be revised days later. Starship Desk publishes its full ledger: an entry that disappears
from it retracts its fact.

Starship Desk allows free reuse with credit and a link to the page used
([terms](https://starshipdesk.com/method/)). The digest prints this credit after "via": keep it in
any new renderer.

## Files

| File | Holds |
|---|---|
| `vocabulary.yaml` | publishers and their weight, places, Starship Desk site codes |
| `schema.json`, `prompt.md` | what the LLM extractor must return, and how |
| `rules.py` | regular expressions of the offline extractor |
| `reading.py` | layout of the Lemmy thread |
| `pack.py` | checks, merging rules, reading of the structured sources |
| `wording.py` | sections and sentences of the digest |
| `connectors/` | Starship Desk, Launch Library 2, FAA flight restrictions |

They are in `src/hune_starship`.

## Scores

Extraction is scored against two annotated files: `evaluation/golden.yaml` (65 segments, 32
expected facts, used to write the rules and the prompt) and `evaluation/golden_unseen.yaml` (38
segments, 20 expected facts, written afterwards). Precision and recall are strict: a draft is right
only when type, entity, status, date and every attribute match. The superset columns accept extra
attributes and are shown only where they differ from the strict ones.

| Extractor | Prompt | File | Precision | Recall | Superset P / R |
|---|---|---|---|---|---|
| Rules (`pipelines/live.yaml`) | n/a | `golden_unseen` | 91 % | 50 % | same |
| Rules (`pipelines/live.yaml`) | n/a | `golden` | 100 % | 97 % | same |
| Claude Haiku 4.5, US profile (`pipelines/live-bedrock.yaml`) | v1 (main before PR #8) | `golden_unseen` | 46 % | 65 % | 57 % / 80 % |
| Claude Haiku 4.5, US profile | v1 | `golden` | 50 % | 69 % | 55 % / 75 % |
| Claude Haiku 4.5, US profile | v3 (PR #8 as opened) | `golden_unseen` | 77 % | 85 % | same |
| Claude Haiku 4.5, US profile | v3 | `golden` | 74 % | 81 % | same |
| Claude Haiku 4.5, US profile | v3, second run on 2026-12-24 | `golden_unseen` | 77 % | 85 % | same |
| Claude Haiku 4.5, US profile | v3, second run on 2026-12-24 | `golden` | 63 % | 69 % | same |
| Claude Haiku 4.5, US profile | v4 (review fixes) | `golden_unseen` | 75 % | 90 % | same |
| Claude Haiku 4.5, US profile | v4 | `golden` | 79 % | 81 % | same |
| Amazon Ergo-1.0, US profile (`pipelines/live-bedrock.yaml`) | v4, run 1 on 2026-12-24 | `golden_unseen` | 89 % | 80 % | same |
| Amazon Ergo-1.0, US profile | v4, run 2 on 2026-12-24 | `golden_unseen` | 94 % | 80 % | same |
| Amazon Ergo-1.0, US profile | v4, run 1 on 2026-12-24 | `golden` | 94 % | 91 % | same |
| Amazon Ergo-1.0, US profile | v4, run 3 on 2026-12-24 (code of ADR 0010) | `golden_unseen` | 100 % | 90 % | same |
| Amazon Ergo-1.0, US profile | v4, run 3 on 2026-12-24 (code of ADR 0010) | `golden` | 97 % | 88 % | same |

Ergo-1.0 gives fewer wrong drafts than Haiku 4.5 on both files, with the same recall within noise, at a
similar cost per call and about 2 s a call (details and what is not verified: [ADR
0010](../../docs/adr/0010-ergo-for-the-bedrock-pipeline.md)). The rules still lead on `golden`, the
file they were written on. The Ergo run 2 of `golden` aborted on a call that hit `max_tokens`, which
the extractor now sets aside.

Read the table with these limits:

- One run per cell. A run changes by about plus or minus 2 drafts from one try to the next, so
  differences under about 5 points are noise. `golden` moves more: two runs of the same v3 prompt
  gave 74 % / 81 % and 63 % / 69 %.
- The v3 and v4 prompts were written while reading the errors on both files. The `golden_unseen`
  gain is therefore an upper bound, not a measure on text nobody has looked at. `golden` is also the
  file the rules were written on.
- v1 to v3 changed the prompt and made claims type-aware (attributes the type does not own are
  dropped), which is why the superset columns equal the strict ones from v3 on.
- v4 is the second wording tried after the review. The first one (without the road delay date
  rule) scored 65 % / 75 % and 71 % / 85 % on `golden_unseen` in two runs, 74 % / 78 % and
  67 % / 75 % on `golden`. The table shows the second one, the better of the two. Expect a rerun to
  land a few points lower.
- The rules were fixed once after reading their errors on `golden_unseen` (59 % precision before).
- These files measure extraction only: publishers, merging, labels and digest lines are covered by
  the tests, not by a score.

Measured on 2026-12-24. To reproduce (from `packages/hune-starship`, with AWS credentials for Bedrock
in `us-east-1`):

```bash
uv run --extra aws --all-packages hune eval pipelines/live.yaml evaluation/golden_unseen.yaml
uv run --extra aws --all-packages hune eval pipelines/live.yaml evaluation/golden.yaml
uv run --extra aws --all-packages hune eval pipelines/live-bedrock.yaml evaluation/golden_unseen.yaml
uv run --extra aws --all-packages hune eval pipelines/live-bedrock.yaml evaluation/golden.yaml
```

The first two lines need `HUNE_CONTACT` set to your address. `pipelines/example.yaml` gives the same
rules scores without it.

## Known limits

- Road notices and the vehicle status tables are stored and merged, but not shown: a road notice only
  hints at a move, and the tables repeat the events. The reader of the tables follows the July 2026
  layout of the Lemmy thread and has not been checked against a later one.
- The links at the end of a line are credited to every sentence of that line.
- Dates written by the Lemmy thread and by Starship Desk are taken as local days at Starbase. Their
  real time zone has not been checked. Events in Florida are dated in Starbase time too.
- An observer can be recognised by a label alone, an official publisher never. People are named by
  the public name of their account.
- A catch read from a Starship Desk outcome is dated on the last target day of its flight, when the
  ledger gives one.
- Starship Desk target dates are ignored, so that they do not compete with Launch Library 2.
- Filings, section stacking, and "proof" or "other" tests of Starship Desk are stored but not shown.
- Launches without a "Starship Flight N" name, such as the HLS demo, are stored but not shown.
