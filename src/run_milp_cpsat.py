"""Ablation: CP-SAT on a time-indexed MILP itself (--model original, compact or perhour), to separate the effect
of the model (interval variables) from the effect of the solver. 8 workers, 6 h, as in the other runs.
T and W are integers in hundredths of an hour, so CP-SAT solves exactly the MILP (all data has <= 2 decimals).
A run whose matrix cannot fit in the job's memory (memguard.py) is recorded as MEMORY_LIMIT without solving.

  python src/run_milp_cpsat.py --routes 55 --sheets I3-8 --model original --seed 1 --out runs/ablation/original/I3-8-55-s1
"""
import argparse
import json
import os
import re
import socket
import sys
import time

import ortools
from ortools.linear_solver.python import model_builder as mb

import bulkport as bp
import memguard
import milp_original as mo
import milp_to_ortools as mto
import models
import paths
import scaling
from run_cpsat import cpu_model

SOL = re.compile(r"^#\d+\s+([0-9.]+)s best:(-?[0-9.eE+]+)")     # a new solution in CP-SAT's log


def read_log(path):
    """Anytime trace [(sec, obj)] from CP-SAT's search log (seconds since the solve started)."""
    trace = []
    for line in open(path, errors="replace"):
        m = SOL.match(line)
        if m:
            trace.append((float(m.group(1)), float(m.group(2))))
    return trace


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=paths.DATA, help="folder m69nbt37tz-1 of the Mendeley dataset")
    ap.add_argument("--routes", type=int, help="network of a published instance: 55, 105 or 1590")
    ap.add_argument("--sheets", help="one published instance, e.g. I1-8")
    ap.add_argument("--instance-json", help="a longer-horizon instance (data/longer-horizons) instead")
    ap.add_argument("--model", choices=models.NAMES, default="original")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--timelimit", type=float, default=21600)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    res_path = os.path.join(a.out, "result.json")
    if os.path.exists(res_path):
        print(f"{a.out}: already done")
        return
    inst, rd, key, name, tte_r, meta = scaling.load_for_run(a)
    too_big = memguard.check(models.builder(a.model), inst, rd, key, 24)
    if too_big:
        rec = {"instance": name, "model": a.model, "solver": "cpsat-on-milp", "seed": a.seed,
               "host": socket.gethostname(), **too_big}
        json.dump(rec, open(res_path, "w"))
        print(json.dumps(rec))
        return
    t0 = time.time()
    m, W, dmap = mto.build_model(models.builder(a.model), inst, rd, key)
    build_s = time.time() - t0
    s = mb.Solver("sat")
    s.set_time_limit_in_seconds(a.timelimit)
    s.set_solver_specific_parameters(f"num_workers:{a.workers},random_seed:{a.seed},log_search_progress:true,log_to_stdout:true")
    s.enable_output(True)
    log_path = os.path.join(a.out, "cpsat.log")
    sys.stdout.flush()
    fd = os.open(log_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
    saved = os.dup(1)
    os.dup2(fd, 1)                      # CP-SAT's C++ log goes to OUT/cpsat.log
    t0 = time.time()
    try:
        st = s.solve(m)
    finally:
        wall = time.time() - t0
        sys.stdout.flush()
        os.dup2(saved, 1)
        os.close(fd)
        os.close(saved)
    trace = read_log(log_path)
    rec = {"instance": name, "model": a.model, "solver": "cpsat-on-milp", "seed": a.seed,
           "status": str(st).split(".")[-1], "vars": m.num_variables, "cons": m.num_constraints,
           "build_sec": round(build_s, 1), "wall_sec": round(wall, 3), "ortools": ortools.__version__,
           "timelimit": a.timelimit, "trace": trace, "n_solutions": len(trace),
           "time_to_best": trace[-1][0] if trace else None,
           "host": socket.gethostname(), "cpu": cpu_model(), "workers": a.workers}
    if st in (mb.SolveStatus.OPTIMAL, mb.SolveStatus.FEASIBLE):
        rec["obj"] = s.objective_value
        rec["bound"] = s.best_objective_bound
        vals = W.values(s)
        sol = mo.decode(vals, dmap, rd["routes"], inst)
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
    print(json.dumps({k: rec.get(k) for k in ("instance", "model", "status", "obj", "bound", "wall_sec", "paper_obj", "checker_issues")}))


if __name__ == "__main__":
    main()
