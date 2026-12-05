"""Run the independent checker (bulkport.check_solution, rules (R1)-(R6)) again on every archived plan.

    python analysis/recheck_plans.py [--data DIR]   -> results/checks/checker-recheck.csv

Every run folder that holds a solution.json is checked. Re-planned plans are checked on their scenario,
rebuilt from the CP-SAT plan of seed 1 as in the runs. A plan passes if the checker reports no issue and
recomputes the objective that the run recorded.
"""
import argparse
import csv
import glob
import json
import os
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(REPO, "src"))

import bulkport as bp  # noqa: E402
import paths  # noqa: E402
import replan  # noqa: E402
import scaling  # noqa: E402
import verify_solutions as vs  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default=paths.DATA, help="folder m69nbt37tz-1 of the dataset")
    a = ap.parse_args()
    cache, rows = {}, []
    for sp in sorted(glob.glob(os.path.join(REPO, "results", "**", "solution.json"), recursive=True)):
        folder = os.path.dirname(sp)
        rec = json.load(open(os.path.join(folder, "result.json")))
        sol = json.load(open(sp))
        name, ij = rec["instance"], rec.get("instance_json")
        if ij:      # derived instance: its file sets the horizon, so it is loaded for every run
            inst, rd, _ = vs.load(a.data, name, os.path.join(REPO, ij) if not os.path.isabs(ij) else ij)
        else:       # published instance, 15-day horizon
            if name not in cache:
                cache[name] = vs.load(a.data, name, None)
            inst, rd, _ = cache[name]
            scaling.set_horizon(scaling.H0)
        rel = os.path.relpath(folder, REPO)
        if "replanning" in rel:
            ref = json.load(open(os.path.join(REPO, "results", "comparison", "cpsat", name + "-s1", "solution.json")))
            inst2, sc = replan.make(inst, rd, ref, rec["kind"])
            chk = replan.verify(inst2, rd, ref, sc, sol)
            issues, obj = chk["n_issues"], chk["checker_obj"]
        else:
            chk = bp.check_solution(inst, rd, sol)
            # an unserved demand is reported as a note, not an error, as in the run scripts
            chk["issues"] = [x for x in chk["issues"] if "not transported" not in x and "cannot check" not in x]
            issues, obj = len(chk["issues"]), chk["obj"]
        recorded = rec.get("checker_obj", rec.get("obj"))
        same = recorded is None or abs(obj - recorded) <= 1e-6 * max(1, abs(recorded))
        rows.append({"run": rel, "instance": name, "issues": issues, "checker_obj": round(obj, 6),
                     "recorded_obj": recorded, "pass": issues == 0 and same})
        if not rows[-1]["pass"]:
            print("FAIL", rows[-1], (chk.get("issues") or [])[:3], flush=True)
    out = os.path.join(REPO, "results", "checks", "checker-recheck.csv")
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"{out}: {sum(r['pass'] for r in rows)}/{len(rows)} plans pass;",
          Counter(r["run"].split("/")[1] for r in rows if not r["pass"]))


if __name__ == "__main__":
    main()
