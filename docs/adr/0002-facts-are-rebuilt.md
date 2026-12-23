# ADR 0002: Facts are rebuilt from immutable raw items

Status: accepted, 2026-12-22. Revised on 2026-12-23: archive, cache key.

## Context

The community thread is edited after publication, prompts will change, and sources contradict each
other. Updating stored facts in place would make each of these cases hard to correct.

## Decision

- Every version of every source document is kept, and never modified.
- Facts are computed on demand from the versions known at a given time.
- A digest is the difference between the facts known at two times.
- Only the latest version of a document counts. An edit replaces what the document used to say.
- Extraction by a model, the only expensive step, is kept per segment of text. Its key is computed
  from the model, the prompt and the schema: changing any of them extracts again. Extraction by
  rules is free and is never kept.
- A delivered digest is archived with its view and the versions that produced it (ADR 0007).

An edit replaces the events its document used to report: a removed line becomes a retraction. States,
such as a target date, keep their successive values.

## Consequences

- Facts can be rebuilt as of any past date, and a new prompt can be replayed on the whole history.
  The result follows the current code and vocabulary: what a reader was actually told is in the
  archive, not in a replay.
- There is no facts database at this stage. On AWS, DynamoDB will hold a copy meant for reading, which
  can be deleted and rebuilt from S3.
- Rebuilding reads the whole history. This is fine for a few thousand documents, and will need a
  starting snapshot beyond that.
