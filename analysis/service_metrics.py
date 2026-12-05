"""The service that the plans deliver: demands served, vessels left unserved, on-time completions, and the
waiting, tardiness and non-service parts of the cost.

  python analysis/service_metrics.py [--data DATA]
     -> results/checks/service.csv            one line per instance and plan
        analysis/generated/service-macros.tex
        analysis/generated/table-service.tex

For each of the 126 instances it reads the optimal plan of CP-SAT (comparison runs, seed 1) and, when it exists,
the plan published with the dataset, and recomputes both with the checker of src/bulkport.py. A demand is on time
when it is served with no tardiness. The cost of an unserved demand is its non-service cost (Section 3).
"""
import argparse
import collections
import csv
import json
import os
import sys

import openpyxl

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(REPO, "src"))

import bulkport as bp  # noqa: E402
import paths  # noqa: E402

OUT_CSV = os.path.join(REPO, "results", "checks", "service.csv")
GEN = os.path.join(HERE, "generated")
KINDS = ("Vessel", "Stock", "Truck")


def metrics(inst, rd, sol):
    chk = bp.check_solution(inst, rd, sol)
    s = chk["service"]
    issues = [x for x in chk["issues"] if "not transported" not in x]       # an unserved demand is not an error
    row = {"cost": chk["obj"], "n_issues": len(issues), "demands": len(s),
           "served": sum(d["served"] for d in s), "on_time": sum(d["served"] and d["T"] <= 1e-6 for d in s),
           "wait_cost": sum(d["wait_cost"] for d in s if d["served"]),
           "tard_cost": sum(d["tard_cost"] for d in s if d["served"]),
           "nonservice_cost": sum(d["wait_cost"] + d["tard_cost"] for d in s if not d["served"])}
    for k in KINDS:
        row[f"{k.lower()}s"] = sum(d["kind"] == k for d in s)
        row[f"{k.lower()}s_unserved"] = sum(d["kind"] == k and not d["served"] for d in s)
    return row


