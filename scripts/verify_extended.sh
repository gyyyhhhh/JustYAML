#!/usr/bin/env bash
# Run the frozen release checks first, then exercise full editing workflows.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONUTF8=1 PYTHONHASHSEED=0
if (( $# > 1 )); then
    echo "Usage: bash scripts/verify_extended.sh [trusted-prior-checkout]" >&2
    exit 2
fi
mkdir -p output
logs=$(mktemp -d "output/verification-XXXXXXXX")
printf 'Raw logs: %s\n' "$logs"

record() {
    local name=$1
    shift
    printf '\n$ %s\n' "$*"
    "$@" 2>&1 | tee "$logs/$name.log"
}

record frozen-before sha256sum -c oracle/FROZEN_SHA256.txt
record format ruff format --check src web tests scripts
record lint ruff check src web tests scripts
record complexity ruff check --select C901 --config lint.mccabe.max-complexity=6 src web
record gate bash oracle/verify_all.sh
record standalone python scripts/check_standalone.py
record wasm python scripts/check_wasm.py
record wheel python scripts/check_wheel.py
record cli python -I -S -X faulthandler scripts/check_cli.py "$@"
record wave2 python -I -S -X faulthandler scripts/check_wave2.py
record values python -I -S -X faulthandler scripts/check_values.py
if (( $# == 1 )); then
    record comparison python scripts/check_equivalence.py "$1"
    record readers python scripts/check_readers.py "$1"
fi
record edits python scripts/check_edits.py --all-values
record structures python scripts/check_structures.py --all
record replacements python scripts/check_replacements.py --all
record mutations python scripts/check_mutations.py
record workflows python scripts/bench_workflows.py
record documents python scripts/bench_documents.py
record frozen-after sha256sum -c oracle/FROZEN_SHA256.txt
printf '\nExtended checks passed. Logs: %s\n' "$logs"
