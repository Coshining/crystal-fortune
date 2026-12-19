#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p logs
exec uv run --no-project --python 3.11 --with-requirements requirements.txt -m fortune.automation.notify
