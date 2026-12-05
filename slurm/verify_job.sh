#!/bin/bash -l
# Check saved plans against every row of the original MILP (verify_solutions.py): one array task per instance,
# all the plans of that instance in one pass. One core each. ROOTS = the folders of runs to check.
#   ROOTS="runs/comparison/cpsat" sbatch --array=1-126%30 slurm/verify_job.sh
#   python src/verify_solutions.py runs/comparison/cpsat --merge          # afterwards: one CSV
# Add -A <account> and -p <partition> to sbatch if your cluster needs them.
#SBATCH --job-name=bulkport-verify
#SBATCH --cpus-per-task=1
#SBATCH --mem=8G
#SBATCH --time=1-00:00:00
#SBATCH --output=slurm/logs/%x_%A_%a.out

cd "${SLURM_SUBMIT_DIR:-.}"
PY=${PY:-python3}
DATA=${DATA:-data/m69nbt37tz-1}
LIST=${LIST:-slurm/tasks/instances_all.txt}
ROOTS=${ROOTS:-runs/comparison/cpsat}
read ROUTES SHEET <<< "$(sed -n "${SLURM_ARRAY_TASK_ID}p" "$LIST")"
for R in $ROOTS; do
  [ -d "$R" ] && "$PY" src/verify_solutions.py "$R" --data "$DATA" --only "$SHEET-$ROUTES"
done
