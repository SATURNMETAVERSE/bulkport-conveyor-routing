"""CPLEX 20.1 on one instance (published or longer-horizon) and one of the three MILPs, with the settings of the
reproduction (8 threads, 6 h, defaults otherwise). Writes OUT/result.json and OUT/solution.json, in the same
format as the other runners; an existing result.json means the run is done. Used for the longer horizons.

  python src/run_cplex_one.py --instance-json data/longer-horizons/I21-38x2-55.json --model compact \\
         --out runs/longer-horizons/cplex-compact/I21-38x2-55
"""
import argparse
import json
import os
import socket
import subprocess
import time

import bulkport as bp
import memguard
import milp_original as mo
import models
import paths
import scaling
from run_cplex import cplex_version, cpu_model, find_cplex, parse_cplex_log, read_sol


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=paths.DATA, help="folder m69nbt37tz-1 of the Mendeley dataset")
    ap.add_argument("--routes", type=int, help="network of a published instance: 55, 105 or 1590")
    ap.add_argument("--sheets", help="one published instance, e.g. I1-8")
    ap.add_argument("--instance-json", help="a longer-horizon instance (data/longer-horizons) instead")
    ap.add_argument("--model", choices=models.NAMES, default="compact")
    ap.add_argument("--timelimit", type=float, default=21600)
    ap.add_argument("--threads", type=int, default=8)
    ap.add_argument("--cplex", default=None, help="the CPLEX 20.1 'cplex' executable (default: $CPLEX or PATH)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--keep-lp", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    res_path = os.path.join(a.out, "result.json")
    if os.path.exists(res_path):
        print(f"{a.out}: already done")
        return
    exe = find_cplex(a.cplex)
    ver = cplex_version(exe) if exe else None
    if ver != "20.1.0.0":
        raise SystemExit(f"CPLEX 20.1.0.0 needed, found {ver} at {exe}")
    inst, rd, key, name, tte_r, meta = scaling.load_for_run(a)
    builder = models.builder(a.model)
    base = {"instance": name, "solver": "cplex", "model": a.model, "seed": 0, "host": socket.gethostname(),
            "hmax": bp.HMAX, "instance_json": a.instance_json}
    too_big = memguard.check(builder, inst, rd, key, 12)     # CPLEX keeps at least 8 + 4 bytes per nonzero
    if too_big:
        json.dump({**base, **too_big}, open(res_path, "w"))
        print(json.dumps({**base, **too_big}))
        return
    lp = os.path.abspath(os.path.join(os.environ.get("BULKPORT_TMP") or a.out, "model.lp.gz"))   # node disk when set
    try:
        run(a, exe, ver, inst, rd, key, name, tte_r, builder, base, res_path, lp)
    finally:                                            # never leave model files behind, even after a crash
        for p in (lp, os.path.join(a.out, "model.sol")):
            if os.path.exists(p) and not (a.keep_lp and p == lp):
                os.remove(p)


def run(a, exe, ver, inst, rd, key, name, tte_r, builder, base, res_path, lp):
    t0 = time.time()
    info = builder(inst, rd, key, lp)
    build_s = time.time() - t0
    cmds = ["set logfile cplex.log", f"read {lp}", "display problem stats",
            f"set timelimit {a.timelimit:g}", f"set threads {a.threads}", "optimize",
            "set output writelevel 3", "write model.sol", "quit"]
    t1 = time.time()
    with open(os.path.join(a.out, "cplex.stdout.txt"), "w") as so:
        subprocess.run([exe, "-c", *cmds], cwd=a.out, stdout=so, stderr=subprocess.STDOUT)
    run_s = time.time() - t1
    text = open(os.path.join(a.out, "cplex.stdout.txt"), encoding="utf-8", errors="replace").read()
    C = parse_cplex_log(text)
    st = (C["status_text"] or "").lower()
    status = ("OPTIMAL" if "optimal" in st else "TIME_LIMIT" if "limit" in st and C["obj"] is not None else
              "OUT_OF_MEMORY" if C["out_of_memory"] else "NO_SOLUTION" if C["status_text"] else "NO_RESULT")
    rec = {**base, "status": status, "status_text": C["status_text"], "obj": C["obj"], "bound": C["bound"],
           "solve_sec": C["solve_sec"], "ticks": C["ticks"], "build_sec": round(build_s, 1),
           "run_sec": round(run_s, 1), "rows": info["rows"], "cols": info["cols"], "nnz": info["nnz"],
           "cplex": ver, "threads": a.threads, "timelimit": a.timelimit, "cpu": cpu_model(),
           "tte_used_in_nonservice_T": tte_r}
    sol_path = os.path.join(a.out, "model.sol")
    if os.path.exists(sol_path) and C["obj"] is not None:   # only a solution CPLEX reported as found
        sol = mo.decode(read_sol(sol_path), info["map"], rd["routes"], inst)
        chk = bp.check_solution(inst, rd, sol)
        rec.update({"checker_obj": round(chk["obj"], 6),
                    "checker_issues": [s for s in chk["issues"] if "not transported" not in s][:5],
                    "checker_slack": len(chk.get("slack", [])),
                    "unserved": sum(1 for d in sol["demands"] if d["qualities"][0]["route"] is None)})
        json.dump(sol, open(os.path.join(a.out, "solution.json"), "w"))
    pub = paths.published_log(name)
    if pub:
        rec.update({"paper_status": pub["status"], "paper_obj": pub["obj_from_demands"], "paper_solve_sec": pub["solve_sec"]})
    json.dump(rec, open(res_path, "w"))
    print(json.dumps({k: rec.get(k) for k in ("instance", "model", "status", "obj", "bound", "solve_sec", "checker_issues")}))


if __name__ == "__main__":
    main()
