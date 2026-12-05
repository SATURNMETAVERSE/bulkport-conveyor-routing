"""Generate the 36 longer-horizon instances (scaling.replicate) and the task list of their runs.

  python src/make_horizons.py [--sizes]

Writes data/longer-horizons/<base>x<k>-<routes>.json, the four 38-demand instances I17-38, I19-38, I20-38 and
I21-38 of each network repeated k = 2, 4, 8 times (30, 60 and 120 days), and slurm/tasks/horizons.txt, one
run per line "<solver> <model> <seed> <instance.json>": CP-SAT with seeds 1-3 and CP Optimizer with seed 1 on
the interval model, CPLEX on the compact and per-hour MILPs, and CPLEX on the original MILP for k = 2 only
(it already exceeds 32 GB at k = 2). --sizes also writes data/longer-horizons/sizes.csv: demands, qualities,
CP intervals, and the rows, columns and nonzeros of the compact MILP.
"""
import argparse
import csv
import os
import time

import bulkport as bp
import milp_compact
import paths
import scaling


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default=paths.DATA, help="folder m69nbt37tz-1 of the Mendeley dataset")
    ap.add_argument("--out", default=paths.HORIZONS)
    ap.add_argument("--tasks", default=os.path.join(paths.REPO, "slurm", "tasks", "horizons.txt"))
    ap.add_argument("--bases", default="I17-38,I19-38,I20-38,I21-38")
    ap.add_argument("--k", default="2,4,8")
    ap.add_argument("--sizes", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    ks = [int(x) for x in a.k.split(",")]
    paths_k, sizes = [], []
    for nr in paths.NETWORKS:
        xlsx = paths.xlsx_path(a.data, nr)
        rd = bp.load_routes(xlsx)
        for base in a.bases.split(","):
            inst0 = bp.load_instance(xlsx, base)
            for k in ks:
                inst = scaling.replicate(inst0, k)
                p = os.path.join(a.out, f"{inst.sheet}-{nr}.json")
                scaling.save(inst, p, nr, scaling.H0 * k, base, k)
                paths_k.append((k, nr, os.path.relpath(p, paths.REPO)))
                if a.sizes:
                    scaling.set_horizon(scaling.H0 * k)
                    t = time.time()
                    info = milp_compact.build(inst, rd, (inst.sheet, nr), dry=True)
                    nq = sum(len(d.qualities) for d in inst.demands)
                    nint = sum(len(bp.candidate_routes(rd["routes"], q)) for d in inst.demands for q in d.qualities)
                    sizes.append({"instance": f"{inst.sheet}-{nr}", "k": k, "horizon_h": scaling.H0 * k,
                                  "demands": len(inst.demands), "qualities": nq, "cp_route_intervals": nint,
                                  "compact_rows": info["rows"], "compact_cols": info["cols"],
                                  "compact_nnz": info["nnz"]})
                    print(sizes[-1], f"({time.time() - t:.0f} s)", flush=True)
                    scaling.set_horizon(scaling.H0)
    paths_k.sort()
    P = [p for _, _, p in paths_k]
    P2 = [p for k, _, p in paths_k if k == 2]
    lines = ([f"cpsat interval 1 {p}" for p in P] + [f"cplex compact 0 {p}" for p in P]
             + [f"cpo interval 1 {p}" for p in P] + [f"cplex original 0 {p}" for p in P2]
             + [f"cplex perhour 0 {p}" for p in P]
             + [f"cpsat interval {s} {p}" for s in (2, 3) for p in P])
    os.makedirs(os.path.dirname(a.tasks), exist_ok=True)
    open(a.tasks, "w").write("\n".join(lines) + "\n")
    if sizes:
        with open(os.path.join(a.out, "sizes.csv"), "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(sizes[0]))
            w.writeheader()
            w.writerows(sizes)
    print(f"{len(P)} instances in {a.out}, {len(lines)} runs in {a.tasks}")


if __name__ == "__main__":
    main()
