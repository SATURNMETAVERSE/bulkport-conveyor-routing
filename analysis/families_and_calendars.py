"""The two experiments on the per-hour rows: leaving out each family (tardiness, links, windows) and changing the
vessel calendar.

  python analysis/families_and_calendars.py
     -> results/checks/cplex-root-bounds.csv   root bounds read from the CPLEX logs, one line per run
        analysis/generated/families-macros.tex
        analysis/generated/table-families.tex
        analysis/generated/table-calendars.tex

Leave-one-out: CPLEX solves the per-hour MILP without one family of per-hour rows on the 126 instances (1-hour
limit); those rows are then written as in the compact MILP. The compact MILP (no family per hour) and the full
per-hour MILP are the comparison runs, counted as proven when CPLEX proved them within 1 hour. The bounds are
medians over the 52 instances of results/bounds/lp_variants.csv, as fractions of the optimum proven by CP-SAT:
the LP relaxation solved by HiGHS (lp_relaxations.py), and the root bound of CPLEX after presolve (first LP at
node 0) and before branching (last LP at node 0, after the root cuts). A run solved at the root, or in presolve,
has the optimum as its root bound. The root bounds of the compact and per-hour MILPs come from their runs with
calendar c1, which is the published calendar: no vessel arrives before hour 64, so the first window (1, 25) of
the published calendar is never used, and c1 gives the same optima and LP bounds on all 52 instances (checked
below).

Calendars: c0 has no closure, c1 closes hours 140-200 like the published calendar, c3 also closes hours 265-295
(src/make_calendars.py).
"""
import csv
import gzip
import os
import re
import statistics as st

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
RES = os.path.join(REPO, "results")
GEN = os.path.join(HERE, "generated")
LIMIT = 3600.0
NUM = r"[-+]?\d+(?:\.\d+)?(?:e[-+]?\d+)?"
NODE0 = re.compile(r"^\s*\*?\s*0\s+\d+\s+(" + NUM + r"|integral)\s+\d+\s")   # node 0, not a heuristic line (0+)
CAL = re.compile(r"^(I\d+-\d+)c(\d)-(\d+)$")
# variant -> (experiment, method) of analysis/runs.csv, and the HiGHS LP column of lp_variants.csv
VARIANTS = [("compact", ("comparison", "cplex-compact"), "strong"),
            ("noW", ("leave-one-out", "cplex-perhour-no-windows"), "seq"),
            ("noL", ("leave-one-out", "cplex-perhour-no-links"), "tw"),
            ("noT", ("leave-one-out", "cplex-perhour-no-tardiness"), "lw"),
            ("perhour", ("comparison", "cplex-perhour"), "win")]


def root_bounds(log_gz):
    """(first LP value at node 0, last LP value at node 0, root LP integral)."""
    vals, integral = [], False
    with gzip.open(log_gz, "rt", errors="replace") as f:
        for line in f:
            m = NODE0.match(line)
            if m:
                if m.group(1) == "integral":
                    integral = True
                else:
                    vals.append(float(m.group(1)))
    return (vals[0] if vals else None), (vals[-1] if vals else None), integral


def pct(x):
    return f"{100 * x:.0f}\\%"


def fmt(x):
    return f"{x:,.0f}".replace(",", "{,}")


