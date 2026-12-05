"""Re-planning after a disruption (replan.py) for one instance: CP-SAT on the interval model, or the per-hour
MILP with CPLEX 20.1 (or with HiGHS, for a check without CPLEX). Writes OUT/result.json and OUT/solution.json.

  python src/run_replan.py --routes 1590 --sheet I17-38 --kind breakdown --method cpsat --seed 1 \\
         --ref results/comparison/cpsat/I17-38-1590-s1/solution.json --out runs/replanning/breakdown/cpsat/I17-38-1590-s1
The plan in force (--ref) is the optimal plan of CP-SAT with seed 1 on the same instance.
"""
import argparse
import json
import os
import socket
import subprocess
import sys
import time

import bulkport as bp
import cpsat_model as cm
import milp_original as mo
import milp_perhour as mp
import paths
import replan
from run_cplex import cplex_version, cpu_model, find_cplex, parse_cplex_log, read_sol


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=paths.DATA, help="folder m69nbt37tz-1 of the Mendeley dataset")
    ap.add_argument("--routes", type=int, required=True, help="55, 105 or 1590")
    ap.add_argument("--sheet", required=True, help="a published instance, e.g. I17-38")
    ap.add_argument("--kind", choices=["breakdown", "delay"], required=True)
    ap.add_argument("--method", choices=["cpsat", "cplex-perhour", "highs-perhour"], required=True)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--ref", required=True, help="reference optimal plan (solution.json of a CP-SAT run)")
    ap.add_argument("--timelimit", type=float, default=600)
    ap.add_argument("--threads", type=int, default=8)
    ap.add_argument("--cplex", default=None, help="the CPLEX 20.1 'cplex' executable (default: $CPLEX or PATH)")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    res_path = os.path.join(a.out, "result.json")
    if os.path.exists(res_path):
        print(f"{a.out}: already done")
        return
    xlsx = paths.xlsx_path(a.data, a.routes)
    rd = bp.load_routes(xlsx)
    inst = bp.load_instance(xlsx, a.sheet)
    key = (a.sheet, a.routes)
    name = f"{a.sheet}-{a.routes}"
    tte_r = mo.TTE_AS_RUN.get(key, round(rd["tte"], 1))
    plan = json.load(open(a.ref))
    ref_obj = bp.check_solution(inst, rd, plan)["obj"]
    rec = {"instance": name, "kind": a.kind, "method": a.method, "seed": a.seed, "timelimit": a.timelimit,
           "threads": a.threads, "host": socket.gethostname(), "ref_obj": round(ref_obj, 6)}
    built = replan.make(inst, rd, plan, a.kind)
    if built is None:
        rec["status"] = "NO_SCENARIO"
        json.dump(rec, open(res_path, "w"))
        print(json.dumps(rec))
        return
    inst2, sc = built
    rec.update({k: v for k, v in sc.items() if k != "frozen"})
    rec["n_frozen"] = len(sc["frozen"])
    sol = None
    if a.method == "cpsat":
        trace = []
        r = cm.solve(inst2, rd, time_limit=a.timelimit, workers=a.threads, seed=a.seed, tte_r=tte_r,
                     trace=trace, extra=replan.cp_extra(sc, plan))
        rec.update({"status": r["status"], "obj": r["obj"], "bound": r["bound"], "wall_sec": round(r["wall"], 3),
                    "trace": trace})
        sol = r.get("solution")
    else:
        tmp = os.environ.get("BULKPORT_TMP") or a.out
        lp = os.path.abspath(os.path.join(tmp, "replan.lp"))
        try:
            t0 = time.time()
            info = mp.build(inst2, rd, key, lp, xfix=replan.milp_fix(sc, plan, inst2))
            rec.update({"build_sec": round(time.time() - t0, 1), "rows": info["rows"], "cols": info["cols"],
                        "nnz": info["nnz"]})
            vals = run_cplex(a, lp, rec) if a.method == "cplex-perhour" else run_highs(a, lp, rec)
            if vals is not None:
                sol = mo.decode(vals, info["map"], rd["routes"], inst2)
        finally:
            for p in (lp, os.path.join(a.out, "model.sol")):
                if os.path.exists(p):
                    os.remove(p)
    if sol is not None:
        rec.update(replan.verify(inst2, rd, plan, sc, sol))
        if rec.get("obj") is not None:
            rec["delta_cost"] = round(rec["obj"] - ref_obj, 6)
        json.dump(sol, open(os.path.join(a.out, "solution.json"), "w"))
    json.dump(rec, open(res_path, "w"))
    print(json.dumps({k: rec.get(k) for k in ("instance", "kind", "method", "seed", "status", "obj", "ref_obj",
                                               "wall_sec", "n_issues", "transports_changed")}))


