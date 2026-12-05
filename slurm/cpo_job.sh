#!/bin/bash -l
# IBM CP Optimizer 20.1 on the interval model, the 126 published instances x 3 seeds (run_cpo.py).
# 8 workers, 32 GB, 6-hour limit. Seed 1 on every instance first, then seeds 2 and 3. Submit from the root:
#   sbatch --array=1-378%20 slurm/cpo_job.sh
# Add -A <account> and -p <partition> to sbatch if your cluster needs them.
#SBATCH --job-name=bulkport-cpo
#SBATCH --cpus-per-task=8
#SBATCH --mem=32G
#SBATCH --time=06:30:00
#SBATCH --output=slurm/logs/%x_%A_%a.out

cd "${SLURM_SUBMIT_DIR:-.}"
PY=${PY:-python3}
DATA=${DATA:-data/m69nbt37tz-1}
CPO=${CPO:-$(command -v cpoptimizer)}          # CPLEX Studio 20.1: cpoptimizer/bin/<platform>/cpoptimizer
LIST=${LIST:-slurm/tasks/instances_all.txt}
TL=${TL:-21600}
OUTROOT=${OUTROOT:-runs/comparison/cpoptimizer}

N=$(wc -l < "$LIST")
i=$((SLURM_ARRAY_TASK_ID - 1))
SEED=$((i / N + 1)); LINE=$((i % N + 1))
read ROUTES SHEET <<< "$(sed -n "${LINE}p" "$LIST")"
OUT="$OUTROOT/$SHEET-$ROUTES-s$SEED"
echo "CP Optimizer $SHEET-$ROUTES seed $SEED on $(hostname), $(nproc) cpus"
"$PY" src/run_cpo.py --data "$DATA" --routes "$ROUTES" --sheets "$SHEET" --seed "$SEED" \
      --workers 8 --timelimit "$TL" --cpo "$CPO" --out "$OUT"
rc=$?
if [ ! -f "$OUT/result.json" ]; then           # killed (137 = out of memory): keep a record of the run
  mkdir -p "$OUT"
  echo "{\"instance\": \"$SHEET-$ROUTES\", \"solver\": \"cpoptimizer\", \"model\": \"interval\", \"seed\": $SEED, \"status\": \"NO_RESULT\", \"exit_code\": $rc, \"host\": \"$(hostname)\", \"slurm\": \"${SLURM_ARRAY_JOB_ID}_${SLURM_ARRAY_TASK_ID}\"}" > "$OUT/result.json"
fi
