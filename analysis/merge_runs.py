"""Merge every run of results/ into one table, analysis/runs.csv, one row per run, and print a summary per
experiment: runs, statuses, plans the checker rejects, and objectives that differ from the checker's cost.

  python analysis/merge_runs.py [--results results] [--out analysis/runs.csv]

status: OPT (proven optimal), FEAS (stopped at the time limit with a plan), OOM (out of memory, or stopped by
the memory pre-check), NO_SOLUTION, NO_RESULT (the job was killed), NO_SCENARIO (re-planning: the event does
not apply). checker_obj is the cost of the plan recomputed by the independent checker. solver, solver_version,
threads, time_limit (s) and mem_limit_gb give the settings of the run: from its record when it stores them, else
those of its experiment (Slurm scripts). Peak memory is not recorded per run; a run is out of memory when the
memory estimate stops it before solving (status OOM) or the scheduler kills it (exit code 137). k is the horizon
multiplier of the longer-horizon instances (I1-8x2-55: k = 2); calendar is the vessel calendar of the calendar
variants (I14-16c3-55: c3), empty for the published calendar.
"""
import argparse
import collections
import csv
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)

# folder of results/ -> (experiment, method)
FOLDERS = {
    "reproduction/32GB": ("reproduction-32GB", "cplex-original"),
    "reproduction/64GB": ("reproduction-64GB", "cplex-original"),
    "reproduction/32GB-oom": ("reproduction-32GB-oom", "cplex-original"),
    "comparison/cplex-compact": ("comparison", "cplex-compact"),
    "comparison/cplex-perhour": ("comparison", "cplex-perhour"),
    "comparison/cpoptimizer": ("comparison", "cpoptimizer"),
    "comparison/cpsat": ("comparison", "cpsat"),
    "ablation/cpsat-original": ("ablation", "cpsat-original"),
    "ablation/cpsat-compact": ("ablation", "cpsat-compact"),
    "ablation/cpsat-perhour": ("ablation", "cpsat-perhour"),
    "longer-horizons/cpsat": ("longer-horizons", "cpsat"),
    "longer-horizons/cpoptimizer": ("longer-horizons", "cpoptimizer"),
    "longer-horizons/cplex-compact": ("longer-horizons", "cplex-compact"),
    "longer-horizons/cplex-original": ("longer-horizons", "cplex-original"),
    "longer-horizons/cplex-perhour": ("longer-horizons", "cplex-perhour"),
    "replanning/breakdown/cpsat": ("replanning-breakdown", "cpsat"),
    "replanning/breakdown/cplex-perhour": ("replanning-breakdown", "cplex-perhour"),
    "replanning/delay/cpsat": ("replanning-delay", "cpsat"),
    "replanning/delay/cplex-perhour": ("replanning-delay", "cplex-perhour"),
    "leave-one-out/cplex-perhour-no-tardiness": ("leave-one-out", "cplex-perhour-no-tardiness"),
    "leave-one-out/cplex-perhour-no-links": ("leave-one-out", "cplex-perhour-no-links"),
    "leave-one-out/cplex-perhour-no-windows": ("leave-one-out", "cplex-perhour-no-windows"),
    "calendars/cpsat": ("calendars", "cpsat"),
    "calendars/cplex-compact": ("calendars", "cplex-compact"),
    "calendars/cplex-perhour": ("calendars", "cplex-perhour"),
}

FIELDS = ["experiment", "method", "folder", "instance", "base", "network", "k", "calendar", "seed", "kind", "status", "obj",
          "bound", "time", "build_sec", "run_sec", "checker_obj", "n_issues", "obj_mismatch", "exit_code",
          "unserved", "paper_status", "paper_obj", "paper_solve_sec", "same_optimum_as_paper", "obj_match",
          "first_incumbent_match", "cplex_first_incumbent", "paper_first_incumbent", "rows", "cols", "nnz",
          "ref_obj", "delta_cost", "t0", "n_frozen", "transports_changed", "service_changed", "time_to_best",
          "n_solutions", "host", "cpu", "solver", "solver_version", "threads", "time_limit", "mem_limit_gb"]
# settings of each experiment, for the records that do not store them (see the Slurm scripts)
TIME_LIMIT = {"leave-one-out": 3600, "calendars": 3600, "replanning-breakdown": 600, "replanning-delay": 600}
VERSION = {"CPLEX": "20.1.0.0", "CP-SAT": "OR-Tools 9.15", "CP Optimizer": "20.1.0.0"}


