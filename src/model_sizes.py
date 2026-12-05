"""Sizes of the models on the 126 published instances, and the facts of the three networks (dry builds: no file
is written, no solver is called).

  python src/model_sizes.py [--original-nnz] [--out results/checks]

Writes OUT/networks.csv (sources, destinations, pairs, routes per pair, tte, transfer times) and
OUT/model_sizes.csv, one line per instance: demands, qualities, precedences, optional intervals of the CP model,
rows and columns of the original MILP next to those of the published log, and rows, columns and nonzeros of
the compact and per-hour MILPs. The nonzeros of the original MILP take hours on the 1590-route network; they
are counted only with --original-nnz.
"""
import argparse
import csv
import os
import time

import bulkport as bp
import milp_compact
import milp_original
import milp_perhour
import paths


def network_row(rd):
    R = rd["routes"]
    pairs = {(r.source, r.destination) for r in R}
    return {"routes": len(R), "equipment": len(rd["equipment"]), "tte": rd["tte"],
            "ttr_min": min(r.ttr for r in R), "ttr_max": max(r.ttr for r in R),
            "sources": len({r.source for r in R}), "destinations": len({r.destination for r in R}),
            "pairs": len(pairs),
            "max_routes_per_pair": max(sum(1 for r in R if (r.source, r.destination) == p) for p in pairs),
            "max_equipment_per_route": max(len(r.equipment) for r in R)}


def instance_row(inst, rd, sheet, nr, original_nnz):
    key = (sheet, nr)
    R = rd["routes"]
    Q = [q for d in inst.demands for q in d.qualities]
    cands = [len(bp.candidate_routes(R, q)) for q in Q]
    kinds = [d.name.split("_")[0] for d in inst.demands]
    o = milp_original.build(inst, rd, key, dry=True, count_nnz=original_nnz)
    c = milp_compact.build(inst, rd, key, dry=True)
    h = milp_perhour.build(inst, rd, key, dry=True)
    pub = paths.published_log(f"{sheet}-{nr}") or {}
    return {"instance": f"{sheet}-{nr}", "network": nr, "demands": len(inst.demands),
            "vessels": kinds.count("Vessel"), "stocks": kinds.count("Stock"), "trucks": kinds.count("Truck"),
            "qualities": len(Q), "precedences": len(inst.precedences), "cp_intervals": sum(cands),
            "qualities_without_route": sum(1 for x in cands if x == 0),
            "original_rows": o["rows"], "original_cols": o["cols"],
            "original_nnz": o["nnz"] if original_nnz else "",
            "published_rows": pub.get("rows", ""), "published_cols": pub.get("cols", ""),
            "compact_rows": c["rows"], "compact_cols": c["cols"], "compact_nnz": c["nnz"],
            "perhour_rows": h["rows"], "perhour_cols": h["cols"], "perhour_nnz": h["nnz"]}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default=paths.DATA, help="folder m69nbt37tz-1 of the Mendeley dataset")
    ap.add_argument("--out", default=os.path.join(paths.REPO, "results", "checks"))
    ap.add_argument("--original-nnz", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    nets, rows = [], []
    for nr in paths.NETWORKS:
        xlsx = paths.xlsx_path(a.data, nr)
        rd = bp.load_routes(xlsx)
        nets.append(network_row(rd))
        for sheet in rd["sheets"]:
            t0 = time.time()
            rows.append(instance_row(bp.load_instance(xlsx, sheet), rd, sheet, nr, a.original_nnz))
            print(rows[-1]["instance"], f"{time.time() - t0:.0f} s", flush=True)
    for name, data in (("networks.csv", nets), ("model_sizes.csv", rows)):
        with open(os.path.join(a.out, name), "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(data[0]))
            w.writeheader()
            w.writerows(data)
    print(f"{len(rows)} instances -> {a.out}/model_sizes.csv, {a.out}/networks.csv")


if __name__ == "__main__":
    main()
