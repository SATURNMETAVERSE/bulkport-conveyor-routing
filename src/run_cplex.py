"""Solve the published instances with CPLEX 20.1, as Mallah et al. did: by default their MILP (reproduction);
--model compact or perhour solves our MILPs on the same instances.

For each instance: write the model (LP file), solve it with the CPLEX Interactive Optimizer, check the plan
with the independent checker (bulkport.check_solution) and compare with the published log.
Settings, as in their logs: CPLEX 20.1.0, time limit 21600 s, 8 threads (deterministic), every other parameter
at its default. Results are appended to OUT/results.jsonl (an instance already there is skipped).

  python src/run_cplex.py --routes 55 --sheets I1-8,I3-8                  # two instances
  python src/run_cplex.py --routes 55                                      # one network
  python src/run_cplex.py --routes all --sizes-only                        # model sizes only, no CPLEX
  python src/run_cplex.py --routes 55 --sheets I9-16 --model compact --out runs/comparison/cplex-compact
The Slurm script slurm/cplex_job.sh runs one instance per job.
"""
import argparse
import csv
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import time

import openpyxl

import bulkport as bp
import milp_original as mo
import models
import paths

# default install folders of CPLEX Studio 20.1, tried when neither --cplex, $CPLEX nor the PATH gives the binary
DEFAULT_BINS = [
    "/opt/ibm/ILOG/CPLEX_Studio201/cplex/bin/x86-64_linux/cplex",
    "/Applications/CPLEX_Studio201/cplex/bin/x86-64_osx/cplex",
    r"C:\Program Files\IBM\ILOG\CPLEX_Studio201\cplex\bin\x64_win64\cplex.exe",
]


def find_cplex(given=None):
    """The CPLEX Interactive Optimizer: --cplex, else $CPLEX, else 'cplex' on the PATH, else a default folder."""
    for exe in (given, os.environ.get("CPLEX"), shutil.which("cplex")):
        if exe:
            return exe
    return next((b for b in DEFAULT_BINS if os.path.exists(b)), None)


def cplex_version(exe):
    p = subprocess.run([exe, "-c", "quit"], capture_output=True, text=True)
    m = re.search(r"Interactive Optimizer (\d+\.\d+\.\d+\.\d+)", p.stdout + p.stderr)
    return m.group(1) if m else None


def cpu_model():
    try:
        for line in open("/proc/cpuinfo"):
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor()


def parse_cplex_log(text):
    f = lambda pat, cast=float: (lambda m: cast(m.group(1)) if m else None)(re.search(pat, text))
    out = {
        "version": f(r"Version identifier: (\S+)", str),
        "model_cols": f(r"Variables\s*:\s*(\d+)", int),
        "model_rows": f(r"Linear constraints\s*:\s*(\d+)", int),
        "model_nnz": f(r"\n\s*Nonzeros\s*:\s*(\d+)", int),
        "first_incumbent": f(r"Found incumbent of value ([-\d.e+]+)"),
        "solve_sec": f(r"Total \(root\+branch&cut\) =\s*([\d.]+) sec\."),
        "ticks": f(r"Total \(root\+branch&cut\) =\s*[\d.]+ sec\. \(([\d.]+) ticks\)"),
        "threads": f(r"using up to (\d+) threads", int),
        "out_of_memory": bool(re.search(r"Out of memory|CPLEX Error\s+1001", text)),
    }
    m = re.search(r"MIP Presolve eliminated (\d+) rows and (\d+) columns", text)
    out["presolve_eliminated"] = [int(m.group(1)), int(m.group(2))] if m else None
    m = re.search(r"Reduced MIP has (\d+) rows, (\d+) columns, and (\d+) nonzeros", text)
    out["reduced_rows_cols_nnz"] = [int(x) for x in m.groups()] if m else None
    m = (re.search(r"MIP - ([^:\n]+):\s+Objective =\s+([-\d.e+]+)", text) or
         re.search(r"(Integer optimal[^:\n]*|[A-Za-z ]*limit exceeded[^:\n]*):\s+Objective =\s+([-\d.e+]+)", text))
    out["status_text"] = m.group(1).strip() if m else None
    out["obj"] = float(m.group(2)) if m else None
    if not m:
        m = re.search(r"MIP - ([^\n]+)", text)
        out["status_text"] = m.group(1).strip() if m else None
    m = re.search(r"Current MIP best bound =\s+([-\d.e+]+)", text)
    out["bound"] = float(m.group(1)) if m else out["obj"]
    m = re.search(r"Solution time =\s*([\d.]+) sec", text)
    out["wall_sec"] = float(m.group(1)) if m else None
    st = (out["status_text"] or "").lower()
    out["status_like_paper"] = 2 if "optimal" in st else (1 if "feasible" in st else None)
    return out