def run_cplex(a, lp, rec):
    """CPLEX on the LP file; returns the variable values of its plan, or None."""
    exe = find_cplex(a.cplex)
    ver = cplex_version(exe) if exe else None
    if ver != "20.1.0.0":
        raise SystemExit(f"CPLEX 20.1.0.0 needed, found {ver} at {exe}")
    cmds = ["set logfile cplex.log", f"read {lp}", f"set timelimit {a.timelimit:g}", f"set threads {a.threads}",
            "optimize", "set output writelevel 3", "write model.sol", "quit"]
    t1 = time.time()
    with open(os.path.join(a.out, "cplex.stdout.txt"), "w") as so:
        subprocess.run([exe, "-c", *cmds], cwd=a.out, stdout=so, stderr=subprocess.STDOUT)
    C = parse_cplex_log(open(os.path.join(a.out, "cplex.stdout.txt"), encoding="utf-8", errors="replace").read())
    st = (C["status_text"] or "").lower()
    rec.update({"status": "OPTIMAL" if "optimal" in st else "TIME_LIMIT" if "limit" in st and C["obj"] is not None
                else "OUT_OF_MEMORY" if C["out_of_memory"] else "NO_SOLUTION" if C["status_text"] else "NO_RESULT",
                "status_text": C["status_text"], "obj": C["obj"], "bound": C["bound"], "wall_sec": C["solve_sec"],
                "run_sec": round(time.time() - t1, 1), "cplex": ver, "cpu": cpu_model()})
    sol_path = os.path.join(a.out, "model.sol")
    return read_sol(sol_path) if os.path.exists(sol_path) and C["obj"] is not None else None


def run_highs(a, lp, rec):
    """HiGHS in a separate process: OR-Tools bundles its own HiGHS, whose symbols clash with highspy."""
    out = os.path.join(a.out, "highs.json")
    code = ("import highspy, json, sys, time\n"
            "h = highspy.Highs(); h.setOptionValue('output_flag', False)\n"
            f"h.setOptionValue('time_limit', {a.timelimit}); h.setOptionValue('threads', {a.threads})\n"
            "h.setOptionValue('mip_rel_gap', 1e-6); h.readModel(sys.argv[1]); t = time.time(); h.run()\n"
            "i = h.getInfo(); ok = i.primal_solution_status == 2\n"
            "v = dict((n, x) for n, x in zip(h.getLp().col_names_, h.getSolution().col_value) if abs(x) > 1e-9) if ok else None\n"
            "json.dump({'status': h.modelStatusToString(h.getModelStatus()), 'obj': i.objective_function_value if ok else None,\n"
            "           'bound': i.mip_dual_bound, 'wall': time.time() - t, 'values': v}, open(sys.argv[2], 'w'))\n")
    subprocess.run([sys.executable, "-c", code, lp, out], check=True)
    r = json.load(open(out))
    os.remove(out)
    rec.update({"status": "OPTIMAL" if r["status"] == "Optimal" else r["status"], "obj": r["obj"], "bound": r["bound"],
                "wall_sec": round(r["wall"], 3)})
    return r["values"]


if __name__ == "__main__":
    main()
