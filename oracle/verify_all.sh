#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH=src PYTHONUTF8=1 PYTHONHASHSEED=0
unset PYTHONOPTIMIZE PYTEST_ADDOPTS COVERAGE_PROCESS_START COVERAGE_RCFILE
sha256sum -c oracle/FROZEN_SHA256.txt
python oracle/gate.py
sha256sum -c oracle/FROZEN_SHA256.txt
