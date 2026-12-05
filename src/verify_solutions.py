"""Check saved plans (any solver) against every row of the original MILP of Mallah et al. All the plans of one
instance are checked in one pass over the rows. One core, no solver.

  python src/verify_solutions.py ROOT [--only I21-38-1590]   -> ROOT/verification[-INSTANCE].csv
  python src/verify_solutions.py ROOT --merge                -> ROOT/verification.csv from the per-instance files

ROOT is any folder of runs (each run is a folder with result.json and solution.json). A plan passes if it
violates no row and its objective in the MILP equals the objective that the solver reported.
"""
import argparse
import csv
import glob
import json
import os
import types
from collections import defaultdict

import bulkport as bp
import milp_check
import milp_original as mo
import paths
import scaling

FIELDS = ["run", "instance", "milp_rows_checked", "violated_rows", "solver_obj", "obj_in_milp", "pass"]


def load(data, name, instance_json):
    """Instance, routes and key of a published (I1-8-55) or longer-horizon run."""
    if instance_json:
        ns = types.SimpleNamespace(data=data, instance_json=instance_json, routes=None, sheets=None)
        inst, rd, key, _, _, _ = scaling.load_for_run(ns)
        return inst, rd, key
    scaling.set_horizon(scaling.H0)
    sheet, nr = name.rsplit("-", 1)
    xlsx = paths.xlsx_path(data, int(nr))
    return bp.load_instance(xlsx, sheet), bp.load_routes(xlsx), (sheet, int(nr))


def verify(root, data, only=None):
    groups = defaultdict(list)
    for p in sorted(glob.glob(os.path.join(root, "**", "result.json"), recursive=True)):
        folder = os.path.dirname(p)
        rec = json.load(open(p))
        sp = os.path.join(folder, "solution.json")
        if not os.path.exists(sp) or rec.get("obj") is None or (only and rec["instance"] != only):
            continue
        groups[(rec["instance"], rec.get("instance_json"))].append((folder, rec, sp))
    rows = []
    for (name, ij), runs in sorted(groups.items()):
        inst, rd, key = load(data, name, ij)
        res = milp_check.evaluate_many(mo.build, inst, rd, key, [json.load(open(sp)) for _, _, sp in runs])
        for (folder, rec, _), (n, viol, obj) in zip(runs, res):
            ok = not viol and abs(obj - rec["obj"]) <= 1e-6 * max(1, abs(rec["obj"]))
            rows.append({"run": os.path.relpath(folder, root), "instance": name, "milp_rows_checked": n,
                         "violated_rows": len(viol), "solver_obj": rec["obj"], "obj_in_milp": round(obj, 6),
                         "pass": ok})
            print(rows[-1], flush=True)
    if rows:
        write(os.path.join(root, f"verification-{only}.csv" if only else "verification.csv"), rows)
    return rows


def write(path, rows):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    bad = [r["run"] for r in rows if str(r["pass"]) != "True"]
    print(f"{path}: {len(rows) - len(bad)}/{len(rows)} plans satisfy every row of the original MILP with the "
          f"reported objective" + (f"; failing: {bad[:10]}" if bad else ""))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("root", help="folder of runs")
    ap.add_argument("--data", default=paths.DATA, help="folder m69nbt37tz-1 of the Mendeley dataset")
    ap.add_argument("--only", help="one instance, e.g. I21-38-1590")
    ap.add_argument("--merge", action="store_true", help="merge ROOT/verification-*.csv into ROOT/verification.csv")
    a = ap.parse_args()
    if a.merge:
        files = sorted(glob.glob(os.path.join(a.root, "verification-*.csv")))
        write(os.path.join(a.root, "verification.csv"), [r for f in files for r in csv.DictReader(open(f))])
    else:
        verify(a.root, a.data, a.only)


if __name__ == "__main__":
    main()
