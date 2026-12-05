#!/bin/bash -l
# Ablation: CP-SAT on one of the time-indexed MILPs (run_milp_cpsat.py), the 126 published instances x 3 seeds,
# seed 1 on every instance first. 8 workers, 32 GB, 6-hour limit. Submit from the repository root:
#   MODEL=original sbatch --array=1-378%20 slurm/ablation_job.sh       # also MODEL=compact, MODEL=perhour
#   MODEL=original sbatch --array=1-126%20 slurm/ablation_job.sh       # seed 1 only
# Add -A <account> and -p <partition> to sbatch if your cluster needs them.
#SBATCH --job-name=bulkport-ablation
#SBATCH --cpus-per-task=8
#SBATCH --mem=32G
#SBATCH --time=07:30:00
#SBATCH --output=slurm/logs/%x_%A_%a.out

cd "${SLURM_SUBMIT_DIR:-.}"
PY=${PY:-python3}
DATA=${DATA:-data/m69nbt37tz-1}
LIST=${LIST:-slurm/tasks/instances_all.txt}
MODEL=${MODEL:-original}
TL=${TL:-21600}
OUTROOT=${OUTROOT:-runs/ablation/cpsat-$MODEL}

N=$(wc -l < "$LIST")
i=$((SLURM_ARRAY_TASK_ID - 1))
SEED=$((i / N + 1)); LINE=$((i % N + 1))
read ROUTES SHEET <<< "$(sed -n "${LINE}p" "$LIST")"
OUT="$OUTROOT/$SHEET-$ROUTES-s$SEED"
echo "CP-SAT on the $MODEL MILP, $SHEET-$ROUTES seed $SEED on $(hostname), $(nproc) cpus"
"$PY" src/run_milp_cpsat.py --data "$DATA" --routes "$ROUTES" --sheets "$SHEET" --model "$MODEL" \
      --seed "$SEED" --workers 8 --timelimit "$TL" --out "$OUT"
rc=$?
if [ ! -f "$OUT/result.json" ]; then           # killed (137 = out of memory): keep a record of the run
  mkdir -p "$OUT"
  echo "{\"instance\": \"$SHEET-$ROUTES\", \"solver\": \"cpsat-on-milp\", \"model\": \"$MODEL\", \"seed\": $SEED, \"status\": \"NO_RESULT\", \"exit_code\": $rc, \"host\": \"$(hostname)\", \"slurm\": \"${SLURM_ARRAY_JOB_ID}_${SLURM_ARRAY_TASK_ID}\"}" > "$OUT/result.json"
fi
