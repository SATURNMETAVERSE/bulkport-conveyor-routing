#!/bin/bash -l
# Re-planning after a disruption (run_replan.py): a conveyor breakdown or a late vessel in the middle of the
# optimal plan of CP-SAT (seed 1); CP-SAT on the interval model (3 seeds) against CPLEX 20.1 on the per-hour
# MILP. 8 threads, 32 GB, 10 minutes per run. One run per line of slurm/tasks/replanning.txt:
# "<routes> <sheet> <kind> <method> <seed>". Submit from the repository root:
#   sbatch --array=1-$(wc -l < slurm/tasks/replanning.txt)%20 slurm/replan_job.sh
# Add -A <account> and -p <partition> to sbatch if your cluster needs them.
#SBATCH --job-name=bulkport-replan
#SBATCH --cpus-per-task=8
#SBATCH --mem=32G
#SBATCH --time=01:00:00
#SBATCH --output=slurm/logs/%x_%A_%a.out

cd "${SLURM_SUBMIT_DIR:-.}"
export BULKPORT_TMP=$(mktemp -d "${TMPDIR:-/tmp}/bulkport_${SLURM_JOB_ID:-x}_XXXXXX")
trap 'rm -rf "$BULKPORT_TMP"' EXIT
trap 'exit 143' TERM INT

PY=${PY:-python3}
DATA=${DATA:-data/m69nbt37tz-1}
CPLEX=${CPLEX:-$(command -v cplex)}
REF=${REF:-results/comparison/cpsat}           # plans in force: the optimal plans of CP-SAT, seed 1
TASKS=${TASKS:-slurm/tasks/replanning.txt}
OUTROOT=${OUTROOT:-runs/replanning}
TL=${TL:-600}

read ROUTES SHEET KIND METHOD SEED <<< "$(sed -n "${SLURM_ARRAY_TASK_ID}p" "$TASKS")"
OUT=$OUTROOT/$KIND/$METHOD/$SHEET-$ROUTES-s$SEED
echo "$KIND $METHOD seed $SEED $SHEET-$ROUTES on $(hostname), $(nproc) cpus"
"$PY" src/run_replan.py --data "$DATA" --routes "$ROUTES" --sheet "$SHEET" --kind "$KIND" --method "$METHOD" \
      --seed "$SEED" --ref "$REF/$SHEET-$ROUTES-s1/solution.json" --timelimit "$TL" --cplex "$CPLEX" --out "$OUT"
