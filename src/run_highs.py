"""An independent MILP solver as a check of the models: HiGHS solves the original or the per-hour MILP of some
published instances, and its optimum is compared with the known optimum (the published one if Mallah et al.
proved it, else the optimum of CP-SAT in results/comparison/cpsat). The plan is checked by bulkport.check_solution.

  python src/run_highs.py --model original --out highs_original.csv I1-8-55 I3-8-55 I9-16-55
  python src/run_highs.py --model perhour --out highs_perhour.csv I3-8-55 I7-8-55 I19-24-55
"""
import argparse
import csv
import json
import os
import tempfile
import time

import highspy

import bulkport as bp
import milp_original as mo
import models
import paths

FIELDS = ["instance", "model", "highs_status", "highs_obj", "highs_bound", "highs_sec", "known_obj", "known_from",
          "match", "checker_obj", "unserved_demands", "rows", "cols"]


def known_optimum(name):
    pub = paths.published_log(name)
    if pub and pub["status"] == 2:
        return pub["obj_from_demands"], "published"
    p = os.path.join(paths.REPO, "results", "comparison", "cpsat", f"{name}-s1", "result.json")
    if os.path.exists(p):
        r = json.load(open(p))
        if r.get("status") == "OPTIMAL":
            return r["checker_obj"], "cpsat"
    return None, ""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("instances", nargs="+", help="published instances, e.g. I1-8-55")
    ap.add_argument("--model", choices=models.NAMES, default="original")
    ap.add_argument("--data", default=paths.DATA, help="folder m69nbt37tz-1 of the Mendeley dataset")
    ap.add_argument("--timelimit", type=float, default=3600)
    ap.add_argument("--threads", type=int, default=1)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        lp = os.path.join(tmp, "model.lp")
        for name in a.instances:
            sheet, n = name.rsplit("-", 1)
            n = int(n)
            xlsx = paths.xlsx_path(a.data, n)
            rd, inst = bp.load_routes(xlsx), bp.load_instance(xlsx, sheet)
            info = models.builder(a.model)(inst, rd, (sheet, n), lp)
            h = highspy.Highs()
            h.setOptionValue("output_flag", False)
            h.setOptionValue("time_limit", a.timelimit)
            h.setOptionValue("threads", a.threads)
            h.setOptionValue("mip_rel_gap", 1e-6)
            h.readModel(lp)
            t0 = time.time()
            h.run()
            sec = time.time() - t0
            hi = h.getInfo()
            st = h.modelStatusToString(h.getModelStatus())
            row = {"instance": name, "model": a.model, "highs_status": st, "highs_sec": round(sec, 1),
                   "rows": info["rows"], "cols": info["cols"]}
            if hi.primal_solution_status == 2:
                names, vals = h.getLp().col_names_, h.getSolution().col_value
                sol = mo.decode({c: v for c, v in zip(names, vals) if abs(v) > 1e-9}, info["map"], rd["routes"], inst)
                chk = bp.check_solution(inst, rd, sol)
                row.update({"highs_obj": round(hi.objective_function_value, 6), "highs_bound": round(hi.mip_dual_bound, 6),
                            "checker_obj": round(chk["obj"], 6),
                            "unserved_demands": sum(1 for d in sol["demands"] if d["qualities"][0]["route"] is None)})
            known, src = known_optimum(name)
            row.update({"known_obj": known, "known_from": src})
            row["match"] = (st == "Optimal" and known is not None
                            and abs(row["highs_obj"] - known) <= 1e-6 * max(1, abs(known)))
            rows.append(row)
            print(row, flush=True)
    with open(a.out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(f"{sum(r['match'] for r in rows)}/{len(rows)} instances: HiGHS finds the known optimum -> {a.out}")


if __name__ == "__main__":
    main()
