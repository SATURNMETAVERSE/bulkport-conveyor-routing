#!/bin/bash -l
# CP-SAT on the interval model, the 126 published instances x 3 seeds, one run per array task (run_cpsat.py).
# 8 workers, 32 GB, 6-hour limit. Submit from the repository root:
#   sbatch --array=1-378%30 slurm/cpsat_job.sh
# Add -A <account> and -p <partition> to sbatch if your cluster needs them.
#SBATCH --job-name=bulkport-cpsat
#SBATCH --cpus-per-task=8
#SBATCH --mem=32G
#SBATCH --time=06:15:00
#SBATCH --output=slurm/logs/%x_%A_%a.out

cd "${SLURM_SUBMIT_DIR:-.}"
PY=${PY:-python3}
DATA=${DATA:-data/m69nbt37tz-1}
LIST=${LIST:-slurm/tasks/instances_all.txt}
SEEDS=${SEEDS:-3}
TL=${TL:-21600}
OUTROOT=${OUTROOT:-runs/comparison/cpsat}

i=$((SLURM_ARRAY_TASK_ID - 1))
LINE=$((i / SEEDS + 1)); SEED=$((i % SEEDS + 1))
read ROUTES SHEET <<< "$(sed -n "${LINE}p" "$LIST")"
echo "CP-SAT $SHEET-$ROUTES seed $SEED on $(hostname), $(nproc) cpus"
"$PY" src/run_cpsat.py --data "$DATA" --routes "$ROUTES" --sheets "$SHEET" --seed "$SEED" \
      --timelimit "$TL" --workers 8 --out "$OUTROOT/$SHEET-$ROUTES-s$SEED"
