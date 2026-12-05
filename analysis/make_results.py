"""Every result number and results table of the paper, generated from analysis/runs.csv (merge_runs.py).

  python analysis/make_results.py

Writes, in analysis/generated/ (no number of the paper is typed by hand):
  paper-macros.tex             every result number quoted in the text, as LaTeX macros
  table-repro.tex              reproduction of the original MILP, per network
  summary/table-summary.tex    instances proven optimal by each method, per network
  table-open.tex               the 37 instances left open by Mallah et al., one row per instance
  ablation/table-ablation.tex  CP-SAT on the four formulations, per network
  table-horizons.tex           longer horizons, per horizon
  table-replan.tex             re-planning, per event and network
  figdata/cactus-*.dat         instances proven optimal over time (the cactus figure)
  summary-paper.csv            every macro with its value and a note, for checking
  main_runs.csv, ablation_runs.csv, repro.csv   the per-instance values behind the tables
The script also asserts the facts that the text states (for instance, that every optimum agrees across methods).
"""
import math
import os
import re

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
TL, TL_REPLAN = 21600.0, 600.0
OUT = os.path.join(HERE, "generated")
for sub in ("", "summary", "ablation", "figdata"):
    os.makedirs(os.path.join(OUT, sub), exist_ok=True)
df = pd.read_csv(os.path.join(HERE, "runs.csv"))
df["cost"] = df["checker_obj"].where(df["checker_obj"].notna(), df["obj"])
df["solved"] = (df["status"] == "OPT").astype(int)
NET = {55: "55 routes", 105: "105 routes", 1590: "1590 routes"}
macros, summary = [], []


# ---------------------------------------------------------------- formatting
def num(x, dec=0):
    """LaTeX number with {,} thousands separators."""
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "--"
    s = f"{x:,.{dec}f}"
    return s.replace(",", "{,}")


def tsec(t):
    """A time in seconds, with the precision a reader needs."""
    if t is None or (isinstance(t, float) and math.isnan(t)):
        return "--"
    if t < 0.1:
        return "$<$0.1"
    if t < 10:
        return f"{t:.1f}"
    return num(t, 0)


def pct(x):
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "--"
    return (f"{x:.1f}" if abs(x) < 10 else num(x, 0)) + r"\%"


def excess(cost, o):
    """Final cost above the optimum, as a cell: '0.0%' when the optimum was found but not proven."""
    e = (cost - o) / max(o, 1e-9) * 100
    return pct(0.0) if e < 0.05 else "+" + pct(e)


def define(name, value, note=""):
    macros.append(f"\\newcommand{{\\{name}}}{{{value}}}" + (f"  % {note}" if note else "") + "\n")
    summary.append({"macro": name, "value": value, "note": note})


def close(a, b, rel=1e-4):
    return abs(a - b) <= rel * max(1.0, abs(a), abs(b))


def exact(a, b):
    """Equal up to rounding: the plans have the same cost, not only within the 0.01% gap of CPLEX."""
    return close(a, b, 1e-6)


def tl_cell(cost, o):
    """A run stopped at the time limit: 'TL' and the cost of its final solution above the optimum."""
    if cost is None or (isinstance(cost, float) and math.isnan(cost)):
        return "TL"
    return "TL\\," + excess(cost, o) if o > 0 else "TL"


# ---------------------------------------------------------------- optima (CP-SAT, every seed proven)
cps = df[(df.experiment == "comparison") & (df.method == "cpsat")]
assert (cps.status == "OPT").all() and len(cps) == 378
spread = cps.groupby("instance").cost.agg(lambda c: c.max() - c.min())
assert (spread < 1e-6).all(), "CP-SAT seeds disagree on an optimum"
opt = cps.groupby("instance").cost.first()
inst_info = cps.drop_duplicates("instance").set_index("instance")[["network", "paper_status", "paper_obj", "base"]]
open_insts = sorted(inst_info.index[inst_info.paper_status != 2], key=lambda i: (inst_info.network[i], int(i.split("-")[1]), int(i[1:].split("-")[0])))
assert len(open_insts) == 37
define("resCPSATopt", (cps.groupby("instance").solved.min() == 1).sum(), "instances proven optimal by CP-SAT in every seed")
define("resCPSATmax", num(cps.time.max(), 0), f"s, slowest CP-SAT run: {cps.loc[cps.time.idxmax(), 'instance']}")
define("resCPSATmaxInst", cps.loc[cps.time.idxmax(), "instance"])
med_cps = cps.groupby("instance").time.median()
define("resCPSAThardMedian", tsec(med_cps[open_insts].median()), "s, median over the 37 open instances of the median over seeds")
define("resCPSAThardMax", num(med_cps[open_insts].max(), 0), "s, largest per-instance median on the open instances")
define("resCPSATunderOne", int((med_cps < 1.0).sum()), "instances whose median CP-SAT time is under 1 s")