def status(r):
    s = r.get("status")
    if not s:                                     # run_cplex.py records: read the CPLEX status text
        t = (r.get("cplex_status_text") or "").lower()
        s = ("OUT_OF_MEMORY" if r.get("cplex_out_of_memory") else "OPTIMAL" if "optimal" in t
             else "FEASIBLE" if r.get("cplex_obj") is not None else "NO_RESULT")
    s = str(s).upper()
    return {"MEMORY_LIMIT": "OOM", "MEM_LIMIT": "OOM", "OUT_OF_MEMORY": "OOM", "OPTIMAL": "OPT",
            "FEASIBLE": "FEAS", "TIME_LIMIT": "FEAS"}.get(s, s)


def first(r, *keys):
    for k in keys:
        if r.get(k) is not None:
            return r[k]
    return None


def row_of(r, folder, exp, method, run_name):
    inst = r.get("instance") or re.sub(r"-s\d+$", "", run_name)
    m = re.match(r"(I\d+-\d+)(?:x(\d+))?(?:c(\d+))?-(\d+)$", inst)
    seed = r.get("seed")
    if seed is None:
        ms = re.search(r"-s(\d+)$", run_name)
        seed = int(ms.group(1)) if ms else 0
    obj = first(r, "obj", "cplex_obj")
    chk = r.get("checker_obj")
    issues = r.get("checker_issues", r.get("issues"))
    n_issues = r.get("n_issues", len(issues) if isinstance(issues, list) else None)
    mism = (None if obj is None or chk is None
            else int(abs(float(obj) - float(chk)) > 1e-6 * max(1.0, abs(float(obj)))))
    row = {"experiment": exp, "method": method, "folder": folder, "instance": inst, "base": m.group(1),
           "network": int(m.group(4)), "k": int(m.group(2) or 1),
           "calendar": f"c{m.group(3)}" if m.group(3) else "", "seed": seed, "kind": r.get("kind", ""),
           "status": status(r), "obj": obj, "bound": first(r, "bound", "cplex_bound"),
           "time": first(r, "wall_sec", "cplex_solve_sec", "solve_sec"),
           "build_sec": r.get("build_sec"), "run_sec": r.get("run_sec"), "checker_obj": chk,
           "n_issues": n_issues, "obj_mismatch": mism, "exit_code": r.get("exit_code"),
           "rows": first(r, "rows", "cplex_model_rows", "cons"), "cols": first(r, "cols", "cplex_model_cols", "vars"),
           "nnz": first(r, "nnz", "cplex_model_nnz")}
    solver = "CPLEX" if method.startswith("cplex") else "CP Optimizer" if method.startswith("cpoptimizer") else "CP-SAT"
    row.update({"solver": solver,
                "solver_version": first(r, "cplex_version", "solver_version") or VERSION[solver],
                "threads": first(r, "cplex_threads", "threads", "workers") or 8,
                "time_limit": int(float(first(r, "timelimit") or TIME_LIMIT.get(exp, 21600))),
                "mem_limit_gb": 64 if exp == "reproduction-64GB" else 32})
    for k in FIELDS:
        if k not in row:
            row[k] = r.get(k)
    return row


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--results", default=os.path.join(REPO, "results"))
    ap.add_argument("--out", default=os.path.join(HERE, "runs.csv"))
    a = ap.parse_args()
    rows = []
    for folder, (exp, method) in FOLDERS.items():
        base_dir = os.path.join(a.results, folder)
        if not os.path.isdir(base_dir):
            print("missing folder", folder)
            continue
        for name in sorted(os.listdir(base_dir)):
            p = os.path.join(base_dir, name, "result.json")
            if os.path.exists(p):
                rows.append(row_of(json.load(open(p)), folder, exp, method, name))
    with open(a.out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)

    by = collections.defaultdict(list)
    for r in rows:
        by[(r["experiment"], r["method"])].append(r)
    print(f"{len(rows)} runs in {a.out}")
    print("experiment / method: runs | statuses | plans the checker rejects | objective mismatches")
    for key in sorted(by):
        R = by[key]
        st = collections.Counter(r["status"] for r in R)
        print(f"{key[0]:21s} {key[1]:15s} {len(R):4d} | " + " ".join(f"{k} {v}" for k, v in st.most_common())
              + f" | {sum(1 for r in R if r['n_issues'])} | {sum(1 for r in R if r['obj_mismatch'])}")


if __name__ == "__main__":
    main()