def read_sol(path):
    vals = {}
    pat = re.compile(r'<variable name="([^"]+)" index="\d+" value="([^"]+)"')
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            m = pat.search(line)
            if m:
                vals[m.group(1)] = float(m.group(2))
    return vals


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=paths.DATA, help="folder m69nbt37tz-1 of the Mendeley dataset")
    ap.add_argument("--routes", default="55", help="55, 105, 1590, or all")
    ap.add_argument("--sheets", default="ALL", help="comma list such as I1-8,I3-8, or ALL")
    ap.add_argument("--cplex", default=None, help="the CPLEX 20.1 'cplex' executable (default: $CPLEX or PATH)")
    ap.add_argument("--timelimit", type=float, default=21600)
    ap.add_argument("--threads", type=int, default=8)
    ap.add_argument("--out", default="runs", help="output folder (default: runs)")
    ap.add_argument("--include-oom", action="store_true",
                    help="also run the 15 instances that ran out of memory in the published runs (no log)")
    ap.add_argument("--keep-lp", action="store_true", help="keep the LP files (they can be large)")
    ap.add_argument("--sizes-only", action="store_true", help="only compare model sizes, do not run CPLEX")
    ap.add_argument("--allow-other-version", action="store_true")
    ap.add_argument("--gzip-lp", action="store_true",
                    help="write the model as .lp.gz (the 15 out-of-memory models are 18-121 GB as plain text)")
    ap.add_argument("--model", choices=models.NAMES, default="original",
                    help="original = the MILP of Mallah et al. (reproduction); compact or perhour = our MILPs")
    a = ap.parse_args()

    pub = paths.published_logs()
    out = os.path.abspath(a.out)
    for sub in ("models", "logs", "sols"):
        os.makedirs(os.path.join(out, sub), exist_ok=True)
    res_path = os.path.join(out, "results.jsonl")
    done = set()
    if os.path.exists(res_path):
        done = {json.loads(line)["instance"] for line in open(res_path) if line.strip()}

    exe = None
    if not a.sizes_only:
        exe = find_cplex(a.cplex)
        if not exe or not os.path.exists(exe):
            sys.exit("CPLEX executable not found: pass --cplex PATH or set $CPLEX (CPLEX_Studio201/cplex/bin/<platform>/cplex)")
        ver = cplex_version(exe)
        print(f"CPLEX: {exe}  version {ver}  ({platform.system()})")
        if ver != "20.1.0.0" and not a.allow_other_version:
            sys.exit(f"Found CPLEX {ver}; the published runs used 20.1.0.0. Use 20.1 (or --allow-other-version).")

    route_sets = [55, 105, 1590] if a.routes == "all" else [int(x) for x in a.routes.split(",")]
    for nr in route_sets:
        xlsx = paths.xlsx_path(a.data, nr)
        rd = bp.load_routes(xlsx)
        wb = openpyxl.load_workbook(xlsx, read_only=False, data_only=True)
        sheets = rd["sheets"] if a.sheets == "ALL" else a.sheets.split(",")
        for sh in sheets:
            name = f"{sh}-{nr}"
            P = pub.get(name)
            if P is None and not a.include_oom:
                continue
            if name in done and not a.sizes_only:
                print(f"{name}: already in results.jsonl, skipped")
                continue
            inst = bp.load_instance(xlsx, sh, wb)
            if a.sizes_only:
                info = models.builder(a.model)(inst, rd, (sh, nr), dry=True, count_nnz=False)
                print(f"{name}: cols {info['cols']} (published {P['cols'] if P else '-'})  "
                      f"rows {info['rows']} (published {P['rows'] if P else '-'})")
                continue
            lp_rel = "models/" + name + (".lp.gz" if a.gzip_lp else ".lp")
            if os.environ.get("BULKPORT_TMP"):     # the compute node's own disk: the home folder only gets results
                lp_rel = os.path.join(os.environ["BULKPORT_TMP"], os.path.basename(lp_rel))
            t0 = time.time()
            info = models.builder(a.model)(inst, rd, (sh, nr), os.path.join(out, lp_rel))
            json.dump(info["map"], open(os.path.join(out, "models", name + ".map.json"), "w"))
            build_s = time.time() - t0
            log_rel = "logs/" + name + ".log"
            sol_rel = "sols/" + name + ".sol"
            for p in (log_rel, sol_rel):
                if os.path.exists(os.path.join(out, p)):
                    os.remove(os.path.join(out, p))
            cmds = [f"set logfile {log_rel}", f"read {lp_rel}", "display problem stats",
                    f"set timelimit {a.timelimit:g}", f"set threads {a.threads}",
                    "optimize", "set output writelevel 3", f"write {sol_rel}", "quit"]
            print(f"{name}: model {info['rows']} rows x {info['cols']} cols, solving ...", flush=True)
            t1 = time.time()
            with open(os.path.join(out, "logs", name + ".stdout.txt"), "w") as so:
                subprocess.run([exe, "-c", *cmds], cwd=out, stdout=so, stderr=subprocess.STDOUT)
            run_s = time.time() - t1
            text = open(os.path.join(out, "logs", name + ".stdout.txt"), encoding="utf-8", errors="replace").read()
            C = parse_cplex_log(text)
            rec = {"instance": name, "model": a.model, "host": socket.gethostname(), "cpu": cpu_model(),
                   "build_sec": round(build_s, 1), "run_sec": round(run_s, 1),
                   "rows_written": info["rows"], "cols_written": info["cols"], **{f"cplex_{k}": v for k, v in C.items()}}
            if os.path.exists(os.path.join(out, sol_rel)):
                vals = read_sol(os.path.join(out, sol_rel))
                sol = mo.decode(vals, info["map"], rd["routes"], inst)
                chk = bp.check_solution(inst, rd, sol)
                issues = [s for s in chk["issues"] if "not transported" not in s and "cannot check" not in s]
                multi = sum(1 for d in sol["demands"] for q in d["qualities"] if q["n_starts"] > 1)
                if multi:
                    issues.append(f"{multi} qualities start more than once")
                rec.update({"checker_obj": round(chk["obj"], 4), "checker_issues": issues[:5],
                            "unserved": sum(1 for d in sol["demands"] if d["qualities"][0]["route"] is None)})
            if P:
                # their "obj =" line is printed with 6 significant digits; compare with the exact sum of
                # the per-demand costs printed in the same file (equal to CPLEX's incumbent in their log)
                rec.update({"paper_status": P["status"], "paper_obj": P["obj_from_demands"],
                            "paper_obj_printed": P["obj_printed"], "paper_solve_sec": P["solve_sec"],
                            "paper_ticks": P["ticks"], "paper_first_incumbent": P["first_incumbent"],
                            "paper_rows": P["rows"], "paper_cols": P["cols"],
                            "paper_reduced": P["reduced_rows_cols_nnz"]})
                if C["obj"] is not None:
                    rec["obj_match"] = abs(C["obj"] - P["obj"]) <= 1e-6 * max(1.0, abs(P["obj"]))
                rec["reduced_match"] = C["reduced_rows_cols_nnz"] == P["reduced_rows_cols_nnz"]
                rec["first_incumbent_match"] = (C["first_incumbent"] is not None and
                                                abs(C["first_incumbent"] - P["first_incumbent"]) < 1e-6)
            with open(res_path, "a") as fh:
                fh.write(json.dumps(rec) + "\n")
            print(f"   status {C['status_text']}  obj {C['obj']}  (published {P['obj'] if P else '-'}, "
                  f"status {P['status'] if P else '-'})  time {C['solve_sec']} s (published {P['solve_sec'] if P else '-'})  "
                  f"checker {'OK' if rec.get('checker_issues') == [] else rec.get('checker_issues')}", flush=True)
            if not a.keep_lp and os.path.exists(os.path.join(out, lp_rel)):
                os.remove(os.path.join(out, lp_rel))
        wb.close()
    if not a.sizes_only and os.path.exists(res_path):
        summarize(res_path, os.path.join(out, "summary.csv"))


