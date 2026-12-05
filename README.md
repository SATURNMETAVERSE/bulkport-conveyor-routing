# Bulk-port belt-conveyor routing: four formulations, every run, verified optima

[![DOI](https://zenodo.org/badge/1484433598.svg)](https://doi.org/10.5281/zenodo.24856329)

This repository accompanies the paper

> M. Settati, *Formulation Matters in Bulk-Port Belt-Conveyor Routing: Interval Constraint Programming Versus
> Time-Indexed Mixed-Integer Programming*, submitted to Computers & Operations Research.

It contains the data reader, the four models (the time-indexed MILP of Mallah et al. as we rebuilt it, our compact
and per-hour MILPs, and the interval CP model), the solution checker, the instance generators, the Slurm scripts,
the record, plan and CPLEX log of every run reported in the paper, and the scripts that generate every table,
number and figure of the paper from these records.

## Contents

| Folder | What it holds |
|---|---|
| `src/` | `bulkport.py` (data reader and independent checker), `milp_original.py`, `milp_compact.py`, `milp_perhour.py` (the three MILPs, written as LP files), `cpsat_model.py` and `cpo_model.py` (the interval CP model for CP-SAT and CP Optimizer), `replan.py` (re-planning scenarios), the `run_*.py` runners, `verify_solutions.py` (a plan against every row of the original MILP), `make_horizons.py` and `make_calendars.py` (derived instances), `model_sizes.py` |
| `data/` | `published_logs.json` (the CPLEX logs published with the dataset, parsed), `longer-horizons/` (36 instances of 30, 60 and 120 days), `calendars/` (156 instances under three vessel calendars) |
| `results/` | one folder per run, by experiment and method: `result.json` (status, objective, bound, times, settings), `solution.json` (the plan), and `cplex.log.gz` for the CPLEX runs of the leave-one-out and calendar experiments; `results/bounds/` (linear relaxations), `results/checks/` (audits and model sizes) |
| `analysis/` | `runs.csv`, one row per run (3,962 runs), and the scripts that produce `analysis/generated/` |
| `slurm/` | the job scripts and task lists used on the cluster |

The dataset of Mallah et al. is not copied here. Download it from Mendeley Data
(doi:[10.17632/m69nbt37tz.1](https://doi.org/10.17632/m69nbt37tz.1), CC BY 4.0), unzip it, and either put the folder
`m69nbt37tz-1` in `data/` or set `BULKPORT_DATA=/path/to/m69nbt37tz-1`.

## Installation

Python 3.10 or later:

```
pip install -r requirements.txt
```

CP-SAT (OR-Tools), HiGHS, the checker and the analysis need nothing else. The CPLEX runs need the interactive
optimizer of IBM ILOG CPLEX Optimization Studio 20.1 (`--cplex /path/to/cplex`), and the CP Optimizer runs need
the same Studio for `docplex`.

## Reproduce a small example, check a plan, regenerate the paper

These steps take a few minutes on a laptop and need no commercial solver.

1. Solve one published instance with CP-SAT on the interval model:
   ```
   python src/run_cpsat.py --routes 55 --sheets I3-8 --seed 1 --timelimit 60 --out runs/demo/I3-8-55-s1
   ```
   `runs/demo/I3-8-55-s1/result.json` reports an optimal cost of 252, recomputed by the checker.
2. Check a plan against every row of the original MILP (any folder of runs, including those of `results/`):
   ```
   python src/verify_solutions.py runs/demo
   ```
3. Re-plan after a conveyor breakdown, with CP-SAT, or with the per-hour MILP and HiGHS:
   ```
   python src/run_replan.py --routes 55 --sheet I9-16 --kind breakdown --method cpsat --seed 1 \
       --ref results/comparison/cpsat/I9-16-55-s1/solution.json --out runs/demo/replan-cpsat
   python src/run_replan.py --routes 55 --sheet I9-16 --kind delay --method highs-perhour \
       --ref results/comparison/cpsat/I9-16-55-s1/solution.json --out runs/demo/replan-highs
   ```
4. Regenerate every table and number of the paper from `results/`:
   ```
   bash analysis/make_all.sh
   ```
   The outputs in `analysis/generated/` are those of the paper; `git diff` shows any change.
5. Run the independent checker again on all 3,499 archived plans (about 5 minutes):
   ```
   python analysis/recheck_plans.py
   ```
   It writes `results/checks/checker-recheck.csv`; every plan passes.

## From the paper to the files

| Paper | File in `analysis/generated/` | Script |
|---|---|---|
| Table 1 (networks and model sizes) | `table-bench.tex`, `constants-macros.tex` | `make_constants.py` |
| Table 3 (reproduction) | `table-repro.tex` | `make_results.py` |
| Table 4 (instances proven per network) | `summary/table-summary.tex` | `make_results.py` |
| Table 5 (the 37 open instances) | `table-open.tex` | `make_results.py` |
| Table 6 (heuristic of Mallah et al. 2025) | `table-heuristic.tex` | `heuristic_comparison.py` |
| Table 7 (service of the optimal plans) | `table-service.tex` | `service_metrics.py` |
| Table 8 (per-hour rows, bounds) | `table-families.tex`, `bounds-macros.tex` | `families_and_calendars.py`, `bounds/make_bounds.py` |
| Table 9 (vessel calendars) | `table-calendars.tex` | `families_and_calendars.py` |
| Table 10 (ablation) | `ablation/table-ablation.tex` | `make_results.py` |
| Table 11 (longer horizons) | `table-horizons.tex` | `make_results.py` |
| Table 12 (re-planning) | `table-replan.tex`, `replan-macros.tex` | `make_results.py`, `replan_accounting.py` |
| Figure 2 (instances proven over time) | `figdata/*.dat` | `make_results.py`, then `cd analysis/figures && pdflatex cactus.tex` |
| Figure 3 (Gantt chart) | `gantt.pdf`, `gantt-macros.tex` | `figures/make_gantt.py` |
| Numbers in the text | `paper-macros.tex` and the other `*-macros.tex` | as above |

`analysis/runs.csv` records, for every run, the experiment, the formulation and solver, the solver version, the
seed, the threads and the time and memory limits, the status, the objective, the bound, the build and solve
times, and the cost recomputed by the checker. Peak memory was not recorded per run: a run is out of memory when
the memory estimate stopped it before solving (status `OOM`) or when the scheduler killed it (exit code 137).

## The rebuilt original MILP

The code of Mallah et al. is not public; `src/milp_original.py` rebuilds their Rdq-routing model from their paper
and from the logs and solutions published with the data. What the paper does not state was recovered as follows
(Table 2 of our paper): the variables `x[d,q,r,t]` exist for every route and every hour, except routes with the
right source and destination but too small a capacity, which appear in no row of their model; the gap between
two qualities is 2 h for vessels and 1 h for stock demands; the parallel delay is `b = max(0, h_parallel - h)`;
the transfer time used in the non-service tardiness is the expected one rounded to 0.1 h (0.4 h for I1-14-1590 and
I4-14-1590, as their logs show). Our model has the number of columns of all 111 published logs; its number of rows
is equal on 12 instances and at most 1% (3,145 rows) larger on the others. We could not tell which rows their
implementation omits. Every one of the 102 published solutions that we substituted satisfies all our rows with
the published objective (`results/checks/published-plans-in-original-milp.csv`).

## Re-running the experiments

Each script of `slurm/` runs one experiment as a job array over a task list of `slurm/tasks/` and writes one
folder per run under `runs/<experiment>/<method>/`. The header of each script gives its `sbatch` command; add
`-A <account> -p <partition>` if your cluster needs them, and set `PY`, `DATA` and `CPLEX` to your Python, dataset
and CPLEX binary. The runs of the paper used 8 threads, 32 GB, and a solver limit of 6 hours (1 hour for the
leave-one-out and calendar experiments, 600 s for re-planning). Then

```
python analysis/collect_runs.py --runs runs      # runs/ -> results/ (decodes CPLEX plans, keeps CPLEX logs)
bash analysis/make_all.sh
```

## Licenses

The code is under the MIT license (`LICENSE`). The derived instances, the run records, the plans and the logs are
under CC BY 4.0 (`LICENSE-data`); they derive from the dataset of Mallah et al., also under CC BY 4.0. Please cite
the paper (`CITATION.cff`) and the dataset of Mallah et al. when you use them.