# ---------------------------------------------------------------- reproduction of the original MILP
r32 = df[df.experiment == "reproduction-32GB"].set_index("instance")
r64 = df[df.experiment == "reproduction-64GB"].set_index("instance")
o32 = df[df.experiment == "reproduction-32GB-oom"].set_index("instance")
rep = []
for i, row in inst_info.iterrows():
    paper = {2: "OPT", 1: "TL"}.get(row.paper_status, "OOM")
    if i in r64.index:
        r = r64.loc[i]; ours = "OPT64" if r.status == "OPT" else "MEM"
    elif i in r32.index:
        r = r32.loc[i]; ours = {"OPT": "OPT", "FEAS": "TL"}.get(r.status, "MEM")
    else:
        r = o32.loc[i]; ours = "OPT" if r.status == "OPT" else "MEM"
    rep.append({"instance": i, "network": row.network, "paper": paper, "ours": ours, "cost": r.cost,
                "time": r.time, "first_match": r.first_incumbent_match,
                "cplex_first": r.cplex_first_incumbent, "paper_first": r.paper_first_incumbent,
                "paper_obj": row.paper_obj, "opt": opt[i]})
rep = pd.DataFrame(rep).set_index("instance")
rep.to_csv(os.path.join(OUT, "repro.csv"))
proved = rep.ours.isin(["OPT", "OPT64"])
define("resReproOptAll", proved.sum(), "original MILP proven optimal by CPLEX, 32 or 64 GB")
define("resReproOptThirtyTwo", (rep.ours == "OPT").sum(), "original MILP proven optimal by CPLEX at 32 GB")
define("nReproMem", (rep.ours.isin(["MEM", "OPT64"]) & (rep.paper != "OOM")).sum(), "runs stopped for memory at 32 GB on instances with a published log")
define("nReproOptSixtyFour", (rep.ours == "OPT64").sum(), "of these, proven optimal at 64 GB")
define("nReproMemSixtyFour", ((rep.ours == "MEM") & (rep.index.isin(r64.index))).sum(), "of these, stopped again at 64 GB")
po = rep[rep.paper == "OPT"]
same = po[po.ours.isin(["OPT", "OPT64"])]
nsame = sum(close(c, p) for c, p in zip(same.cost, same.paper_obj))
define("resReproOpt", f"{nsame} of {len(same)}", "published optima found again (instances we proved)")
assert all(exact(c, o) for c, o in zip(rep[proved].cost, rep[proved].opt)), "CPLEX optimum differs from CP-SAT"
fi = rep[rep.cplex_first.notna() & rep.paper_first.notna()]
fmatch = sum(close(a, b, 1e-9) for a, b in zip(fi.cplex_first, fi.paper_first))
define("resReproFirst", f"{fmatch} of {len(fi)}", "same first incumbent as the published log")
define("resReproFirstDiff", ", ".join(fi.index[[not close(a, b, 1e-9) for a, b in zip(fi.cplex_first, fi.paper_first)]]))
pt = rep[rep.paper == "TL"]
define("resReproTL", (pt.ours == "TL").sum(), "published time-limit runs that stop at the limit again")
define("resReproTLclosed", pt.ours.isin(["OPT", "OPT64"]).sum(), "published time-limit runs now proven optimal")
define("resReproTLclosedInst", ", ".join(pt.index[pt.ours.isin(["OPT", "OPT64"])]))
define("resReproTLmem", (pt.ours == "MEM").sum())
define("resReproOptTL", (po.ours == "TL").sum(), "published optima that our run does not prove within 6 h")
define("resReproOptTLInst", ", ".join(po.index[po.ours == "TL"]))
define("resReproOptMem", (po.ours == "MEM").sum(), "published optima beyond 64 GB on our cluster")

lines = ["% generated by make_results.py from runs.csv; do not edit\n",
         "\\begin{tabular}{@{}lrrrrrrr@{}}\n\\toprule\n",
         " & \\multicolumn{3}{c}{Published} & \\multicolumn{4}{c}{This study} \\\\\n",
         "\\cmidrule(lr){2-4}\\cmidrule(l){5-8}\n",
         "Network & Opt. & TL & OOM & Opt. & Opt.\\,64 & TL & Mem. \\\\\n\\midrule\n"]
