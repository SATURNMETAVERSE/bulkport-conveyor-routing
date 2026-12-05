#!/usr/bin/env bash
# Regenerate every table, every number and the figure data of the paper from results/, without any solver.
#   BULKPORT_DATA=/path/to/m69nbt37tz-1 bash analysis/make_all.sh
# The outputs go to analysis/generated/. The figures are then compiled from analysis/figures/cactus.tex
# (pdflatex) and analysis/figures/make_gantt.py.
set -euo pipefail
cd "$(dirname "$0")/.."
PY=${PY:-python3}

$PY analysis/merge_runs.py                  # results/ -> analysis/runs.csv, one row per run
$PY analysis/make_results.py                # reproduction, comparison, open instances, ablation, horizons, re-planning
$PY analysis/bounds/make_bounds.py          # LP relaxations and root bounds of the original MILP
$PY analysis/families_and_calendars.py      # per-hour rows left out one at a time, vessel calendars
$PY analysis/heuristic_comparison.py        # heuristic of Mallah et al. (2025) against the optima
$PY analysis/make_constants.py              # facts of the benchmark, sizes of the models, Table 1
$PY analysis/service_metrics.py             # service of the optimal and published plans (reads the dataset)
$PY analysis/replan_accounting.py           # movable demands and common-basis event costs (reads the dataset)
$PY analysis/figures/make_gantt.py          # Gantt chart of I14-16-55 and its numbers
echo "done: analysis/generated/"
