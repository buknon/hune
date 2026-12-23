# ADR 0001: Three extension points around a generic core

Status: accepted, 2026-12-22. Revised on 2026-12-23: components are named in full.

## Context

The first use case follows the Starship program. A second one, a watch of AWS announcements fed only
by RSS, will come later. The pipeline should serve both without a rewrite.

## Decision

The core knows neither the sources, nor the subject, nor the output format. It exposes three
extension points:

| Extension point | Knows | Ignores |
|---|---|---|
| Connector | an API and its limits | the subject |
| Domain pack | vocabulary, reading, merging and wording | HTTP, storage |
| Renderer | a format (Markdown today) | the sources |

A YAML file assembles them, naming each component as `package.module:Class`. Components stay plain
Python: there is no configuration language for extraction or merging rules, and no registry.

## Consequences

- A new subject means a new pack, and a new connector only when its source has none yet.
- Packs name the content types they can read, such as `lemmy.comment`, and know the layout of their
  payload. A pack imports no connector of the generic package.
- A connector returns batches. A source that publishes its full list says so, and the store then
  notices the documents that left it.
- The contracts are designed on one case. They stay unstable until the RSS use case runs on them.
  If that case forces a change in `core/`, change the contracts first.
- Where each component lives is decided in [ADR 0004](0004-one-package-per-subject.md).
