#!/bin/bash -l
# One core: the optimal plans of CP-SAT (seed 1) must satisfy every row of the per-hour and compact MILPs
# (check_perhour_rows.py). Submit from the repository root:
#   sbatch slurm/check_perhour_job.sh            -> perhour_rows_check.csv
# Add -A <account> and -p <partition> to sbatch if your cluster needs them.
#SBATCH --job-name=bulkport-check-perhour
#SBATCH --cpus-per-task=1
#SBATCH --mem=16G
#SBATCH --time=1-00:00:00
#SBATCH --output=slurm/logs/%x_%j.out

cd "${SLURM_SUBMIT_DIR:-.}"
PY=${PY:-python3}
DATA=${DATA:-data/m69nbt37tz-1}
"$PY" src/check_perhour_rows.py --data "$DATA" --cpsat-root "${CPSAT_ROOT:-results/comparison/cpsat}" \
      --out "${OUT:-perhour_rows_check.csv}"
