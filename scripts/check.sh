#!/usr/bin/env bash
# Every check, in one command. Run it before a commit; CodeBuild runs the same (buildspec.yml).
# Needs uv. The checks of the AWS stack (bootstrap/ and infra/) run when terraform is installed.
set -euo pipefail
cd "$(dirname "$0")/.."

uv sync --quiet
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .
uv run --no-sync pyright --project pyproject.toml
uv run --no-sync pytest -q
# Known vulnerabilities in what is installed. The two local packages are not on an index.
uv export --quiet --no-emit-workspace --no-hashes -o /tmp/hune-requirements.txt
uv run --no-sync pip-audit --disable-pip --no-deps -r /tmp/hune-requirements.txt

if command -v terraform >/dev/null; then
  # CodeBuild hands TF_VAR_* to the deployment (bootstrap/build.tf). `terraform test` would read them
  # as variables and see the real settings instead of its own, so they stay out of the checks.
  for name in $(compgen -e | grep '^TF_VAR_' || true); do unset "$name"; done
  for folder in bootstrap infra; do
    terraform -chdir=$folder fmt -check -recursive
    terraform -chdir=$folder init -backend=false -input=false >/dev/null
    terraform -chdir=$folder validate
    terraform -chdir=$folder test # providers are mocked: no AWS account is needed
  done
elif [ -n "${CODEBUILD_BUILD_ID:-}" ]; then
  echo "terraform is not installed, and CodeBuild must not deploy without checking the stack" >&2
  exit 1
else
  echo "terraform is not installed: the AWS stack was not checked"
fi
