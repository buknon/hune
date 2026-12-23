---
name: replay-digest
description: Produce a Hune digest locally from saved responses, with no network and no AWS. Use when asked to try the pipeline, reproduce a digest, check a change against the example, or publish a digest locally.
---

# Replay a digest locally

The offline pipeline reads saved responses, uses the rules extractor, and needs no network, no model
and no AWS account.

1. From the repository root: `uv sync`.
2. Run, from `packages/hune-starship`:

   ```bash
   uv run hune run pipelines/example.yaml --since 2026-12-20T08:00 --until 2026-12-22T21:05
   ```

   Data goes to `pipelines/data/example` (ignored by git). Set `HUNE_DATA_DIR` to use another
   folder, for instance a temporary one, so a rerun starts clean.
3. Compare the printed digest with `examples/december-2026/digest.md` (they match, apart from one
   trailing blank line). Any other difference is either an
   intended change (update the expected file in the same commit and say why) or a regression.
4. Read the line of JSON on the error output: sources, counts, what was set aside. Exit code 0 means
   everything was read, 2 a partial result, 1 a failure.
5. `--since` makes a one-off digest: it is archived nowhere and does not move the mark. Without
   `--since`, the digest starts where the last one stopped.

Rules:

- Never run `pipelines/live.yaml` or `live-bedrock.yaml` unless the maintainer asks: they call real
  sources (and a model, for the second one) and need `HUNE_CONTACT`. An agent session has no AWS access.
- Publishing means putting the Markdown file where the maintainer says. Do not send it to SNS or S3
  from a session.
- To score extraction: `uv run hune eval pipelines/example.yaml evaluation/golden.yaml`.