for net in (55, 105, 1590, None):
    s = rep if net is None else rep[rep.network == net]
    if net is None:
        lines.append("\\midrule\n")
    c = lambda col, v: (s[col] == v).sum()
    lines.append(f"{'Total' if net is None else NET[net]} & {c('paper','OPT')} & {c('paper','TL')} & {c('paper','OOM')} & "
                 f"{c('ours','OPT')} & {c('ours','OPT64')} & {c('ours','TL')} & {c('ours','MEM')} \\\\\n")
lines.append("\\bottomrule\n\\end{tabular}\n")
open(os.path.join(OUT, "table-repro.tex"), "w").writelines(lines)

# ---------------------------------------------------------------- main comparison on the 126 instances
main = df[df.experiment == "comparison"]
cpo = main[main.method == "cpoptimizer"]; cmp_ = main[main.method == "cplex-compact"].set_index("instance")
hr = main[main.method == "cplex-perhour"].set_index("instance")
define("resHourlyOpt", hr.solved.sum(), "instances proven optimal by CPLEX on the per-hour MILP")
define("resHourlyOpen", hr.loc[open_insts].solved.sum())
define("resHourlyOpenMedian", tsec(hr.loc[open_insts][hr.loc[open_insts].solved == 1].time.median()), "s, median over open instances it proves")
define("resHourlyOpenMax", num(hr.loc[open_insts][hr.loc[open_insts].solved == 1].time.max(), 0))
un = hr[hr.solved == 0]
define("resHourlyUnsolved", ", ".join(un.index))
define("resHourlyUnsolvedGap", pct(((un.cost - opt[un.index]) / opt[un.index] * 100).max()), "final cost above the optimum")
assert all(exact(c, opt[i]) for i, c in hr[hr.solved == 1].cost.items())
bh = [i for i in inst_info.index if hr.loc[i].solved]
rh = pd.Series({i: hr.loc[i].time / max(med_cps[i], 0.01) for i in bh})
define("resHourlyMedianAll", tsec(hr[hr.solved == 1].time.median()), "s, median time of the per-hour MILP over the instances it proves")
define("resHourlyUnderMinute", int((hr[hr.solved == 1].time < 60).sum()), "instances proven by the per-hour MILP within a minute")
define("resHourlySpeedMed", num(rh.median(), 0), f"median ratio per-hour CPLEX time / CP-SAT median time, {len(bh)} instances both prove")
define("resStrongOpt", cmp_.solved.sum())
define("resStrongHard", f"{cmp_.loc[open_insts].solved.sum()} of the {len(open_insts)}", "open instances proven by CPLEX on the compact MILP")
both = [i for i in open_insts if cmp_.loc[i].solved]
ratio = pd.Series({i: cmp_.loc[i].time / max(med_cps[i], 0.01) for i in both})
define("resStrongSpeedMed", num(ratio.median(), 0), "median ratio compact-CPLEX time / CP-SAT median time, open instances both prove")
define("resStrongSpeedRange", f"{num(ratio.min(), 0)} to {num(ratio.max(), 0)}")
uc = cmp_[cmp_.solved == 0]
g = ((uc.cost - opt[uc.index]) / opt[uc.index] * 100)
define("resStrongWorstGap", pct(g.max()), f"compact MILP, largest final excess over the optimum: {g.idxmax()}")
define("resStrongWorstInst", g.idxmax())
assert all(exact(c, opt[i]) for i, c in cmp_[cmp_.solved == 1].cost.items())
cpo_inst = cpo.groupby("instance").solved
define("resCPOany", (cpo_inst.max() == 1).sum(), "instances proven optimal by CP Optimizer in at least one seed")
define("resCPOall", (cpo_inst.min() == 1).sum(), "... in every seed")
define("resCPOopenAny", (cpo_inst.max()[open_insts] == 1).sum())
assert all(exact(c, opt[i]) for i, c in cpo[cpo.solved == 1].set_index("instance").cost.items())
med_cpo = cpo.groupby("instance").time.median()
define("resCPOhardMedian", tsec(med_cpo[[i for i in open_insts if cpo_inst.min()[i] == 1]].median()), "s, open instances proven in every seed")

# inputs of results2tex (counts per network) and plot_data (time profile)
rows = []
for i, r in rep.iterrows():
    rows.append({"instance": i, "family": NET[r.network], "method": "CPLEX, original MILP", "seed": 0,
                 "solved": int(r.ours == "OPT"), "time": r.time if r.ours == "OPT" else TL})   # 32 GB, like the others
lab = {"cplex-compact": "CPLEX, compact MILP", "cplex-perhour": "CPLEX, per-hour MILP", "cpoptimizer": "CP Optimizer",
       "cpsat": "CP-SAT"}
