"""Bounds of the original MILP in the CPLEX logs published with the dataset: the root LP, the bound after the root
cuts, the final bound and incumbent, the number of nodes and the root and branch-and-cut times.

  python analysis/bounds/root_bounds.py      -> results/bounds/original_root_bounds.csv
"""
import argparse
import csv
import glob
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, "src"))
import paths  # noqa: E402

NUM = re.compile(r"^-?\d+(\.\d+)?(e[+-]?\d+)?$", re.I)
FIELDS = ["instance", "paper_status", "paper_obj", "root_lp", "root_bound", "final_bound", "final_inc", "nodes",
          "rootlp_sec", "root_sec", "bc_sec"]


def isnum(s):
    return bool(NUM.match(s)) and abs(float(s)) < 1e70


def parse(path):
    """Bounds and incumbents from the node log of one published run; None if the log has no node log."""
    lines = open(path, errors="replace").read().splitlines()
    try:
        h = next(i for i, l in enumerate(lines) if re.match(r"^\s*Node\s+Left\s+Objective", l))
    except StopIteration:
        return None
    rec = {"root_lp": None, "root_bound": None, "final_bound": None, "final_inc": None, "nodes": 0,
           "root_sec": None, "bc_sec": None, "rootlp_sec": None}
    for l in lines[:h]:
        m = re.search(r"Root relaxation solution time = ([\d.]+) sec", l)
        if m:
            rec["rootlp_sec"] = float(m.group(1))
    for l in lines[h + 1:]:
        if re.match(r"^\s*(GUB|Clique|Cover|Implied|Flow|Mixed|Zero|Gomory|Lift|Multi|Root node|Parallel|Sequential)", l):
            break                                   # end of the node log: the cut summary follows
        t = l.replace("*", " ").split()
        if not t or not re.match(r"^\d+\+?$", t[0]):
            continue
        node = int(t[0].rstrip("+"))
        heur = t[0].endswith("+")
        rec["nodes"] = max(rec["nodes"], node)
        bound = inc = None
        if "Cuts:" in t:
            if isnum(t[2]):
                bound = float(t[2])
            if len(t) > 4 and isnum(t[4]) and t[3].isdigit():
                inc = float(t[4])
        elif t[-1].endswith("%"):
            k = len(t) - 1
            if heur:            # node+ left bestint bestbound gap
                if isnum(t[k - 1]):
                    bound = float(t[k - 1])
                if isnum(t[k - 2]):
                    inc = float(t[k - 2])
            else:               # node left obj [iinf] [bestint] bestbound itcnt gap
                if isnum(t[k - 2]):
                    bound = float(t[k - 2])
                if k - 3 >= 3 and isnum(t[k - 3]):
                    inc = float(t[k - 3])
        if node == 0 and not heur and rec["root_lp"] is None and len(t) > 2 and isnum(t[2]):
            rec["root_lp"] = float(t[2])
        if bound is not None:
            if node == 0:
                rec["root_bound"] = bound if rec["root_bound"] is None else max(rec["root_bound"], bound)
            rec["final_bound"] = bound if rec["final_bound"] is None else max(rec["final_bound"], bound)
        if inc is not None:
            rec["final_inc"] = inc if rec["final_inc"] is None else min(rec["final_inc"], inc)
    for i, l in enumerate(lines):
        if l.startswith("Root node processing"):
            m = re.search(r"Real time\s*=\s*([\d.]+)", lines[i + 1])
            rec["root_sec"] = float(m.group(1)) if m else None
        if l.startswith("Parallel b&c") or l.startswith("Sequential b&c"):
            m = re.search(r"Real time\s*=\s*([\d.]+)", lines[i + 1])
            rec["bc_sec"] = float(m.group(1)) if m else None
    return rec


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default=paths.DATA, help="folder m69nbt37tz-1 of the Mendeley dataset")
    ap.add_argument("--out", default=os.path.join(REPO, "results", "bounds", "original_root_bounds.csv"))
    a = ap.parse_args()
    rows = []
    for p in sorted(glob.glob(os.path.join(paths.published_results_dir(a.data), "Res_*.txt"))):
        name = os.path.basename(p)[4:-4]
        r = parse(p)
        if r is None:
            print("no node log:", name)
            continue
        pub = paths.published_log(name)
        r.update({"instance": name, "paper_status": "OPT" if pub["status"] == 2 else "TL",
                  "paper_obj": pub["obj_from_demands"]})
        rows.append(r)
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k) for k in FIELDS})
    print(len(rows), "logs parsed ->", a.out)


if __name__ == "__main__":
    main()