def fmt(x):
    return f"{x:,.0f}".replace(",", "{,}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default=paths.DATA, help="folder m69nbt37tz-1 of the dataset")
    a = ap.parse_args()
    runs = list(csv.DictReader(open(os.path.join(HERE, "runs.csv"))))
    cpsat = {r["instance"]: r for r in runs
             if r["experiment"] == "comparison" and r["method"] == "cpsat" and r["seed"] == "1"}
    rows = []
    for n in paths.NETWORKS:
        xlsx = paths.xlsx_path(a.data, n)
        wb = openpyxl.load_workbook(xlsx, read_only=False, data_only=True)
        rd = bp.load_routes(xlsx)
        for name in sorted((i for i in cpsat if i.endswith(f"-{n}")), key=lambda i: [int(x) for x in i[1:].split("-")]):
            inst = bp.load_instance(xlsx, name.rsplit("-", 1)[0], wb=wb)
            sol = json.load(open(os.path.join(REPO, "results", "comparison", "cpsat", name + "-s1", "solution.json")))
            m = metrics(inst, rd, sol)
            assert m["n_issues"] == 0 and abs(m["cost"] - float(cpsat[name]["checker_obj"])) <= 1e-6 * max(1, m["cost"]), name
            rows.append({"instance": name, "network": n, "plan": "optimal", "published_status": "", **m})
            log = paths.published_log(name)
            res = os.path.join(paths.published_results_dir(a.data), f"Res_{name}.txt")
            if log and os.path.exists(res):
                m = metrics(inst, rd, bp.parse_result(res))
                rows.append({"instance": name, "network": n, "plan": "published",
                             "published_status": "OPT" if log.get("status") == 2 else "TL", **m})
        wb.close()
    os.makedirs(os.path.dirname(OUT_CSV), exist_ok=True)
    with open(OUT_CSV, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    opt = [r for r in rows if r["plan"] == "optimal"]
    pub = {r["instance"]: r for r in rows if r["plan"] == "published"}
    tl = [r for r in opt if r["instance"] in pub and pub[r["instance"]]["published_status"] == "TL"]
    tot = lambda R, k: sum(r[k] for r in R)
    cost = tot(opt, "cost")
    m = {"svInst": len(opt), "svDemands": fmt(tot(opt, "demands")), "svServed": fmt(tot(opt, "served")),
         "svServedPct": f"{100 * tot(opt, 'served') / tot(opt, 'demands'):.1f}\\%",
         "svOnTime": fmt(tot(opt, "on_time")),
         "svOnTimePct": f"{100 * tot(opt, 'on_time') / tot(opt, 'served'):.1f}\\%",
         "svVessels": fmt(tot(opt, "vessels")), "svVesselsUnserved": fmt(tot(opt, "vessels_unserved")),
         "svStocksUnserved": fmt(tot(opt, "stocks_unserved")), "svTrucksUnserved": fmt(tot(opt, "trucks_unserved")),
         "svInstAllServed": str(sum(r["served"] == r["demands"] for r in opt)),
         "svInstUnserved": str(sum(r["served"] < r["demands"] for r in opt)),
         "svUnserved": fmt(tot(opt, "demands") - tot(opt, "served")),
         "svShareWait": f"{100 * tot(opt, 'wait_cost') / cost:.1f}\\%",
         "svShareTard": f"{100 * tot(opt, 'tard_cost') / cost:.1f}\\%",
         "svShareNonservice": f"{100 * tot(opt, 'nonservice_cost') / cost:.1f}\\%",
         "svTLN": str(len(tl)),
         "svTLUnservedPub": fmt(sum(pub[r["instance"]]["demands"] - pub[r["instance"]]["served"] for r in tl)),
         "svTLUnservedOpt": fmt(sum(r["demands"] - r["served"] for r in tl)),
         "svTLLatePub": fmt(sum(pub[r["instance"]]["served"] - pub[r["instance"]]["on_time"] for r in tl)),
         "svTLLateOpt": fmt(sum(r["served"] - r["on_time"] for r in tl)),
         "svTLCostPub": fmt(sum(pub[r["instance"]]["cost"] for r in tl)), "svTLCostOpt": fmt(sum(r["cost"] for r in tl)),
         "svTLCostCut": f"{100 * (1 - sum(r['cost'] for r in tl) / sum(pub[r['instance']]['cost'] for r in tl)):.0f}\\%"}
    os.makedirs(GEN, exist_ok=True)
    with open(os.path.join(GEN, "service-macros.tex"), "w") as f:
        f.write("% generated by analysis/service_metrics.py -- do not edit by hand\n")
        for k, v in m.items():
            f.write(f"\\newcommand{{\\{k}}}{{{v}}}\n")

    # table: optimal plans grouped by the number of demands of the instance
    by = collections.defaultdict(list)
    for r in opt:
        by[r["demands"]].append(r)
    lines = ["% generated by analysis/service_metrics.py from results/checks/service.csv -- do not edit\n",
             "\\begin{tabular}{@{}rrrrrrr@{}}\n\\toprule\n",
             "Demands & Served & On time & Vessels & \\multicolumn{3}{c}{Share of the cost} \\\\\n",
             "\\cmidrule(l){5-7}\n",
             " & & & unserved & Waiting & Tardiness & Non-service \\\\\n\\midrule\n"]
    for nd in sorted(by):
        R = by[nd]
        c = tot(R, "cost")
        share = (lambda k: f"{100 * tot(R, k) / c:.1f}\\%") if c > 0 else (lambda k: "--")
        assert len(R) == 21, nd
        lines.append(f"{nd} & {100 * tot(R, 'served') / tot(R, 'demands'):.1f}\\% & "
                     f"{100 * tot(R, 'on_time') / tot(R, 'served'):.1f}\\% & {tot(R, 'vessels_unserved')} & "
                     f"{share('wait_cost')} & {share('tard_cost')} & {share('nonservice_cost')} \\\\\n")
    lines.append("\\midrule\n")
    lines.append(f"All & {m['svServedPct']} & {m['svOnTimePct']} & {m['svVesselsUnserved']} & "
                 f"{m['svShareWait']} & {m['svShareTard']} & {m['svShareNonservice']} \\\\\n")
    lines.append("\\bottomrule\n\\end{tabular}\n")
    open(os.path.join(GEN, "table-service.tex"), "w").writelines(lines)
    print(open(os.path.join(GEN, "service-macros.tex")).read())
    print("".join(lines))
    print("published plans with checker issues:", [(r["instance"], r["n_issues"]) for r in pub.values() if r["n_issues"]])


if __name__ == "__main__":
    main()
