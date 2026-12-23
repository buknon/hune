---
inclusion: fileMatch
fileMatchPattern: ["packages/**/*.py", "packages/**/*.yaml", "scripts/*.sh"]
---

# Python code rules

- Python 3.12 or later, line length 100, ruff rules `E F I B UP SIM RUF`, pyright on `src/`. Run
  `uv run --no-sync ruff check . && uv run --no-sync ruff format --check .` while editing, and
  `scripts/check.sh` before committing.
- The core knows no subject, no source and no output format. It has three extension points:
  connector, domain pack and renderer (ADR 0001). A pack imports no connector of the generic package.
- A pipeline file names each component as `package.module:Class`. No entry points, no registry
  (ADR 0004).
- A connector goes in `hune` when its API can serve any subject, and in a subject package otherwise.
- Facts are rebuilt from immutable raw items (ADR 0002): never update stored data in place.
- Reliability is rated by publisher, never by how many sources repeat a fact (ADR 0003).
- A run never stops on one bad input: contain each failure at the smallest level, count it, report it
  and exit with code 2 (ADR 0007). Files are written whole (temporary file, then rename).
- What depends on where it runs comes from the environment: `HUNE_DATA_DIR`, `HUNE_CONTACT`,
  `HUNE_LOG_LEVEL`.
- Tests: the core is tested with the toy pack (`packages/hune/tests/toy_pack.py`), subjects with
  saved responses. Tests never call a live source or a model.
