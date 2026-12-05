"""The facts of the benchmark and the sizes of the models, as LaTeX macros, and Table 1 of the paper.

  python analysis/make_constants.py
     -> analysis/generated/constants-macros.tex, analysis/generated/table-bench.tex

Inputs: data/published_logs.json (the CPLEX logs published with the dataset), results/checks/networks.csv and
results/checks/model_sizes.csv (src/model_sizes.py), results/checks/original-milp-sizes-oom-instances.csv (sizes of
the original MILP on the instances that ran out of memory in Mallah et al.), the audits of
results/checks/published-plans-in-original-milp.csv and cpsat-plans-in-compact-and-perhour-milp.csv, and
results/checks/highs-on-perhour-milp.csv.
"""
import csv
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
CHK = os.path.join(REPO, "results", "checks")
OUT = os.path.join(HERE, "generated")
sys.path.insert(0, os.path.join(REPO, "src"))

import replan  # noqa: E402


def rd(name):
    return list(csv.DictReader(open(os.path.join(CHK, name))))


def fmt(x):
    return f"{x:,}".replace(",", "{,}")


def mega(x, unit="million"):
    return f"{x / 1e6:.1f}~{unit}"


def short(x):
    """Columns as in Table 1: 0.16 M, 2.4 M, 23.9 k."""
    if x >= 1e6:
        v = x / 1e6
        return (f"{v:.2f}" if v < 1 else f"{v:.1f}") + "\\,M"
    return f"{x / 1e3:.1f}\\,k"


def horizon_facts(sz):
    """Sizes of the longer-horizon instances: demands and qualities from their files, optional intervals as k
    copies of the base instance, and the compact MILP of the largest one from its CPLEX run."""
    import glob
    best = (0, 0, "")
    for f in glob.glob(os.path.join(REPO, "data", "longer-horizons", "*.json")):
        dem = json.load(open(f))["demands"]
        best = max(best, (sum(len(d["qualities"]) for d in dem), len(dem), os.path.basename(f)[:-5]))
    base = {r["instance"]: I_(r, "cp_intervals") for r in sz}
    ints = max(int(k) * base[f"{b}-{n}"] for b, k, n in
               (__import__("re").match(r"(I\d+-\d+)x(\d+)-(\d+)$", os.path.basename(f)[:-5]).groups()
                for f in glob.glob(os.path.join(REPO, "data", "longer-horizons", "*.json"))))
    runs = [r for r in csv.DictReader(open(os.path.join(HERE, "runs.csv")))
            if r["experiment"] == "longer-horizons" and r["method"] == "cplex-compact" and r["cols"]]
    big = max(runs, key=lambda r: float(r["cols"]))
    return {"hzQualMax": fmt(best[0]), "hzDemandsMax": fmt(best[1]), "hzIntMax": fmt(ints),
            "hzCompactColsMax": mega(float(big["cols"])), "hzCompactNnzMax": f"{float(big['nnz']) / 1e9:.1f}~billion"}


def I_(r, k):
    return int(float(r[k]))


