#!/bin/bash -l
# LP relaxations with HiGHS (analysis/bounds/lp_relaxations.py), one line of the task file per array task:
# "<instance> <variants>", where the instance is published (I21-38-55) or an instance file (data/calendars/...).
# Results: runs/lp/<instance>/lp_<variant>.csv. Submit from the repository root:
#   sbatch --array=1-$(wc -l < slurm/tasks/bounds_lp.txt)%20 slurm/lp_job.sh                       # Table 6
#   TASKS=slurm/tasks/calendars_lp.txt sbatch --array=1-$(wc -l < slurm/tasks/calendars_lp.txt)%30 slurm/lp_job.sh
# Add -A <account> and -p <partition> to sbatch if your cluster needs them.
#SBATCH --job-name=bulkport-lp
#SBATCH --cpus-per-task=8
#SBATCH --mem=32G
#SBATCH --time=06:00:00
#SBATCH --output=slurm/logs/%x_%A_%a.out

cd "${SLURM_SUBMIT_DIR:-.}"
PY=${PY:-python3}
DATA=${DATA:-data/m69nbt37tz-1}
TASKS=${TASKS:-slurm/tasks/bounds_lp.txt}
OUTROOT=${OUTROOT:-runs/lp}

read INST VARIANTS <<< "$(sed -n "${SLURM_ARRAY_TASK_ID}p" "$TASKS")"
NAME=$(basename "$INST" .json)
echo "LP $VARIANTS on $NAME, $(hostname), $(nproc) cpus"
"$PY" analysis/bounds/lp_relaxations.py "$INST" --variants "$VARIANTS" --data "$DATA" --threads 8 \
      --timelimit 3600 --out-dir "$OUTROOT/$NAME"
