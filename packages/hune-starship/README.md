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

`pipelines/live-bedrock.yaml` is the same pipeline with extraction by a model. To run either one every
day on AWS, see [`infra/README.md`](../../infra/README.md).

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

```bash
uv run hune eval pipelines/example.yaml evaluation/golden.yaml
uv run hune eval pipelines/example.yaml evaluation/golden_unseen.yaml
```

| Annotated file | Lines | Rules: precision | Rules: recall |
|---|---|---|---|
| `golden.yaml`, used to write the rules | 65 | 100 % | 97 % |
| `golden_unseen.yaml`, written afterwards | 38 | 91 % (59 % before one fix) | 50 % |

Trust the second line, with care: one rule was fixed after reading its errors, so it is no longer
fully unseen. The rules are an offline baseline, not the target. The LLM extractor has not been
scored yet. These files measure extraction only: publishers, merging, labels and digest lines are
covered by the tests, not by a score.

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