def main():
    pub = json.load(open(os.path.join(REPO, "data", "published_logs.json")))
    nets = {int(r["routes"]): r for r in rd("networks.csv")}
    sz = rd("model_sizes.csv")
    assert len(sz) == 126
    oom = rd("original-milp-sizes-oom-instances.csv")
    audit = rd("published-plans-in-original-milp.csv")
    hourly = rd("cpsat-plans-in-compact-and-perhour-milp.csv")
    highs = rd("highs-on-perhour-milp.csv")
    I = lambda r, k: int(float(r[k]))

    n_handled = len(pub)
    n_opt = sum(v["status"] == 2 for v in pub.values())
    n_tl = sum(v["status"] == 1 for v in pub.values())
    assert n_opt + n_tl == n_handled
    # reconstruction: columns and rows of our original MILP against the published logs
    logged = [r for r in sz if r["published_cols"]]
    assert len(logged) == n_handled
    assert all(I(r, "original_cols") == I(r, "published_cols") for r in logged), "column counts differ"
    extra = [I(r, "original_rows") - I(r, "published_rows") for r in logged]
    assert min(extra) >= 0
    extra_pct = max((I(r, "original_rows") - I(r, "published_rows")) / I(r, "published_rows") * 100 for r in logged)
    # sizes over the 126 instances (original MILP of the out-of-memory instances: rows and columns are counted
    # by model_sizes.py for all instances; nonzeros of the largest come from the dedicated count)
    cols_orig = {r["instance"]: I(r, "original_cols") for r in sz}
    nnz_oom = [int(r["paper_nnz"]) for r in oom]
    m = {"nInst": len(sz), "nHandled": n_handled, "nPaperOpt": n_opt, "nTL": n_tl, "nOOM": len(sz) - n_handled,
         "nOpen": len(sz) - n_opt, "nEquip": int(nets[55]["equipment"]), "Hmax": 360,
         "paperColsMax": mega(max(cols_orig.values())),
         "paperNnzMax": mega(max(nnz_oom) / 1e3, "billion"),
         "paperNnzOOM": f"{min(nnz_oom) / 1e9:.1f} to {max(nnz_oom) / 1e9:.1f}~billion",
         "strongColsMax": fmt(max(I(r, "compact_cols") for r in sz)),
         "strongNnzMax": mega(max(I(r, "compact_nnz") for r in sz)),
         "cpIntMax": fmt(max(I(r, "cp_intervals") for r in sz)),
         "nAudited": len(audit), "nAuditRows": mega(sum(int(r["rows_checked"]) for r in audit)),
         "reconColsEqual": len(logged), "reconRowsEqual": sum(e == 0 for e in extra),
         "reconRowsExtraPct": f"{extra_pct:.0f}\\%" if extra_pct >= 0.95 else f"{extra_pct:.1f}\\%",
         "reconRowsExtraMax": fmt(max(extra)),
         "hourlyRowsMax": fmt(max(I(r, "perhour_rows") for r in sz)),
         "hourlyNnzMax": mega(max(I(r, "perhour_nnz") for r in sz)),
         "hourlyNnzExtraMax": f"{max((I(r, 'perhour_nnz') - I(r, 'compact_nnz')) / I(r, 'compact_nnz') * 100 for r in sz):.1f}\\%",
         "hourlyRowsRatioMax": f"{max(I(r, 'perhour_rows') / I(r, 'compact_rows') for r in sz):.1f}",
         "nHourlyChecked": sum(r["ok"] == "True" for r in hourly),
         "nHighsHourly": sum(r["match"] == "True" for r in highs),
         "nHighsHourlyOpen": sum(pub.get(r["instance"], {}).get("status") == 1 for r in highs if r["match"] == "True"),
         "maxEquipRoute": int(nets[55]["max_equipment_per_route"]),
         "nHighsOrig": sum(r["match"] == "True" for r in rd("highs-on-original-milp.csv")),
         "highsOrigMax": fmt(int(max(float(r["highs_obj"]) for r in rd("highs-on-original-milp.csv")))),
         "nPubAboveHundredK": sum((v.get("obj_from_demands") or 0) > 100000 for v in pub.values()),
         "qualMin": min(I(r, "qualities") for r in sz), "qualMax": max(I(r, "qualities") for r in sz),
         "precMin": min(I(r, "precedences") for r in sz), "precMax": max(I(r, "precedences") for r in sz),
         **horizon_facts(sz),
         # settings of the experiments (src/replan.py and the Slurm scripts)
         "replanHours": replan.L_BREAK, "replanTL": 600, "resCPSATseeds": 3}
    assert replan.L_BREAK == replan.DELAY
    assert all(r["pass"] == "True" for r in audit) and len(hourly) == m["nHourlyChecked"]
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "constants-macros.tex"), "w") as f:
        f.write("% generated by analysis/make_constants.py -- do not edit by hand\n")
        for k, v in m.items():
            f.write(f"\\newcommand{{\\{k}}}{{{v}}}\n")

    def rng(vals, unit):
        """A range in one unit, as in Table 1: 0.16--2.4 M, 1.5--23.9 k."""
        div = 1e6 if unit == "M" else 1e3
        f = lambda x: f"{x / div:.2f}" if x / div < 1 else f"{x / div:.1f}"
        return f"{f(min(vals))}--{f(max(vals))}\\,{unit}"
    rows = [("Sources / destinations", lambda n: f"{nets[n]['sources']} / {nets[n]['destinations']}"),
            ("Source--destination pairs", lambda n: nets[n]["pairs"]),
            ("Max.\\ routes per pair", lambda n: nets[n]["max_routes_per_pair"]),
            ("Expected transfer time $\\tte$ (h)", lambda n: f"{float(nets[n]['tte']):.2f}"),
            None,
            ("Original MILP, columns", lambda n: rng([I(r, "original_cols") for r in sz if int(r["network"]) == n], "M")),
            ("Compact MILP, columns", lambda n: rng([I(r, "compact_cols") for r in sz if int(r["network"]) == n], "k")),
            ("CP model, optional intervals", lambda n: "--".join(str(f([I(r, "cp_intervals") for r in sz if int(r["network"]) == n])) for f in (min, max)))]
    lines = ["% generated by analysis/make_constants.py -- do not edit by hand\n",
             "\\begin{tabular}{@{}lrrr@{}}\n\\toprule\n", " & 55 routes & 105 routes & 1590 routes \\\\\n\\midrule\n"]
    for row in rows:
        if row is None:
            lines.append("\\midrule\n")
            continue
        lines.append(row[0] + " & " + " & ".join(str(row[1](n)) for n in (55, 105, 1590)) + " \\\\\n")
    lines.append("\\bottomrule\n\\end{tabular}\n")
    open(os.path.join(OUT, "table-bench.tex"), "w").writelines(lines)
    print(open(os.path.join(OUT, "constants-macros.tex")).read())
    print("".join(lines))


if __name__ == "__main__":
    main()