for (m, i), s in main.groupby(["method", "instance"]):
    # one row per instance; with several seeds, the instance counts as proven only if every seed proves it,
    # at the median time of its runs (the same rule for the table and the figure)
    solved = int(s.solved.min() == 1)
    rows.append({"instance": i, "family": NET[s.network.iloc[0]], "method": lab[m], "seed": 0,
                 "solved": solved, "time": s.time.median() if solved else TL})
mr = pd.DataFrame(rows)
mr.to_csv(os.path.join(OUT, "main_runs.csv"), index=False)

# ---------------------------------------------------------------- open instances, one row per instance
def milp_cell(r):
    if r is None:
        return "--"
    if r["status"] == "OPT":
        return tsec(r["time"])
    if r["status"] == "FEAS" and not math.isnan(r["cost"]):
        return tl_cell(r["cost"], r["opt"])
    return "OOM"


def multi_cell(sub, o):
    """Median time over seeds if the median run is proven; otherwise the median excess over the optimum."""
    if sub.solved.sum() * 2 > len(sub):
        return tsec(sub.time.median())
    return tl_cell(sub.cost.median(), o)


lines = ["% generated by make_results.py from runs.csv; do not edit\n",
         "\\begin{tabular}{@{}lrrrrrrr@{}}\n\\toprule\n",
         "Instance & Optimum & Published & \\multicolumn{3}{c}{CPLEX} & CP Opt. & CP-SAT \\\\\n",
         "\\cmidrule(lr){4-6}\n",
         " & & & original & compact & per-hour & median & median (max) \\\\\n\\midrule\n"]
cur = None
for i in open_insts:
    net = inst_info.network[i]
    if net != cur:
        if cur is not None:
            lines.append("\\midrule\n")
        lines.append(f"\\multicolumn{{8}}{{@{{}}l}}{{\\emph{{{NET[net]}}}}} \\\\\n"); cur = net
    o = opt[i]; rp = rep.loc[i]
    pub = "OOM" if rp.paper == "OOM" else tl_cell(rp.paper_obj, o)
    ours = {"OPT": tsec(rp.time), "OPT64": tsec(rp.time) + "$^{a}$", "TL": tl_cell(rp.cost, o),
            "MEM": "OOM"}[rp.ours]
    c = cmp_.loc[i]; h = hr.loc[i]
    lines.append(" & ".join([i, num(o, 1), pub, ours,
                             milp_cell({"status": c.status, "time": c.time, "cost": c.cost, "opt": o}),
                             milp_cell({"status": h.status, "time": h.time, "cost": h.cost, "opt": o}),
                             multi_cell(cpo[cpo.instance == i], o),
                             f"{tsec(med_cps[i])} ({tsec(cps[cps.instance == i].time.max())})"]) + " \\\\\n")
lines.append("\\bottomrule\n\\end{tabular}\n")
open(os.path.join(OUT, "table-open.tex"), "w").writelines(lines)

# ---------------------------------------------------------------- ablation: CP-SAT, seed 1, four formulations
ab = df[(df.experiment == "ablation") & (df.seed == 1)]
rows = []
form = {"cpsat-original": "Original MILP", "cpsat-compact": "Compact MILP", "cpsat-perhour": "Per-hour MILP"}
for m, name in form.items():
    s = ab[ab.method == m].set_index("instance")
    for i in inst_info.index:
        if i in s.index:
            r = s.loc[i]; rows.append({"instance": i, "family": NET[inst_info.network[i]], "method": name, "seed": 1,
                                       "solved": r.solved, "time": r.time if r.solved else TL, "status": r.status})
        else:   # no result file: the job hit the 7.5-hour Slurm limit (sacct: TIMEOUT)
            rows.append({"instance": i, "family": NET[inst_info.network[i]], "method": name, "seed": 1,
                         "solved": 0, "time": TL, "status": "JOB_TIME_LIMIT"})
for _, r in cps[cps.seed == 1].iterrows():
    rows.append({"instance": r.instance, "family": NET[r.network], "method": "Interval model", "seed": 1,
                 "solved": r.solved, "time": r.time, "status": r.status})
