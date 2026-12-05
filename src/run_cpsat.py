"""CP-SAT on the interval model (cpsat_model.py), one instance and one seed: 8 workers, 6 h by default.
Writes OUT/result.json and OUT/solution.json; an existing result.json means the run is done.

  python src/run_cpsat.py --routes 55 --sheets I1-8 --seed 1 --out runs/cpsat/I1-8-55-s1
  python src/run_cpsat.py --instance-json data/longer-horizons/I17-38x2-55.json --seed 1 --out runs/cpsat/I17-38x2-55-s1
"""
import argparse
import json
import os
import platform
import socket
import time

import ortools

import bulkport as bp
import cpsat_model as cm
import paths
import scaling

CHECKPOINTS = [60, 600, 3600, 21600]      # best objective found by these times (seconds), kept in result.json


def cpu_model():
    """The processor of the machine, as recorded in every result file."""
    try:
        for line in open("/proc/cpuinfo"):
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor()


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
    ap.add_argument("--log", action="store_true", help="print the CP-SAT search log")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    res_path = os.path.join(a.out, "result.json")
    if os.path.exists(res_path):
        print(f"{a.out}: already done")
        return
    inst, rd, key, name, tte_r, meta = scaling.load_for_run(a)
    trace = []
    t0 = time.time()
    r = cm.solve(inst, rd, time_limit=a.timelimit, workers=a.workers, log=a.log, seed=a.seed, tte_r=tte_r, trace=trace)
    wall = time.time() - t0
    pub = paths.published_log(name)
    best_by = {}
    for c in CHECKPOINTS:
        objs = [o for (t, o, b) in trace if t <= c]
        best_by[str(c)] = min(objs) if objs else None
    rec = {"instance": name, "seed": a.seed, "workers": a.workers, "timelimit": a.timelimit,
           "status": r["status"], "obj": r["obj"], "bound": r["bound"], "wall_sec": round(wall, 3),
           "n_solutions": len(trace), "time_to_best": trace[-1][0] if trace else None,
           "best_obj_by_sec": best_by, "trace": trace,
           "ortools": ortools.__version__, "python": platform.python_version(),
           "host": socket.gethostname(), "cpu": cpu_model(), "tte_used_in_nonservice_T": tte_r,
           "hmax": bp.HMAX, "instance_json": a.instance_json}
    if r.get("solution"):
        chk = bp.check_solution(inst, rd, r["solution"])
        rec["checker_obj"] = round(chk["obj"], 6)
        rec["checker_issues"] = [s for s in chk["issues"] if "not transported" not in s][:5]
        rec["checker_slack"] = len(chk.get("slack", []))
        rec["unserved"] = sum(1 for d in r["solution"]["demands"] if d["qualities"][0]["route"] is None)
        json.dump(r["solution"], open(os.path.join(a.out, "solution.json"), "w"))
    if pub:
        rec.update({"paper_status": pub["status"], "paper_obj": pub["obj_from_demands"],
                    "paper_solve_sec": pub["solve_sec"]})
        if pub["status"] == 2 and r["status"] == "OPTIMAL":
            rec["same_optimum_as_paper"] = abs(r["obj"] - pub["obj_from_demands"]) <= 1e-6 * max(1, abs(pub["obj_from_demands"]))
    json.dump(rec, open(res_path, "w"))
    print(json.dumps({k: rec.get(k) for k in ("instance", "seed", "status", "obj", "bound", "wall_sec",
                                               "paper_status", "paper_obj", "checker_issues")}))


if __name__ == "__main__":
    main()
