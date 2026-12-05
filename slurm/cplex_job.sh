#!/bin/bash -l
# CPLEX 20.1 on the published instances, one instance per array task (run_cplex.py): the original MILP of
# Mallah et al. (reproduction) or, with MODEL=compact or MODEL=perhour, one of our MILPs.
# Same resources as the published runs: 8 threads, 32 GB, 6-hour solver limit. Submit from the repository root:
#   sbatch --array=1-111%20 slurm/cplex_job.sh                                         # reproduction, 32 GB
#   LIST=slurm/tasks/instances_64GB.txt OUTROOT=runs/reproduction/64GB \
#     sbatch --array=1-19 --mem=64G slurm/cplex_job.sh                                 # memory failures, 64 GB
#   LIST=slurm/tasks/instances_oom.txt OUTROOT=runs/reproduction/32GB-oom EXTRA=--gzip-lp \
#     sbatch --array=1-15 slurm/cplex_job.sh                                           # no published log
#   MODEL=compact sbatch --array=1-126%20 slurm/cplex_job.sh                         # also MODEL=perhour
# Add -A <account> and -p <partition> to sbatch if your cluster needs them.
#SBATCH --job-name=bulkport-cplex
#SBATCH --cpus-per-task=8
#SBATCH --mem=32G
#SBATCH --time=06:45:00
#SBATCH --output=slurm/logs/%x_%A_%a.out

cd "${SLURM_SUBMIT_DIR:-.}"
# the LP files of the largest models take tens of GB: write them to the node's local disk
export BULKPORT_TMP=$(mktemp -d "${TMPDIR:-/tmp}/bulkport_${SLURM_JOB_ID:-x}_XXXXXX")
trap 'rm -rf "$BULKPORT_TMP"' EXIT
trap 'exit 143' TERM INT

PY=${PY:-python3}
DATA=${DATA:-data/m69nbt37tz-1}
CPLEX=${CPLEX:-$(command -v cplex)}            # CPLEX Studio 20.1: cplex/bin/<platform>/cplex
MODEL=${MODEL:-original}
if [ "$MODEL" = original ]; then
  LIST=${LIST:-slurm/tasks/instances.txt}            # the 111 instances with a published log
  OUTROOT=${OUTROOT:-runs/reproduction/32GB}
else
  LIST=${LIST:-slurm/tasks/instances_all.txt}        # all 126 instances
  OUTROOT=${OUTROOT:-runs/comparison/cplex-$MODEL}
fi

read ROUTES SHEET <<< "$(sed -n "${SLURM_ARRAY_TASK_ID}p" "$LIST")"
echo "CPLEX $MODEL $SHEET-$ROUTES on $(hostname), $(nproc) cpus"
"$PY" src/run_cplex.py --data "$DATA" --routes "$ROUTES" --sheets "$SHEET" --include-oom \
      --out "$OUTROOT/$SHEET-$ROUTES" --cplex "$CPLEX" --model "$MODEL" $EXTRA