abr = pd.DataFrame(rows)
abr.to_csv(os.path.join(OUT, "ablation_runs.csv"), index=False)
cnt = abr.groupby("method").solved.sum()
define("resAblOrig", cnt["Original MILP"]); define("resAblCompact", cnt["Compact MILP"])
define("resAblHourly", cnt["Per-hour MILP"]); define("resAblCP", cnt["Interval model"])
st = abr[abr.method == "Original MILP"].status.value_counts()
define("resAblOrigPrecheck", st.get("OOM", 0), "stopped by the memory pre-check")
define("resAblOrigKilled", st.get("NO_RESULT", 0), "killed for memory (exit code 137)")
define("resAblOrigJobLimit", st.get("JOB_TIME_LIMIT", 0), "no result: 7.5-hour job limit")
define("resAblOrigTL", st.get("FEAS", 0) + st.get("NOT_SOLVED", 0), "reached the 6-hour solver limit")
define("resAblOrigTLplan", st.get("FEAS", 0), "... of which with a plan")
assert cnt["Original MILP"] + st.get("OOM", 0) + st.get("NO_RESULT", 0) + st.get("JOB_TIME_LIMIT", 0) \
    + st.get("FEAS", 0) + st.get("NOT_SOLVED", 0) == 126, "ablation categories do not add up to 126"
for m in ("Compact MILP", "Per-hour MILP"):
    define("resAbl" + m.split()[0].replace("-", "") + "Killed", (abr[abr.method == m].status == "NO_RESULT").sum())
hs = df[(df.experiment == "ablation") & (df.method == "cpsat-perhour")]
per_seed = hs.groupby("seed").solved.sum()
define("resAblHourlySeedRange", f"{per_seed.min()} to {per_seed.max()}" if per_seed.min() != per_seed.max() else f"{per_seed.min()}")
define("resAblHourlyAny", (hs.groupby("instance").solved.max() == 1).sum())
# slowdown of each MILP relative to the interval model, on instances both prove (seed 1)
pv = abr.pivot_table(index="instance", columns="method", values="time")
sv = abr.pivot_table(index="instance", columns="method", values="solved")
for m in ("Original MILP", "Compact MILP", "Per-hour MILP"):
    ok = (sv[m] == 1) & (sv["Interval model"] == 1)
    r = (pv[m][ok] / pv["Interval model"][ok].clip(lower=0.01))
    define("resAblRatio" + m.split()[0].replace("-", ""), num(r.median(), 0), f"median time ratio {m} / interval model, {ok.sum()} instances both prove")
for _, s in ab.iterrows():
    if s.status == "OPT":
        assert exact(s.cost, opt[s.instance]), ("ablation optimum differs", s.instance)

# ---------------------------------------------------------------- longer horizons
e4 = df[df.experiment == "longer-horizons"].copy()
best = e4.groupby("instance").cost.min()
e4["excess"] = (e4.cost - e4.instance.map(best)) / e4.instance.map(best) * 100
# best plan against best bound, per instance (bounds of every method are valid for the true cost)
bb_ = e4[e4.bound.notna()].groupby("instance").bound.max()
bp_ = e4[e4.cost.notna()].groupby("instance").cost.min()
gap = ((bp_ - bb_) / bp_ * 100).clip(lower=0)
gap_k = {k: gap[[i for i in gap.index if f"x{k}-" in i]] for k in (2, 4, 8)}
assert all(len(g) == 12 for g in gap_k.values())
meths = [("cpsat", "CP-SAT"), ("cpoptimizer", "CP Opt."), ("cplex-perhour", "per-hour"),
         ("cplex-compact", "compact"), ("cplex-original", "original")]
proven_any = e4[e4.solved == 1].instance.unique()
lines = ["% generated by make_results.py from runs.csv; do not edit\n",
         "\\begin{tabular}{@{}l" + "rr" * len(meths) + "r@{}}\n\\toprule\n",
         " & " + " & ".join(f"\\multicolumn{{2}}{{c}}{{{n if n.startswith('CP') else 'CPLEX, ' + n}}}" for _, n in meths) + " & Gap \\\\\n",
         " ".join(f"\\cmidrule(lr){{{2 + 2 * j}-{3 + 2 * j}}}" for j in range(len(meths))) + "\n",
         "Horizon & " + " & ".join(["Opt. & Exc."] * len(meths)) + " & (max) \\\\\n\\midrule\n"]
for k in (2, 4, 8):
    cells = []
    for m, n in meths:
        s = e4[(e4.k == k) & (e4.method == m)]
        if s.empty:
            cells += ["--", "--"]; continue
        per_inst = s.groupby("instance")
        nopt = (per_inst.solved.max() == 1).sum()
        nplan = per_inst.cost.apply(lambda c: c.notna().any())
        exc = per_inst.excess.median()
        cells += [f"{nopt}", pct(exc.median()) + (f"$^{{{(~nplan).sum()}}}$" if (~nplan).sum() else "")]
    gk = gap_k[k]
    lines.append(f"{15 * k} days & " + " & ".join(cells) + f" & {pct(gk.median())} ({pct(gk.max())})" + " \\\\\n")
