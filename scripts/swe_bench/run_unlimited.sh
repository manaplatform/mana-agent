#!/usr/bin/env bash
# Run the full SWE-bench Verified prediction suite with no per-instance wall clock.
# Avoids the common zsh multi-line trap where flags after a bare `runner.py` line
# are dropped and the runner silently uses the 600s built-in default.
#
# Usage:
#   bash scripts/swe_bench/run_unlimited.sh --docker-image mana-agent-p0-e0:local \
#     --dataset-revision c104f840cc67f8b6eec6f759ebc8b2693d585d4a \
#     --provider "$MANA_EVAL_PROVIDER" --model "$MANA_EVAL_MODEL"
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
export MANA_SWE_BENCH_TIMEOUT="${MANA_SWE_BENCH_TIMEOUT:-0}"
exec python scripts/swe_bench/runner.py --timeout 0 --output predictions.jsonl "$@"
