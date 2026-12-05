"""Read the 111 CPLEX logs and solutions published with the dataset (02-Results/01-Rdq_Results/Res_*.txt) into
data/published_logs.json: per instance, the CPLEX version and threads, the model size (rows and columns before
presolve), the presolved size, the first incumbent, the status (2 optimal, 1 time limit), the objective as
printed and as the exact sum of the per-demand costs, the solve time and ticks.

  python src/parse_published_logs.py [--out data/published_logs.json]
"""
import argparse
import glob
import json
import os
import re

import bulkport as bp
import paths


def first(pattern, text, cast=float):
    m = re.search(pattern, text)
    return cast(m.group(1)) if m else None


def parse(path):
    text = open(path, encoding="utf-8", errors="replace").read().replace("\r\n", "\n")
    elim = re.search(r"MIP Presolve eliminated (\d+) rows and (\d+) columns", text)
    red = re.search(r"Reduced MIP has (\d+) rows, (\d+) columns, and (\d+) nonzeros", text)
    eliminated = [int(elim.group(1)), int(elim.group(2))] if elim else None
    reduced = [int(x) for x in red.groups()] if red else None
    # each aggregator substitution of the first presolve also removes one row and one column
    subs = first(r"Aggregator did (\d+) substitutions", text[:red.end()] if red else "", int) or 0
    sol = bp.parse_result(path)
    exact = sum(float(v) for v in re.findall(r"Objective value\[\d+\] = ([-\d.e+]+)", text))
    # a served demand whose period lines are missing: the file stops early (I6-14-55)
    truncated = any(any(q["route"] is not None for q in d["qualities"]) and not d["Y"] for d in sol["demands"])
    return {"cols": eliminated[1] + subs + reduced[1] if elim and red else None,
            "first_incumbent": first(r"Found incumbent of value ([-\d.e+]+)", text),
            "minutes": sol["minutes"], "obj": sol["obj"], "obj_from_demands": round(exact, 6),
            "obj_printed": sol["obj"], "presolve_eliminated": eliminated, "reduced_rows_cols_nnz": reduced,
            "result_file_truncated": truncated,
            "rows": eliminated[0] + subs + reduced[0] if elim and red else None,
            "solve_sec": first(r"Total \(root\+branch&cut\) =\s*([\d.]+) sec\.", text),
            "status": sol["status"], "threads": first(r"using up to (\d+) threads", text, int),
            "ticks": first(r"Total \(root\+branch&cut\) =\s*[\d.]+ sec\. \(([\d.]+) ticks\)", text),
            "version": first(r"Version identifier: (\S+)", text, str)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default=paths.DATA, help="folder m69nbt37tz-1 of the Mendeley dataset")
    ap.add_argument("--out", default=paths.PUBLISHED_LOGS)
    a = ap.parse_args()
    out = {}
    for p in sorted(glob.glob(os.path.join(paths.published_results_dir(a.data), "Res_*.txt"))):
        out[os.path.basename(p)[4:-4]] = parse(p)
    with open(a.out, "w") as f:
        json.dump(out, f, indent=1, sort_keys=True)
    print(f"{len(out)} published runs -> {a.out}")


if __name__ == "__main__":
    main()
