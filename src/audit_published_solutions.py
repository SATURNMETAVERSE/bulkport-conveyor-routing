"""Audit of the rebuilt original MILP: substitute each solution published with the dataset into every row of our
model (the rows that milp_original.py writes for CPLEX) and report the violated rows and the objective. If the
published solutions satisfy all our rows with their objective, our model cuts off nothing that their CPLEX
runs found.

  python src/audit_published_solutions.py --out audit_results.csv [--only I1-8-55,I3-8-55]
  python src/audit_published_solutions.py --out corrupted.csv --corrupt shift     # negative control

--corrupt changes each published solution before the test, which must then fail: shift moves one transport
start by one hour, forbidden puts one transport on a route with other endpoints, lowW under-reports one
waiting time.
"""
import argparse
import csv
import os
import re

import openpyxl

import bulkport as bp
import milp_check
import milp_original as mo
import paths

FIELDS = ["instance", "rows_checked", "violated_rows", "objective_of_their_solution_in_our_model",
          "paper_objective_exact", "paper_objective_printed", "paper_status", "pass", "note"]


def corrupt(vals, mode, dmap, inst):
    xs = sorted(k for k in vals if k.startswith("x"))
    if mode == "shift":
        k0 = xs[0]
        del vals[k0]
        vals["x" + str(int(k0[1:]) + 1)] = 1.0
    elif mode == "forbidden":            # route index 0 of the first quality (other endpoints), hour 300
        del vals[xs[0]]
        vals["x" + str(dmap["qualities"][0]["base"] + 300)] = 1.0
    elif mode == "lowW":
        for i in range(len(inst.demands)):
            if vals[f"W{i}"] > 0:
                vals[f"W{i}"] -= 1
                break


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default=paths.DATA, help="folder m69nbt37tz-1 of the Mendeley dataset")
    ap.add_argument("--out", default="audit_results.csv")
    ap.add_argument("--only", help="comma list of instances, e.g. I1-8-55,I3-8-55")
    ap.add_argument("--corrupt", choices=["shift", "forbidden", "lowW"])
    a = ap.parse_args()
    only = set(a.only.split(",")) if a.only else None
    res_dir = paths.published_results_dir(a.data)
    rows = []
    for nr in paths.NETWORKS:
        xlsx = paths.xlsx_path(a.data, nr)
        rd = bp.load_routes(xlsx)
        wb = openpyxl.load_workbook(xlsx, read_only=False, data_only=True)
        for sh in rd["sheets"]:
            name = f"{sh}-{nr}"
            rp = os.path.join(res_dir, f"Res_{name}.txt")
            if not os.path.exists(rp) or (only and name not in only):
                continue
            inst = bp.load_instance(xlsx, sh, wb)
            sol = bp.parse_result(rp)
            dry = mo.build(inst, rd, (sh, nr), dry=True, count_nnz=False)
            notes = []
            vals = milp_check.point_from_solution(sol, dry["map"], inst, rd["tte"], notes)
            if a.corrupt:
                corrupt(vals, a.corrupt, dry["map"], inst)
            n, viol, obj = milp_check.evaluate(mo.build, inst, rd, (sh, nr), sol, values=vals)
            txt = open(rp, encoding="utf-8", errors="replace").read()
            exact = sum(float(v) for v in re.findall(r"Objective value\[\d+\] = ([-\d.e+]+)", txt))
            rows.append({"instance": name, "rows_checked": n, "violated_rows": len(viol),
                         "objective_of_their_solution_in_our_model": round(obj, 6),
                         "paper_objective_exact": round(exact, 6), "paper_objective_printed": sol["obj"],
                         "paper_status": {2: "optimal", 1: "time limit"}.get(sol["status"], sol["status"]),
                         "pass": not viol and abs(obj - exact) <= 1e-6 * max(1, abs(exact)),
                         "note": "; ".join(notes)})
            print(rows[-1], flush=True)
        wb.close()
    with open(a.out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(f"{sum(r['pass'] for r in rows)}/{len(rows)} published solutions satisfy every row of our model "
          f"({sum(r['rows_checked'] for r in rows):,} rows) -> {a.out}")


if __name__ == "__main__":
    main()
