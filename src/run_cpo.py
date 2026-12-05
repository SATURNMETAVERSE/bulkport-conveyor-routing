"""IBM CP Optimizer 20.1 on the interval model (cpo_model.py), one instance and one seed: 8 workers, 6 h by
default. Writes OUT/result.json, OUT/solution.json and the search log OUT/cpo.log.

  python src/run_cpo.py --routes 55 --sheets I3-8 --seed 1 --out runs/cpo/I3-8-55-s1
The cpoptimizer executable comes from --cpo, else $CPO, else the PATH (CPLEX_Studio201/cpoptimizer/bin/<platform>).
"""
import argparse
import json
import os
import re
import shutil
import socket
import time

import docplex

import bulkport as bp
import cpo_model as co
import paths
import scaling
from run_cpsat import cpu_model

SOL = re.compile(r"^\s*\*\s+(-?[0-9.eE+]+)\s+\d+\s+([0-9.]+)s")     # a new solution in the search log


def read_log(path):
    """CP Optimizer version and the anytime trace [(sec, obj)] from the search log (objective scaled by S)."""
    version, trace = None, []
    for line in open(path, errors="replace"):
        if version is None:
            m = re.search(r"CP Optimizer (\d+(?:\.\d+)+)", line)
            if m:
                version = m.group(1)
        m = SOL.match(line)
        if m:
            obj = float(m.group(1)) / co.S
            if not trace or obj < trace[-1][1] - 1e-9:
                trace.append((float(m.group(2)), obj))
    return version, trace


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=paths.DATA, help="folder m69nbt37tz-1 of the Mendeley dataset")
    ap.add_argument("--routes", type=int, help="network of a published instance: 55, 105 or 1590")
    ap.add_argument("--sheets", help="one published instance, e.g. I1-8")
    ap.add_argument("--instance-json", help="a longer-horizon instance (data/longer-horizons) instead")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--timelimit", type=float, default=21600)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--out", required=True)
    ap.add_argument("--cpo", default=os.environ.get("CPO") or shutil.which("cpoptimizer"),
                    help="the CP Optimizer 20.1 'cpoptimizer' executable (default: $CPO or PATH)")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    res_path = os.path.join(a.out, "result.json")
    if os.path.exists(res_path):
        print(f"{a.out}: already done")
        return
    if not a.cpo:
        raise SystemExit("cpoptimizer executable not found: pass --cpo PATH or set $CPO")
    inst, rd, key, name, tte_r, meta = scaling.load_for_run(a)
    mdl, V = co.build(inst, rd, tte_r)
    t0 = time.time()
    log_path = os.path.join(a.out, "cpo.log")
    with open(log_path, "w") as logf:
        res = mdl.solve(execfile=a.cpo, TimeLimit=a.timelimit, Workers=a.workers, RandomSeed=a.seed,
                        LogVerbosity="Normal", log_output=logf)
    wall = time.time() - t0
    st = res.get_solve_status()
    version, trace = read_log(log_path)
    rec = {"instance": name, "solver": "cpoptimizer", "model": "interval", "seed": a.seed,
           "workers": a.workers, "timelimit": a.timelimit,
           "status": {"Optimal": "OPTIMAL", "Feasible": "FEASIBLE", "Infeasible": "INFEASIBLE"}.get(st, str(st)),
           "wall_sec": round(wall, 3), "solve_sec": res.get_solve_time(), "docplex": docplex.__version__,
           "solver_version": version, "rel_gap_tol": 1e-4, "trace": trace,
           "n_solutions": len(trace), "time_to_best": trace[-1][0] if trace else None,
           "host": socket.gethostname(), "cpu": cpu_model(), "tte_used_in_nonservice_T": tte_r}
    if res.is_solution():
        rec["obj"] = res.get_objective_values()[0] / co.S
        bnd = res.get_objective_bounds()
        rec["bound"] = bnd[0] / co.S if bnd else None
        sol = co.solution_from(res, inst, V, rd, tte_r)
        chk = bp.check_solution(inst, rd, sol)
        rec.update({"checker_obj": round(chk["obj"], 6),
                    "checker_issues": [x for x in chk["issues"] if "not transported" not in x][:5],
                    "checker_slack": len(chk.get("slack", [])),
                    "unserved": sum(1 for d in sol["demands"] if d["qualities"][0]["route"] is None)})
        json.dump(sol, open(os.path.join(a.out, "solution.json"), "w"))
    rec.update({"hmax": bp.HMAX, "instance_json": a.instance_json})
    pub = paths.published_log(rec["instance"])
    if pub:
        rec.update({"paper_status": pub["status"], "paper_obj": pub["obj_from_demands"], "paper_solve_sec": pub["solve_sec"]})
        if pub["status"] == 2 and rec["status"] == "OPTIMAL":
            rec["same_optimum_as_paper"] = abs(rec["obj"] - pub["obj_from_demands"]) <= 1e-6 * max(1, abs(pub["obj_from_demands"]))
    json.dump(rec, open(res_path, "w"))
    print(json.dumps({k: rec.get(k) for k in ("instance", "seed", "status", "obj", "bound", "solve_sec", "paper_obj", "checker_issues")}))


if __name__ == "__main__":
    main()