lines.append("\\bottomrule\n\\end{tabular}\n")
open(os.path.join(OUT, "table-horizons.tex"), "w").writelines(lines)
for m, n in meths:
    s = e4[e4.method == m]
    define("resExpFour" + n.replace(" ", "").replace(".", "").replace("-", "").capitalize() + "Opt", (s.groupby("instance").solved.max() == 1).sum())
    define("resExpFour" + n.replace(" ", "").replace(".", "").replace("-", "").capitalize() + "NoPlan",
           (s.cost.isna()).sum(), "runs without any plan (memory)")
define("resExpFourOpt", (e4[e4.method == "cpsat"].groupby("instance").solved.max() == 1).sum(), "CP-SAT, instances proven optimal")
define("resExpFourAnyOpt", len(proven_any), "instances proven optimal by at least one method")
og = e4[e4.method == "cplex-original"]
define("resExpFourOrigPrecheck", (og.status == "OOM").sum(), "original MILP: stopped by the memory estimate before building")
define("resExpFourOrigKilled", (og.status == "NO_RESULT").sum(), "original MILP: killed by the scheduler at 32 GB")
cse = e4[e4.method == "cpsat"].groupby("instance").solved
assert (cse.min() == cse.max()).all(), "CP-SAT seeds disagree on which longer instances are proven"
define("resExpFourCpsatEvery", int((cse.min() == 1).sum()), "proven by CP-SAT in each of its three runs")
cps_opt = e4[(e4.method == "cpsat") & (e4.solved == 1)].groupby("instance").cost.first()
ph = e4[(e4.method == "cplex-perhour") & (e4.solved == 1)].set_index("instance")
define("resExpFourHourlyConfirmed", int(sum(exact(c, cps_opt[i]) for i, c in ph.cost.items() if i in cps_opt.index)),
       "per-hour MILP optima equal to CP-SAT's exact optimum")
define("resExpFourHourlyNotExact", int(sum(not exact(c, cps_opt[i]) for i, c in ph.cost.items() if i in cps_opt.index)),
       "... within the 0.01% gap but above it")
nx = [(i, c) for i, c in ph.cost.items() if i in cps_opt.index and not exact(c, cps_opt[i])]
define("resExpFourHourlyNotExactInst", ", ".join(i for i, _ in nx))
define("resExpFourHourlyNotExactGap", ", ".join(f"{100 * (c - cps_opt[i]) / cps_opt[i]:.4f}\\%" for i, c in nx))
define("resExpFourHourlyUnconfirmed", int(sum(i not in cps_opt.index for i in ph.index)), "per-hour optima that CP-SAT does not prove")
src = e4[e4.bound.notna()].loc[lambda x: x.groupby("instance").bound.transform("max") == x.bound].groupby("instance").method.first()
for k, K in ((2, "Two"), (4, "Four"), (8, "Eight")):
    g = gap[[i for i in gap.index if f"x{k}-" in i]]
    define("resExpFourGap" + K, pct(g.median()), f"median gap of the best plan to the best bound, {15 * k} days")
    define("resExpFourGapMax" + K, pct(g.max()))
    define("resExpFourClosed" + K, int((g <= 0.01).sum()), "instances whose best plan is within 0.01% of the best bound")
define("resExpFourBoundHourly", int((src == "cplex-perhour").sum()), "instances whose best bound comes from the per-hour MILP")
define("resExpFourBoundCPSAT", int((src == "cpsat").sum()))
define("resExpFourBoundOther", int((~src.isin(["cplex-perhour", "cpsat"])).sum()))
nm = e4[(e4.method == "cpsat") & e4.cost.isna()]
define("resExpFourCPSATmemInst", ", ".join(sorted(nm.instance.unique())), f"{len(nm)} runs")
for i in proven_any:     # every proven optimum agrees across methods (within the 0.01% gap of CPLEX and CP Optimizer)
    c = e4[(e4.instance == i) & (e4.solved == 1)].cost
    assert c.max() - c.min() <= 1e-4 * max(1, c.max()), ("longer-horizon optima disagree", i)
bm = e4[e4.cost.notna()].groupby(["instance", "method"]).cost.min().unstack()
reach = bm.le(bm.min(axis=1) * (1 + 1e-4) + 1e-9, axis=0)     # the method's best plan is the best known (ties count)
define("resExpFourBestCPSAT", int(reach["cpsat"].sum()), "instances where CP-SAT finds the best known plan")
define("resExpFourBestHourly", int(reach["cplex-perhour"].sum()), "... CPLEX on the per-hour MILP")
define("resExpFourBestCPO", int(reach["cpoptimizer"].sum()), "... CP Optimizer")
define("resExpFourBestOnlyCPO", int((reach["cpoptimizer"] & ~reach.drop(columns="cpoptimizer").any(axis=1)).sum()), "... CP Optimizer alone")
for k in (2, 4, 8):
    kk = [i for i in reach.index if f"x{k}-" in i]
    define("resExpFourBestCPO" + {2: "Two", 4: "Four", 8: "Eight"}[k], int(reach.loc[kk, "cpoptimizer"].sum()))
    define("resExpFourBestCPSAT" + {2: "Two", 4: "Four", 8: "Eight"}[k], int(reach.loc[kk, "cpsat"].sum()))
