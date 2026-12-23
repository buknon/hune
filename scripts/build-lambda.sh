#!/usr/bin/env bash
# Builds the code of the Lambda function in infra/build/lambda: Hune, the Starship pack, their
# dependencies for Linux on ARM, and the pipeline files. Needs uv. No Docker.
#
#   scripts/build-lambda.sh            for Lambda (Linux, ARM, Python 3.13)
#   scripts/build-lambda.sh --local    for this machine, to try the function before deploying
set -euo pipefail
cd "$(dirname "$0")/.."

platform=(--python-platform aarch64-manylinux2014 --python-version 3.13)
if [ "${1:-}" = "--local" ]; then platform=(); fi

rm -rf infra/build/lambda infra/build/wheels
mkdir -p infra/build/lambda/pipelines

# The two packages are installed from the wheels built here, never from a package index.
uv build --quiet --wheel --out-dir infra/build/wheels packages/hune
uv build --quiet --wheel --out-dir infra/build/wheels packages/hune-starship

# boto3 is bundled: the one of the Lambda runtime may be too old for structured outputs.
uv pip install --quiet --target infra/build/lambda --only-binary=:all: "${platform[@]}" \
  infra/build/wheels/hune-*.whl infra/build/wheels/hune_starship-*.whl "boto3>=1.42"

cp packages/hune-starship/pipelines/*.yaml infra/build/lambda/pipelines/
echo "built infra/build/lambda: $(du -sh infra/build/lambda | cut -f1)"
