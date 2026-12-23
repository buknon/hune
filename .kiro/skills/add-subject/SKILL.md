---
name: add-subject
description: Add a new subject (a pack, its connectors and a pipeline) to Hune as its own package. Use when asked to follow a new topic, add a second subject, or create a hune-<subject> package.
---

# Add a subject

A subject is one package, `packages/hune-<subject>`, that depends on `hune` and is never imported by
it (ADR 0004). Follow the steps in order, and commit after each one.

1. **Decide in an ADR first.** Write `docs/adr/NNNN-<subject>.md` (see the `writing-adr` steering
   file): sources, what counts as a fact, who the publishers are, what the digest says. Wait for
   the maintainer to accept it before writing code.
2. **Create the package** by copying the layout of `packages/hune-starship`:
   `pyproject.toml` (depends on `hune>=0.6,<0.7`, hatchling, `packages = ["src/hune_<subject>"]`),
   `README.md`, `LICENSE`, `src/hune_<subject>/`, `tests/`, `pipelines/`, `examples/`. The workspace
   picks it up from `packages/*`; add it to `dependencies` and `[tool.uv.sources]` in the root
   `pyproject.toml`, then `uv sync`.
3. **Write the pack** (`pack.py`) against the `DomainPack` protocol in
   `packages/hune/src/hune/core/ports.py`: reading, rules extraction, `normalise`, merging
   tolerances, grouping, wording. Put vocabulary and publishers in a YAML file, not in code.
4. **Reuse a generic connector** (`hune.connectors.lemmy`, `page`, `replay`) when its API fits. A
   connector that only this subject can use goes in `hune_<subject>/connectors/`. A pack imports no
   connector of `hune`.
5. **Write the pipeline files**: one offline file fed by `ReplayConnector` from `examples/`, one
   live file. Components are named `package.module:Class`. Live sources set a polite
   `min_interval_seconds`.
6. **Save real responses** as examples (reduced to the fields in use, no personal data), and an
   expected digest next to them.
7. **Test** with saved responses only: pack checks, one end-to-end test that runs the offline
   pipeline and compares the digest, and an annotated file for `hune eval`. No test calls a live
   source or a model.
8. **Check**: `scripts/check.sh` must pass. Update `docs/glossary.md` if the subject adds a word, and
   the root README only if the maintainer asks.

Never edit `packages/hune` to make room for subject knowledge. If the core must change, that is a
separate change with its own ADR.