define("resExpFourBestOnlyCPSAT", int((reach["cpsat"] & ~reach.drop(columns="cpsat").any(axis=1)).sum()), "... CP-SAT alone")
define("resExpFourBestOnlyHourly", int((reach["cplex-perhour"] & ~reach.drop(columns="cplex-perhour").any(axis=1)).sum()), "... per-hour MILP alone")
cpbest = bm[["cpsat", "cpoptimizer"]].min(axis=1)
define("resExpFourN", e4.instance.nunique())
define("resExpFourHourlyBeatsCP", int((bm["cplex-perhour"] < cpbest * (1 - 1e-4) - 1e-9).sum()), "instances where the per-hour MILP's plan beats both CP solvers")
define("resExpFourCPBeatsHourly", int(((cpbest < bm["cplex-perhour"] * (1 - 1e-4) - 1e-9) | bm["cplex-perhour"].isna()).sum()), "... where a CP solver's plan beats the per-hour MILP's (or it has none)")
cs = e4[e4.method == "cpsat"]
define("resExpFourCPSATruns", len(cs))
define("resExpFourCPSATinstNoPlan", int((cs.groupby("instance").cost.apply(lambda c: c.notna().sum()) == 0).sum()), "instances where no CP-SAT run has a plan")

# ---------------------------------------------------------------- re-planning
rp = df[df.experiment.str.startswith("replanning")].copy()
rp["event"] = rp.experiment.str.replace("replanning-", "", regex=False)
assert (rp.n_issues.fillna(0) == 0).all() and (rp.obj_mismatch.fillna(0) == 0).all()
rc = rp[rp.method == "cpsat"]; rx = rp[rp.method == "cplex-perhour"]
assert (rc.groupby(["event", "instance"]).cost.agg(lambda c: c.max() - c.min()) < 1e-6).all()
copt = rc.groupby(["event", "instance"]).cost.first()
agree = [close(r.cost, copt[(r.event, r.instance)]) for r in rx[rx.solved == 1].itertuples()]
define("resReplanAgree", f"{sum(agree)} of {len(agree)}", "CPLEX optima equal to CP-SAT's (within 0.01%)")
define("resReplanScen", rc.groupby(["event", "instance"]).ngroups)
define("resReplanCPopt", rc.solved.sum(), f"CP-SAT runs proven optimal, of {len(rc)}")
define("resReplanCPruns", len(rc))
define("resReplanCPmax", num(rc.time.max(), 0), f"s, slowest CP-SAT run: {rc.loc[rc.time.idxmax(), 'event']} {rc.loc[rc.time.idxmax(), 'instance']}")
define("resReplanCPmaxInst", rc.loc[rc.time.idxmax(), "instance"])
define("resReplanCPmed", tsec(rc.time.median()))
define("resReplanMILPopt", rx.solved.sum(), f"CPLEX per-hour scenarios proven optimal, of {len(rx)}")
define("resReplanMILPmed", tsec(rx.time.median()))
define("resReplanMILPunsolved", ", ".join(f"{r.instance} ({r.event})" for r in rx[rx.solved == 0].itertuples()))
define("resReplanMILPbuild", tsec(rx.run_sec.max()), "s, longest CPLEX run including reading the model")
d = rc[rc.seed == 1]
define("resReplanCostBreak", num(d[d.event == "breakdown"].delta_cost.median(), 1))
define("resReplanCostDelay", num(d[d.event == "delay"].delta_cost.median(), 1))
define("resReplanNeg", (d[d.event == "delay"].delta_cost < -1e-6).sum(), "late-vessel scenarios whose cost decreases")
define("resReplanNegBreak", (d[d.event == "breakdown"].delta_cost < -1e-6).sum())
lines = ["% generated by make_results.py from runs.csv; do not edit\n",
         "\\begin{tabular}{@{}llrrrrrr@{}}\n\\toprule\n",
         " & & \\multicolumn{3}{c}{CP-SAT, 3 seeds} & \\multicolumn{3}{c}{CPLEX, per-hour MILP} \\\\\n",
         "\\cmidrule(lr){3-5}\\cmidrule(l){6-8}\n",
         "Event & Network & Opt. & Median & Max. & Opt. & Median & Max. \\\\\n\\midrule\n"]