def summarize(res_path, csv_path):
    """One line per run in csv_path, and the comparison with the published runs on the screen.
    Fields named paper_* are those of the published run (data/published_logs.json)."""
    R = [json.loads(line) for line in open(res_path) if line.strip()]
    cols = ["instance", "paper_status", "cplex_status_like_paper", "paper_obj", "cplex_obj", "obj_match",
            "cplex_bound", "paper_solve_sec", "cplex_solve_sec", "paper_ticks", "cplex_ticks", "checker_obj",
            "unserved", "first_incumbent_match", "reduced_match", "paper_reduced", "cplex_reduced_rows_cols_nnz",
            "paper_rows", "rows_written", "paper_cols", "cols_written", "cplex_out_of_memory"]
    with open(csv_path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in R:
            w.writerow(r)
    opt = [r for r in R if r.get("paper_status") == 2]
    tl = [r for r in R if r.get("paper_status") == 1]
    ok = lambda r: r.get("checker_issues") == []
    print(f"\n{len(R)} instances run -> {csv_path}")
    print(f"  proven optimal in the published runs: {len(opt)}; same optimal value here: "
          f"{sum(1 for r in opt if r.get('obj_match') and r.get('cplex_status_like_paper') == 2)}")
    if tl:
        better = sum(1 for r in tl if r.get("cplex_obj") is not None and r["cplex_obj"] < r["paper_obj"] - 1e-6)
        worse = sum(1 for r in tl if r.get("cplex_obj") is not None and r["cplex_obj"] > r["paper_obj"] + 1e-6)
        print(f"  stopped at the time limit in the published runs: {len(tl)}; here better {better}, equal "
              f"{sum(1 for r in tl if r.get('obj_match'))}, worse {worse}, solved to optimality "
              f"{sum(1 for r in tl if r.get('cplex_status_like_paper') == 2)}")
    print(f"  checker clean: {sum(1 for r in R if ok(r))}/{len(R)}; same first incumbent: "
          f"{sum(1 for r in R if r.get('first_incumbent_match'))}/{len(R)}; same presolved size: "
          f"{sum(1 for r in R if r.get('reduced_match'))}/{len(R)}")


if __name__ == "__main__":
    main()
