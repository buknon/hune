---
inclusion: auto
name: writing-adr
description: How to write or revise an architecture decision record (ADR) in docs/adr. Use when a change takes or alters an architecture decision, or when asked to add an ADR.
---

# Writing an ADR

1. Take the next number: `ls docs/adr` and add one. File name `NNNN-short-kebab-title.md`.
2. Title line `# ADR NNNN: <the decision, as a sentence>`, then `Status: accepted, YYYY-MM-DD.` Add
   "Not implemented." when the code does not exist yet, as ADR 0005 does.
3. Sections, in this order: `## Context` (the problem, with a source link when a fact is claimed),
   `## Decision` (numbered, bold lead sentence per point), `## Consequences`,
   `## Alternatives considered` (what was rejected and why). Add `## Left out, on purpose` or
   `## Order of work` when it helps.
4. Short sentences, plain words, English. Tables only for real comparisons.
5. Do not edit the decision of an accepted ADR to change history. Add `Revised on <date>: <what>` to
   the status line, or write a new ADR that supersedes it and say so in both.
6. When the decision affects vocabulary, update `docs/glossary.md` in the same commit.
