"""Check that the per-hour MILP keeps every optimal plan: the optimal plan of CP-SAT (seed 1) of each of the
126 published instances must satisfy every row of the per-hour MILP and of the compact MILP, with the
objective that CP-SAT reported. Appends one line per instance to the output CSV (an instance there is skipped).

  python src/check_perhour_rows.py --cpsat-root results/comparison/cpsat --out perhour_rows_check.csv
"""
import argparse
import csv
import json
import os

import bulkport as bp
import milp_check
import milp_compact
import milp_perhour
import paths

FIELDS = ["instance", "cp_status", "cp_obj", "compact_rows", "compact_violations", "compact_obj",
          "hourly_rows", "hourly_violations", "hourly_obj", "ok"]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default=paths.DATA, help="folder m69nbt37tz-1 of the Mendeley dataset")
    ap.add_argument("--cpsat-root", required=True, help="folder of the CP-SAT runs <instance>-s1/")
    ap.add_argument("--list", default=os.path.join(paths.REPO, "slurm", "tasks", "instances_all.txt"))
    ap.add_argument("--out", default="perhour_rows_check.csv")
    a = ap.parse_args()
    done = {r["instance"] for r in csv.DictReader(open(a.out))} if os.path.exists(a.out) else set()
    f = open(a.out, "a", newline="")
    w = csv.DictWriter(f, fieldnames=FIELDS)
    if not done:
        w.writeheader()
    routes = {}
    for line in open(a.list):
        if not line.strip():
            continue
        n, sheet = line.split()
        n = int(n)
        name = f"{sheet}-{n}"
        if name in done:
            continue
        folder = os.path.join(a.cpsat_root, f"{name}-s1")
        rec = {"instance": name}
        try:
            res = json.load(open(os.path.join(folder, "result.json")))
            sol = json.load(open(os.path.join(folder, "solution.json")))
        except FileNotFoundError:
            rec["cp_status"] = "MISSING"
            w.writerow(rec)
            f.flush()
            print(name, "no CP-SAT plan")
            continue
        rd = routes.setdefault(n, bp.load_routes(paths.xlsx_path(a.data, n)))
        inst = bp.load_instance(paths.xlsx_path(a.data, n), sheet)
        rec.update({"cp_status": res["status"], "cp_obj": res["obj"]})
        ok = True
        for label, builder in (("compact", milp_compact.build), ("hourly", milp_perhour.build)):
            nr, viol, obj = milp_check.evaluate(builder, inst, rd, (sheet, n), sol)
            rec.update({f"{label}_rows": nr, f"{label}_violations": len(viol), f"{label}_obj": round(obj, 6)})
            ok = ok and not viol and abs(obj - res["obj"]) <= 1e-6 * max(1.0, abs(res["obj"]))
        rec["ok"] = ok
        w.writerow(rec)
        f.flush()
        print(name, res["status"], res["obj"], "ok" if ok else "PROBLEM", flush=True)
    f.close()
    bad = [r["instance"] for r in csv.DictReader(open(a.out)) if r["ok"] != "True"]
    print(f"done; instances not ok or missing: {len(bad)}", bad)


if __name__ == "__main__":
    main()
