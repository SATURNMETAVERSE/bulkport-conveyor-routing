#!/bin/bash -l
# Longer horizons: the 36 instances of data/longer-horizons (30, 60 and 120 days), one run per line of
# slurm/tasks/horizons.txt (make_horizons.py): "<solver> <model> <seed> <instance.json>".
# 8 threads, 32 GB, 6-hour limit. Submit from the repository root:
#   sbatch --array=1-$(wc -l < slurm/tasks/horizons.txt)%20 slurm/horizons_job.sh
# Add -A <account> and -p <partition> to sbatch if your cluster needs them.
#SBATCH --job-name=bulkport-horizons
#SBATCH --cpus-per-task=8
#SBATCH --mem=32G
#SBATCH --time=08:00:00
#SBATCH --output=slurm/logs/%x_%A_%a.out

cd "${SLURM_SUBMIT_DIR:-.}"
export BULKPORT_TMP=$(mktemp -d "${TMPDIR:-/tmp}/bulkport_${SLURM_JOB_ID:-x}_XXXXXX")
trap 'rm -rf "$BULKPORT_TMP"' EXIT
trap 'exit 143' TERM INT

PY=${PY:-python3}
DATA=${DATA:-data/m69nbt37tz-1}
CPLEX=${CPLEX:-$(command -v cplex)}
CPO=${CPO:-$(command -v cpoptimizer)}
TASKS=${TASKS:-slurm/tasks/horizons.txt}
OUTROOT=${OUTROOT:-runs/longer-horizons}
TL=${TL:-21600}

read SOLVER MODEL SEED INST <<< "$(sed -n "${SLURM_ARRAY_TASK_ID}p" "$TASKS")"
NAME=$(basename "$INST" .json)
echo "$SOLVER $MODEL seed $SEED $NAME on $(hostname), $(nproc) cpus"
case $SOLVER in
  cpsat) OUT=$OUTROOT/cpsat/$NAME-s$SEED
         "$PY" src/run_cpsat.py --data "$DATA" --instance-json "$INST" --seed "$SEED" --timelimit "$TL" --workers 8 --out "$OUT" ;;
  cpo)   OUT=$OUTROOT/cpoptimizer/$NAME-s$SEED
         "$PY" src/run_cpo.py --data "$DATA" --instance-json "$INST" --seed "$SEED" --timelimit "$TL" --workers 8 --cpo "$CPO" --out "$OUT" ;;
  cplex) OUT=$OUTROOT/cplex-$MODEL/$NAME
         "$PY" src/run_cplex_one.py --data "$DATA" --instance-json "$INST" --model "$MODEL" --timelimit "$TL" --cplex "$CPLEX" --out "$OUT" ;;
  *)     echo "unknown solver $SOLVER"; exit 1 ;;
esac
rc=$?
if [ ! -f "$OUT/result.json" ]; then           # killed (137 = out of memory): keep a record of the run
  mkdir -p "$OUT"
  echo "{\"instance\": \"$NAME\", \"solver\": \"$SOLVER\", \"model\": \"$MODEL\", \"seed\": $SEED, \"status\": \"NO_RESULT\", \"exit_code\": $rc, \"host\": \"$(hostname)\", \"slurm\": \"${SLURM_ARRAY_JOB_ID}_${SLURM_ARRAY_TASK_ID}\"}" > "$OUT/result.json"
fi
