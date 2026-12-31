# ADR 0007: A run never stops on one bad input, and says what it skipped

Status: accepted, 2026-12-23. Revised on 2026-12-24: a runaway segment is shown but keeps exit code 0.
Revised on 2026-12-25: what a run could not read is announced once it is read.
Revised on 2026-12-31: the archived view names the runaway segments apart from the postponed ones.

## Context

The pipeline is meant to run once a day with nobody watching. A review of version 0.4 showed that a
single malformed document, an incomplete answer of the model or a half-written file stopped every
later digest until someone deleted a file by hand. A missed run lost a day without a sign, and a
correction that arrived more than three days late was hidden.

## Decision

**1. Each failure is contained at the smallest level that can fail.**

| What fails | What happens | Where it shows |
|---|---|---|
| a source | the other sources are read | warning in the digest, exit code 2 |
| a source that answers with nothing | read as a success, but flagged | warning in the digest, exit code 2 |
| a stored file that cannot be read | set aside, named by its path | warning in the digest, exit code 2 |
| a document the pack cannot read | set aside, named by its address | same |
| a segment the extractor fails on | set aside, tried again at the next run | same |
| a draft the pack cannot check | rejected and counted | foot of the digest |

Only the latest revision of a document is read, so a document fixed by its author unblocks itself.

**2. Files are written whole.** Each write goes to a temporary file, then is renamed. Two runs at the
same time are not supported, but they cannot corrupt the store: the same revision stored twice counts
once.

**3. Each collection leaves a report**, kept in `runs/`: for each source, its status and the number of
documents seen, written and removed. A digest written later, by another process, reads it.

**4. Each delivered digest is archived** in `digests/`, with the view it was rendered from and the
versions of the pack and of the extractor. The next digest starts where the last one stopped, so a
missed run is caught up by the following one.

**5. Corrections are always shown**, however old the fact: a retraction, or a change of what a line
says. A fact that leaves while a contradicting one arrives on the same subject and day is shown as one
correction, with both versions.

**6. Exit codes**: 0 when everything was read, 2 when the result is partial, 1 when the command
failed. Each run prints one line of JSON on the error output: sources, counts, what was set aside,
calls and tokens of the extractor, duration.

**7. What depends on where the pipeline runs comes from the environment**: `HUNE_DATA_DIR`,
`HUNE_CONTACT`, `HUNE_LOG_LEVEL`. A pipeline file that calls a live source without a contact is
refused.

**Revised on 2026-12-24.** A segment whose answer is cut at the output ceiling (a runaway) is shown
in the digest and counted in the summary, like a postponed one. Unlike a postponed one, it does not
make the run partial: the exit code stays 0, because a segment that always runs away would otherwise
keep every run at 2 until the ceiling is raised. See ADR 0010.

**Revised on 2026-12-25.** Point 4 was not enough for a segment that got no answer (postponed, failed or
runaway). The next digest rebuilt the facts "before" with the extractions made since, so the segment was
known on both sides and its facts were never announced. Two rules now hold:

- The archived view lists the segments without an answer (`unread_segments`). The next digest leaves
  them out of what was known "before", so their facts are new the first time they are read.
- The most recently collected documents are read first, so that a backlog under a ceiling of calls does
  not delay the news.

**Revised on 2026-12-31.** `unread_segments` holds fingerprints only and does not tell a runaway from a
postponed segment. The archived view now also lists `runaway_segments`: for each, the fingerprint, the
source, the URL, the document and revision, and the ceiling it ran at. The digest is unchanged (a count).

## Consequences

- A digest can be incomplete, and always says so. "Rien de nouveau" no longer means "nothing read".
- A digest asked with `--since` is a one-off: it is not archived and does not move the mark.
- A fact read late follows the usual rule of the digest: beyond three days before the period, an event
  is counted and not listed. A late reading can also change the sentence of a known fact, and then
  shows as a correction.
- After a change of model, prompt or schema, a segment already announced and then postponed is
  announced a second time when it is read again.
- Archives written before the revision have no such list: what they left unread stays silent.
- A segment that always fails costs one call per run. The extractor has a ceiling of calls per run:
  beyond it, the remaining text waits for the next run, and the digest counts it.
- A source that publishes its full list (Starship Desk) is compared with what was stored: a missing
  document is removed. An empty answer removes nothing.
- The store is a local folder or an S3 bucket, behind one interface of four operations (ADR 0008).
