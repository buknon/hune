# hune: the generic engine

Collects documents, turns them into claims, merges the claims into facts, and writes digests. It
knows no subject: that knowledge comes from a *pack*, installed as a separate package.

```
connector -> raw items -> claims -> facts -> renderer
                          (pack)   (pack)    (pack: wording only)
```

The words are defined in the [glossary](../../docs/glossary.md).

## Modules

| Module | Role |
|---|---|
| `core/contracts.py` | `RawItem`, `Claim`, `Fact`, `FactView`: what the steps exchange |
| `core/ports.py` | what a connector, a pack, an extractor and a renderer must provide |
| `core/reconcile.py` | merging and reliability, as pure functions |
| `core/pipeline.py` | orchestration: one bad input never stops a run |
| `core/raw_store.py`, `core/journal.py` | immutable storage, run reports and archived digests |
| `core/files.py`, `aws.py` | where the files go: a local folder, or an S3 bucket. `aws.py` also holds the Lambda entry point |
| `connectors/` | `lemmy`, `page` (a web page kept each time it changes), `replay` (saved answers), `http` (the polite client) |
| `extractors/` | `rules` (offline, uses the rules of the pack), `bedrock` |
| `renderers/` | `markdown` |
| `toolkit/` | helpers for packs: publishers, dates, Markdown links, escaping |
| `config.py` | builds a pipeline from a YAML file and the environment |
| `evaluation.py` | precision and recall of an extractor on annotated text |

## Commands

```bash
hune collect  PIPELINE.yaml                  # fetch, store what changed
hune digest   PIPELINE.yaml                  # what changed since the last digest
hune run      PIPELINE.yaml                  # collect, then digest
hune facts    PIPELINE.yaml --until          # facts as JSON
hune eval     PIPELINE.yaml ANNOTATED.yaml   # score the extractor
```

- `--until` defaults to now. `--since` defaults to where the last digest stopped, or to 24 hours
  earlier for the first one. Times are in UTC unless they carry an offset.
- A digest asked with `--since` is a one-off: it is not archived and does not move that mark.
- Exit code 0: everything was read. 2: the result is partial. 1: the command failed.
- Each run prints one line of JSON on the error output: sources, counts, what was set aside, calls
  and tokens of the extractor, duration.

## Environment

| Variable | Role | Default |
|---|---|---|
| `HUNE_DATA_DIR` | where raw items, extractions, run reports and digests are kept: a folder, or `s3://bucket/prefix` | `data_dir` of the pipeline file, relative to that file |
| `HUNE_CONTACT` | address sent to the sources in the `User-Agent` header | `contact` of the pipeline file. Required to call a live source |
| `HUNE_LOG_LEVEL` | `DEBUG` shows the trace of each failure | `WARNING` |

The data folder holds `raw/` (every revision of every document), `extractions/` (answers of a paid
extractor), `runs/` (one report per collection) and `digests/` (each digest delivered, with its view).

## Reliability

A fact is rated by who published it, never by how many sources repeat it. Only the publishers that
say everything the fact says count ([ADR 0003](../../docs/adr/0003-rate-by-publisher.md)).

| Level | Shown as | Meaning |
|---|---|---|
| `official` | officiel | at least one official publisher, recognised by its account or its host name |
| `corroborated` | recoupé | two or more observers |
| `reported` | non recoupé | anything less |

In a digest, a line ends with its publishers. Those after "en partie" only state a part of the line.

## When something fails

| What fails | What the digest says |
|---|---|
| a source | "Source(s) non lue(s)" |
| a source that answers with nothing | "source(s) sans aucun document" |
| a damaged file, a malformed document, a failed extraction | "élément(s) illisible(s) mis de côté", detailed in the run summary |
| the extractor reached its ceiling of calls | "passage(s) non analysé(s)", extracted at the next run |
| no collection for 36 hours | "la dernière collecte date du" |
| a fact retracted or changed by its source, however old | section "Corrections" |

The run goes on in every case ([ADR 0007](../../docs/adr/0007-a-run-never-stops-on-one-bad-input.md)).

## Add a subject

1. Create `packages/hune-<subject>` with a class that implements `DomainPack` (`core/ports.py`).
   [`tests/toy_pack.py`](tests/toy_pack.py) is a complete pack of about 150 lines.
2. Add the package to `dependencies` and `[tool.uv.sources]` in the root `pyproject.toml`, then run
   `uv sync`.
3. Name its components in a pipeline file, as `package.module:Class`:

   ```yaml
   pack: hune_subject.pack:SubjectPack
   sources:
     - id: news
       use: hune_subject.connectors.news:NewsConnector
       http: { min_interval_seconds: 5 }
   extractor: { use: "hune.extractors.rules:RulesExtractor" }
   renderer: { use: "hune.renderers.markdown:MarkdownRenderer" }
   ```

A pack escapes what it copies from a source into a sentence, with `hune.toolkit.text.plain`.

## Use Bedrock

```yaml
extractor:
  use: hune.extractors.bedrock:BedrockExtractor
  with: { model_id: us.amazon.ergo-1.0, region: us-east-1, max_tokens: 8192, max_calls: 120 }
```

It needs the `aws` extra (`pip install "hune[aws]"`) and AWS credentials allowed to call
`bedrock:InvokeModel` on this inference profile and on the model in the four regions it routes to: the exact policy is in `infra/main.tf`. Without
`region`, the AWS SDK reads `AWS_REGION` or the profile.

- `max_calls` is a ceiling per run. Beyond it, the remaining text waits for the next run.
- `max_tokens` counts the thinking of the model. Ergo-1.0 needs 8192 at least. A call that still
  stops on it is counted in `usage["runaway"]`, gets no draft and is counted in the digest. The
  archived view names it (`runaway_segments`: fingerprint, source, URL, ceiling). It is not
  paid for again until the model, the prompt or the schema changes, or
  `max_tokens` is raised (ADR 0010).
- `effort` (`low`, `medium`, `high`) sets how much the model thinks before it answers, on the models
  that take it (recent Claude models do, and think by default). Ergo accepts it and it changes
  nothing: leave it unset.
- The first call can take about 90 seconds while Bedrock compiles the schema.

This extractor was first run against Bedrock on 2026-12-24, through the US inference profile. Its
scores are in [`packages/hune-starship/README.md`](../hune-starship/README.md). The deployed pipeline is
`pipelines/live-bedrock.yaml` since ADR 0010's amendment of 2026-12-25; `pipelines/live.yaml` (no model)
is the fallback. It has not been observed inside the Lambda function yet.

## Known limits

- The connectors were tested against saved answers. They read the five live sources once, in the
  first run on AWS on 2026-12-24, without error.
- Lemmy 1.0 replaces API v3 with v4, which the connector does not read yet. It reads the 50 most
  recent comments of a thread, without paging.
- Two runs at the same time are not supported. They cannot corrupt the store.
- A run reads every stored revision once. This is fine for a few thousand documents, and will need
  a starting snapshot beyond that.
- The digest exists in French only.
- Merging and reliability were designed on one subject, made of dated events on physical objects.
  They stay unstable until a second subject, fed by RSS, runs on them.
