#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p logs
uv run --no-project --python 3.11 --with-requirements requirements.txt \
  -m unittest discover -s tests -v 2>&1 | tee logs/tests.log
