#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p logs
if [[ ${GITHUB_ACTIONS:-} == true ]]; then
  set -- --period "${REPORT_PERIOD:-daily}" --output outbox
  if [[ -n ${REPORT_DATE:-} ]]; then set -- "$@" --date "$REPORT_DATE"; fi
fi
if [[ ${GITHUB_ACTIONS:-} == true && ${SETTLE_SCHEDULE:-} == true ]]; then
  exec uv run --no-project --python 3.11 --with-requirements requirements.txt \
    python scripts/settle_schedule.py "${SCHEDULE_DEADLINE:-}"
fi
exec uv run --no-project --python 3.11 --with-requirements requirements.txt -m fortune "$@"
