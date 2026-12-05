"""Copy the runs of the Slurm jobs (folder runs/) into results/, the folder the analysis reads.

  python analysis/collect_runs.py [--runs runs] [--results results] [--data DATA]

Each job writes one folder per run under runs/, in the layout of results/ (runs/comparison/cpsat/I1-8-55-s1,
runs/leave-one-out/cplex-perhour-no-links/I1-8-55, ...). For each run this copies result.json and solution.json.
The runs of run_cplex.py keep their record in results.jsonl and their plan as a CPLEX solution file (sols/*.sol)
with its variable map (models/*.map.json): the record becomes result.json, the plan is decoded into
solution.json, and the checker recomputes its cost, which must equal the stored checker_obj. The CPLEX log of each
run is kept, gzipped, as cplex.log.gz (analysis/families_and_calendars.py reads its root bounds).

The LP relaxations, runs/lp/<instance>/lp_<variant>.csv, are added to results/bounds/lp_<variant>.csv for the
benchmark instances and to results/calendars/bounds/lp_<variant>.csv for the calendar variants (names such as
I14-16c3-55). An instance already in a file keeps its row.
"""
import argparse
import csv
import gzip
import json
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(REPO, "src"))

import paths  # noqa: E402

CALENDAR = re.compile(r"^I\d+-\d+c\d+-\d+$")
LP_FIELDS = ["instance", "lp_status", "lp_obj", "lp_sec"]


def decode_cplex(run_dir, name, rec, data):
    """The plan of a run_cplex.py run, from its .sol file and variable map; None if there is no plan."""
    import bulkport as bp
    import milp_original as mo
    from run_cplex import read_sol
    sol_path = os.path.join(run_dir, "sols", name + ".sol")
    map_path = os.path.join(run_dir, "models", name + ".map.json")
    if not (os.path.exists(sol_path) and os.path.exists(map_path)) or rec.get("cplex_obj") is None:
        return None
    sheet, n = name.rsplit("-", 1)
    xlsx = paths.xlsx_path(data, int(n))
    inst, rd = bp.load_instance(xlsx, sheet), bp.load_routes(xlsx)
    sol = mo.decode(read_sol(sol_path), json.load(open(map_path)), rd["routes"], inst)
    cost = bp.check_solution(inst, rd, sol)["obj"]
    stored = rec.get("checker_obj")
    if stored is not None and abs(cost - stored) > 1e-4 * max(1.0, abs(stored)):
        raise SystemExit(f"{run_dir}: the decoded plan costs {cost}, the run stored checker_obj {stored}")
    return sol


def copy_log(src, dst_dir):
    """Keep the CPLEX log of a run as cplex.log.gz."""
    with open(src, errors="replace") as f, gzip.open(os.path.join(dst_dir, "cplex.log.gz"), "wt") as g:
        g.write(f.read())


def add_lp_rows(path, rows):
    """Append the rows of instances not yet in the file; returns how many were added."""
    have = set()
    if os.path.exists(path):
        have = {r["instance"] for r in csv.DictReader(open(path))}
    new = [r for r in rows if r["instance"] not in have]
    if new:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        write_header = not os.path.exists(path)
        with open(path, "a", newline="") as f:
            w = csv.DictWriter(f, fieldnames=LP_FIELDS)
            if write_header:
                w.writeheader()
            w.writerows({k: r[k] for k in LP_FIELDS} for r in new)
    return len(new)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--runs", default=os.path.join(REPO, "runs"))
    ap.add_argument("--results", default=os.path.join(REPO, "results"))
    ap.add_argument("--data", default=paths.DATA, help="folder m69nbt37tz-1 of the dataset")
    a = ap.parse_args()
    counts = {}
    for root, dirs, files in os.walk(a.runs):
        dirs.sort()
        rel = os.path.relpath(root, a.runs)
        if rel.split(os.sep)[0] == "lp":
            continue
        group, name = os.path.dirname(rel), os.path.basename(rel)
        dst = os.path.join(a.results, rel)
        if "result.json" in files:
            os.makedirs(dst, exist_ok=True)
            shutil.copy2(os.path.join(root, "result.json"), dst)
            plan = "solution.json" in files
            if plan:
                shutil.copy2(os.path.join(root, "solution.json"), dst)
            if "cplex.log" in files:                                      # run_cplex_one.py
                copy_log(os.path.join(root, "cplex.log"), dst)
        elif "results.jsonl" in files:
            recs = [json.loads(line) for line in open(os.path.join(root, "results.jsonl")) if line.strip()]
            if len(recs) != 1:
                raise SystemExit(f"{root}: {len(recs)} records in results.jsonl, expected 1")
            os.makedirs(dst, exist_ok=True)
            json.dump(recs[0], open(os.path.join(dst, "result.json"), "w"))
            sol = decode_cplex(root, recs[0]["instance"], recs[0], a.data)
            plan = sol is not None
            if plan:
                json.dump(sol, open(os.path.join(dst, "solution.json"), "w"))
            log = os.path.join(root, "logs", recs[0]["instance"] + ".log")   # run_cplex.py
            if os.path.exists(log):
                copy_log(log, dst)
        else:
            continue
        dirs[:] = []                                  # a run folder holds no other runs
        runs, plans = counts.get(group, (0, 0))
        counts[group] = (runs + 1, plans + int(plan))
    for group in sorted(counts):
        print(f"{group:42s} {counts[group][0]:4d} runs, {counts[group][1]:4d} plans")

    lp_dir = os.path.join(a.runs, "lp")
    if os.path.isdir(lp_dir):
        by_file = {}
        for name in sorted(os.listdir(lp_dir)):
            for fn in sorted(os.listdir(os.path.join(lp_dir, name))):
                if fn.startswith("lp_") and fn.endswith(".csv"):
                    out = os.path.join(a.results, "calendars", "bounds", fn) if CALENDAR.match(name) \
                        else os.path.join(a.results, "bounds", fn)
                    by_file.setdefault(out, []).extend(csv.DictReader(open(os.path.join(lp_dir, name, fn))))
        for out in sorted(by_file):
            print(f"{os.path.relpath(out, a.results):42s} {add_lp_rows(out, by_file[out]):4d} rows added")


if __name__ == "__main__":
    main()
