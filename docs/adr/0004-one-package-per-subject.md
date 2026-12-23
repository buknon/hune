# ADR 0004: One package per subject

Status: accepted, 2026-12-23. Revised the same day: no entry points.

## Context

In version 0.3, the generic code and the Starship code shared one package. The list of components, the
replay connector and the tests of the core all mentioned Starship. Nothing prevented new leaks, and
nobody could see at a glance what a second subject would have to provide.

## Decision

- `packages/hune` holds what any subject could use. `packages/hune-starship` holds the rest: its
  connectors, pack, pipelines, examples, annotated files and tests.
- A pipeline file names each component as `package.module:Class`. Entry points were tried in version
  0.4 and removed: two ways to find eight components were one too many.
- A connector goes in `hune` when its API can serve any subject, and in a subject package otherwise.
  Lemmy is generic. Launch Library 2, which only knows rocket launches, is not.
- The core is tested with a toy pack about boats in a harbour, which also serves as a model.

## Consequences

- `hune` installs, runs and passes its tests without `hune-starship`.
- A component is only usable once its package is installed. A wrong name is explained in one line.
- Recognising publishers, dates and Markdown links moved to `hune.toolkit`, because the AWS watch will
  need them. The hierarchy of places stays in the Starship pack until a second subject needs one.

## Alternative considered

Two folders in a single package: simpler to install, but the separation would rest on discipline
alone, and a subject could not be released or installed on its own.
