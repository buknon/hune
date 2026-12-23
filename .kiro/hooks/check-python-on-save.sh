#!/usr/bin/env bash
# PostFileSave hook: lint and format-check the saved Python file, then run the test suite (about 3 s).
# The file path comes from the first argument, or from the JSON event on stdin when the argument is
# empty or still a template. Output goes to the agent: exit 0 adds stdout, any other code sends stderr.
set -uo pipefail
cd "$(git rev-parse --show-toplevel)" || exit 1

file="${1:-}"
if [[ -z "$file" || "$file" == *"{{"* ]]; then
  file=$(grep -oE '"(file_path|filePath|path)"[[:space:]]*:[[:space:]]*"[^"]+"' | head -n1 |
    sed -E 's/.*:[[:space:]]*"(.*)"/\1/')
fi
[[ "$file" == *.py ]] || exit 0

status=0
uv run --no-sync ruff check "$file" || status=1
uv run --no-sync ruff format --check "$file" || status=1
if [[ $status -eq 0 ]]; then
  uv run --no-sync pytest -q -x || status=1
fi
if [[ $status -ne 0 ]]; then
  echo "check-python-on-save: fix the findings above, then run scripts/check.sh" >&2
fi
exit $status