for ev, evn in (("breakdown", "Breakdown"), ("delay", "Late vessel")):
    for net in (55, 105, 1590):
        a = rc[(rc.event == ev) & (rc.network == net)]; b = rx[(rx.event == ev) & (rx.network == net)]
        lines.append(f"{evn if net == 55 else ''} & {net} & {a.solved.sum()}/{len(a)} & {tsec(a.time.median())} & {tsec(a.time.max())} & "
                     f"{b.solved.sum()}/{len(b)} & {tsec(b.time.median())} & {tsec(b[b.solved == 1].time.max() if b.solved.all() else TL_REPLAN)}"
                     + ("$^{a}$" if not b.solved.all() else "") + " \\\\\n")
    if ev == "breakdown":
        lines.append("\\midrule\n")
lines.append("\\bottomrule\n\\end{tabular}\n")
open(os.path.join(OUT, "table-replan.tex"), "w").writelines(lines)

# ---------------------------------------------------------------- checks over every run
define("resRunsTotal", num(len(df), 0), "runs in the archive")
define("resRunsWithPlan", num(df.cost.notna().sum(), 0))
assert int((df.n_issues.fillna(0) > 0).sum()) == 0, "the checker rejected a plan: the text says it rejected none"
define("resCheckerIssues", int((df.n_issues.fillna(0) > 0).sum()), "runs whose plan the checker rejects")
mm = df[df.obj_mismatch == 1]
define("resObjMismatchCPO", (mm.method == "cpoptimizer").sum(), "CP Optimizer runs reporting a rounded objective")
define("resObjMismatchCPLEX", mm.method.str.startswith("cplex").sum(), "CPLEX time-limit runs whose objective exceeds the plan's cost")
define("resObjMismatchMax", pct((mm[mm.method.str.startswith("cplex")].eval("(obj - checker_obj) / checker_obj") * 100).max()))

# ---------------------------------------------------------------- proven instances per network, and the cactus data
def count_table(runs, labels, path):
    """Instances proven optimal per network and method (one row per instance and method in `runs`);
    the best count of each row in bold."""
    fams = ["55 routes", "105 routes", "1590 routes"]
    cnt = runs.groupby(["family", "method"]).solved.sum().unstack()
    lines = ["% generated by make_results.py from runs.csv; do not edit\n",
             "\\begin{tabular}{l" + "r" * len(labels) + "}\n\\toprule\n",
             "Network (proven) & " + " & ".join(labels.values()) + " \\\\\n\\midrule\n"]
    for fam, vals in [(f, cnt.loc[f]) for f in fams] + [("All", cnt.loc[fams].sum())]:
        if fam == "All":
            lines.append("\\midrule\n")
        best = max(vals[m] for m in labels)
        lines.append(f"{fam} & " + " & ".join(f"\\textbf{{{vals[m]}}}" if vals[m] == best else f"{vals[m]}"
                                              for m in labels) + " \\\\\n")
    lines.append("\\bottomrule\n\\end{tabular}\n")
    open(path, "w").writelines(lines)


count_table(mr, {"CPLEX, original MILP": "Original", "CPLEX, compact MILP": "Compact", "CPLEX, per-hour MILP": "Per-hour",
                 "CP Optimizer": "CP Opt.", "CP-SAT": "CP-SAT"}, os.path.join(OUT, "summary", "table-summary.tex"))
count_table(abr, {"Original MILP": "Original", "Compact MILP": "Compact", "Per-hour MILP": "Per-hour",
                  "Interval model": "Interval"}, os.path.join(OUT, "ablation", "table-ablation.tex"))
for m in mr.method.unique():          # k-th fastest proof of each method (one row per instance, as in the table)
    t = sorted(mr[(mr.method == m) & (mr.solved == 1)].time)
    pd.DataFrame({"k": range(1, len(t) + 1), "time": t}).to_csv(
        os.path.join(OUT, "figdata", "cactus-" + re.sub(r"[^A-Za-z0-9]+", "-", m).strip("-") + ".dat"),
        sep=" ", index=False, float_format="%.6g")

with open(os.path.join(OUT, "paper-macros.tex"), "w") as f:
    f.write("% Generated by make_results.py from runs.csv. Do not edit: change the data or the script and rerun.\n")
    f.writelines(macros)
pd.DataFrame(summary).to_csv(os.path.join(OUT, "summary-paper.csv"), index=False)
print(f"{len(macros)} macros and 7 tables in {OUT}")