def main():
    runs = list(csv.DictReader(open(os.path.join(HERE, "runs.csv"))))
    opt = {r["instance"]: float(r["checker_obj"]) for r in runs
           if r["experiment"] in ("comparison", "calendars") and r["method"] == "cpsat" and r["seed"] in ("1", "")
           and r["status"] == "OPT"}
    lpv = {r["instance"]: r for r in csv.DictReader(open(os.path.join(RES, "bounds", "lp_variants.csv")))}
    names52 = sorted(lpv)

    # root bounds from the CPLEX logs
    logs = []
    for folder, key in (("leave-one-out/cplex-perhour-no-windows", "noW"), ("leave-one-out/cplex-perhour-no-links", "noL"),
                        ("leave-one-out/cplex-perhour-no-tardiness", "noT"), ("calendars/cplex-compact", "compact"),
                        ("calendars/cplex-perhour", "perhour")):
        base = os.path.join(RES, folder)
        for name in sorted(os.listdir(base)):
            p = os.path.join(base, name, "cplex.log.gz")
            if os.path.exists(p):
                first, last, integral = root_bounds(p)
                logs.append({"folder": folder, "variant": key, "instance": name, "root_presolved": first,
                             "root_cuts": last, "root_integral": int(integral)})
    os.makedirs(os.path.join(RES, "checks"), exist_ok=True)
    with open(os.path.join(RES, "checks", "cplex-root-bounds.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(logs[0]))
        w.writeheader()
        w.writerows(logs)

    def ratio(r, k):
        o = opt[r["instance"]]
        if r["root_integral"] and k == "root_cuts" or r[k] is None:
            return 1.0                      # the root LP (after cuts) is integral, or no LP was needed
        return min(1.0, r[k] / o)

    root = {}
    for key, _, _ in VARIANTS:
        if key in ("compact", "perhour"):
            R = [dict(r, instance=CAL.sub(r"\1-\3", r["instance"])) for r in logs
                 if r["variant"] == key and CAL.match(r["instance"]).group(2) == "1"]
        else:
            R = [r for r in logs if r["variant"] == key and r["instance"] in lpv]
        assert sorted(r["instance"] for r in R) == names52, key
        root[key] = (st.median(ratio(r, "root_presolved") for r in R), st.median(ratio(r, "root_cuts") for r in R))

    # proven within one hour on the 126 instances
    by = {key: {r["instance"]: r for r in runs if (r["experiment"], r["method"]) == em} for key, em, _ in VARIANTS}
    solved = {key: {i for i, r in R.items() if r["status"] == "OPT" and float(r["time"]) <= LIMIT} for key, R in by.items()}
    for key, R in by.items():
        assert len(R) == 126, key
    common = set.intersection(*solved.values())
    med_common = {key: st.median(float(by[key][i]["time"]) for i in common) for key in by}
    tol = {key: sum(1 for i in solved[key] if abs(float(by[key][i]["checker_obj"]) - opt[i]) > 1e-6 * max(1, opt[i]))
           for key in by}
    tol_runs = [(key, i) for key in by for i in solved[key]
                if abs(float(by[key][i]["checker_obj"]) - opt[i]) > 1e-6 * max(1, opt[i])]

    # calendars
    cal = {}
    for r in runs:
        if r["experiment"] == "calendars":
            cal.setdefault((r["method"], r["calendar"]), {})[r["base"] + "-" + r["network"]] = r
    lpc = {}
    for v in ("compact", "tl", "perhour"):
        for r in csv.DictReader(open(os.path.join(RES, "calendars", "bounds", f"lp_{v}.csv"))):
            m = CAL.match(r["instance"])
            lpc[(m.group(1) + "-" + m.group(3), "c" + m.group(2), v)] = float(r["lp_obj"])
    lp_pub = {}
    for v in ("compact", "tl", "perhour"):
        for r in csv.DictReader(open(os.path.join(RES, "bounds", f"lp_{v}.csv"))):
            lp_pub[(r["instance"], v)] = float(r["lp_obj"])
    cals = ("c0", "c1", "c3")
    calopt = {(n, c): float(cal[("cpsat", c)][n]["checker_obj"]) for c in cals for n in names52}
    for n in names52:                                     # c1 is the published calendar
        assert abs(calopt[(n, "c1")] - opt[n]) <= 1e-6 * max(1, opt[n]), n
        for v in ("compact", "tl", "perhour"):
            assert abs(lpc[(n, "c1", v)] - lp_pub[(n, v)]) <= 1e-6 * max(1, lp_pub[(n, v)]), (n, v)
    same_lp = {v: sum(1 for n in names52 if max(lpc[(n, c, v)] for c in cals) - min(lpc[(n, c, v)] for c in cals)
                      <= 1e-6 * max(1, lpc[(n, "c1", v)])) for v in ("compact", "tl", "perhour")}
    assert all(calopt[(n, c)] > 0 for n in names52 for c in cals)
    lpr = {(c, v): st.median(lpc[(n, c, v)] / calopt[(n, c)] for n in names52) for c in cals for v in ("compact", "tl", "perhour")}
    proven = {(m, c): sum(1 for r in cal[(m, c)].values() if r["status"] == "OPT")
              for m in ("cplex-compact", "cplex-perhour", "cpsat") for c in cals}
    medopt = {c: st.median(calopt[(n, c)] for n in names52) for c in cals}
    cpsat_med = st.median(float(r["time"]) for c in cals for r in cal[("cpsat", c)].values())
    cpsat_max = max(float(r["time"]) for c in cals for r in cal[("cpsat", c)].values())

    m = {"famN": "126", "famLPN": str(len(names52)), "famCommon": str(len(common)), "famLimitH": "1"}
    for key, _, _ in VARIANTS:
        K = key[0].upper() + key[1:]
        m[f"famProven{K}"] = str(len(solved[key]))
        m[f"famRoot{K}"] = pct(root[key][0])
        m[f"famCuts{K}"] = pct(root[key][1])
        m[f"famMed{K}"] = f"{med_common[key]:.1f}"
    m["famLostNoL"] = str(len(solved["perhour"] - solved["noL"]))
    m["famLostNoW"] = str(len(solved["perhour"] - solved["noW"]))
    m["famLostNoT"] = str(len(solved["perhour"] - solved["noT"]))
    m["famNotExact"] = str(len(tol_runs))
    m["famNotExactRun"] = ", ".join(f"{i}" for _, i in tol_runs)
    m["famNotExactGap"] = ", ".join(f"{100 * (float(by[k][i]['checker_obj']) - opt[i]) / opt[i]:.3f}\\%" for k, i in tol_runs)
    for c, C in zip(cals, ("Open", "Pub", "Tight")):
        m[f"cal{C}Opt"] = fmt(medopt[c])
        for v, V in (("compact", "Compact"), ("tl", "NoW"), ("perhour", "Perhour")):
            m[f"cal{C}LP{V}"] = pct(lpr[(c, v)])
        m[f"cal{C}ProvenCompact"] = str(proven[("cplex-compact", c)])
        m[f"cal{C}ProvenPerhour"] = str(proven[("cplex-perhour", c)])
        m[f"cal{C}ProvenCPSAT"] = str(proven[("cpsat", c)])
    for c, C in zip(cals, ("Open", "Pub", "Tight")):         # CPLEX root bounds of the compact MILP per calendar
        for key, K in (("compact", "Compact"), ("perhour", "Perhour")):
            R = [r for r in logs if r["variant"] == key and CAL.match(r["instance"]).group(2) == c[1]]
            o = lambda r: calopt[(CAL.sub(r"\1-\3", r["instance"]), c)]
            rat = lambda r, k: 1.0 if (r["root_integral"] and k == "root_cuts" or r[k] is None) else min(1.0, r[k] / o(r))
            assert len(R) == len(names52), (key, c)
            m[f"cal{C}Root{K}"] = pct(st.median(rat(r, "root_presolved") for r in R))
            m[f"cal{C}Cuts{K}"] = pct(st.median(rat(r, "root_cuts") for r in R))
    m["calSameLPCompact"] = str(same_lp["compact"])
    m["calSameLPNoW"] = str(same_lp["tl"])
    m["calSameLPPerhour"] = str(same_lp["perhour"])
    m["calCPSATMed"] = f"{cpsat_med:.1f}"
    m["calCPSATMax"] = fmt(cpsat_max)
    m["calRuns"] = str(sum(len(cal[("cpsat", c)]) for c in cals))
    os.makedirs(GEN, exist_ok=True)
    with open(os.path.join(GEN, "families-macros.tex"), "w") as f:
        f.write("% generated by analysis/families_and_calendars.py -- do not edit by hand\n")
        for k, v in m.items():
            f.write(f"\\newcommand{{\\{k}}}{{{v}}}\n")

    lp = lambda col: pct(st.median(float(lpv[n][col]) for n in names52))
    rows = [("Original MILP", "--", "\\lpOrigRoot", "\\lpOrigCuts", "--"),
            ("None: compact MILP", lp("strong"), m["famRootCompact"], m["famCutsCompact"], m["famProvenCompact"]),
            ("$t$", lp("tight"), "--", "--", "--"),
            ("$l$", lp("l"), "--", "--", "--"),
            ("$w$", lp("w"), "--", "--", "--"),
            ("$t,l$ (no $w$)", lp("seq"), m["famRootNoW"], m["famCutsNoW"], m["famProvenNoW"]),
            ("$t,w$ (no $l$)", lp("tw"), m["famRootNoL"], m["famCutsNoL"], m["famProvenNoL"]),
            ("$l,w$ (no $t$)", lp("lw"), m["famRootNoT"], m["famCutsNoT"], m["famProvenNoT"]),
            ("$t,l,w$: per-hour MILP", lp("win"), m["famRootPerhour"], m["famCutsPerhour"], m["famProvenPerhour"])]
    lines = ["% generated by analysis/families_and_calendars.py -- do not edit by hand\n",
             "\\begin{tabular}{@{}lrrrr@{}}\n\\toprule\n",
             "Rows per hour & LP & \\multicolumn{2}{c}{CPLEX root bound} & Proven \\\\\n",
             "\\cmidrule(lr){3-4}\n",
             " & & presolved & after cuts & in 1~h \\\\\n\\midrule\n"]
    for i, r in enumerate(rows):
        lines.append(" & ".join(r) + " \\\\\n")
        if i in (0, 4):
            lines.append("\\midrule\n")
    lines.append("\\bottomrule\n\\end{tabular}\n")
    open(os.path.join(GEN, "table-families.tex"), "w").writelines(lines)

    lines = ["% generated by analysis/families_and_calendars.py -- do not edit by hand\n",
             "\\begin{tabular}{@{}lrrrrrrrr@{}}\n\\toprule\n",
             "Calendar & Median & \\multicolumn{3}{c}{LP bound / optimum} & Compact, & \\multicolumn{3}{c}{Proven in 1~h} \\\\\n",
             "\\cmidrule(lr){3-5}\\cmidrule(l){7-9}\n",
             " & optimum & compact & $t,l$ & per-hour & root cuts & compact & per-hour & CP-SAT \\\\\n\\midrule\n"]
    for c, C, label in zip(cals, ("Open", "Pub", "Tight"), ("No closure", "Published", "Extra closure")):
        lines.append(f"{label} & {m[f'cal{C}Opt']} & {m[f'cal{C}LPCompact']} & {m[f'cal{C}LPNoW']} & "
                     f"{m[f'cal{C}LPPerhour']} & {m[f'cal{C}CutsCompact']} & {m[f'cal{C}ProvenCompact']} & {m[f'cal{C}ProvenPerhour']} & "
                     f"{m[f'cal{C}ProvenCPSAT']} \\\\\n")
    lines.append("\\bottomrule\n\\end{tabular}\n")
    open(os.path.join(GEN, "table-calendars.tex"), "w").writelines(lines)
    print(open(os.path.join(GEN, "families-macros.tex")).read())
    print(open(os.path.join(GEN, "table-families.tex")).read())
    print(open(os.path.join(GEN, "table-calendars.tex")).read())
    print("CPLEX optimal runs not at the exact optimum:", tol_runs, "| tolerance stops per variant:", tol)


if __name__ == "__main__":
    main()
