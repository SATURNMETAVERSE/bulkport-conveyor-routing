"""Linear relaxations of the compact MILP and of the per-hour MILP with any subset of its three families of per-hour
rows (Table "LP bound as a fraction of the optimum" of the paper and the calendar experiment), solved with HiGHS.

  python analysis/bounds/lp_relaxations.py --variants compact,perhour            # instances of instances.txt
  python analysis/bounds/lp_relaxations.py --variants lw I7-8-55 I9-16-105
  python analysis/bounds/lp_relaxations.py --variants perhour data/calendars/I14-16c3-55.json

An instance is a published one (I7-8-55) or an instance file (data/calendars, data/longer-horizons).
Variants: compact, perhour, and the per-hour MILP with only some families of per-hour rows, named by their
letters t (tardiness), l (links), w (windows): t, l, w, tl, tw, lw. The names tardiness (= t), links (= tl)
and perhour-no-tardiness (= lw), perhour-no-links (= tw), perhour-no-windows (= tl) are also accepted.
Each variant appends one line per instance to OUT_DIR/lp_<variant>.csv (an instance already there is skipped).
"""
import argparse
import csv
import functools
import os
import sys
import tempfile
import time
import types

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, "src"))
import highspy  # noqa: E402

import bulkport as bp  # noqa: E402
import milp_compact  # noqa: E402
import milp_perhour  # noqa: E402
import paths  # noqa: E402
import scaling  # noqa: E402

FAMILY = {"t": "tardiness", "l": "links", "w": "windows"}
VARIANTS = {"compact": milp_compact.build, "perhour": milp_perhour.build}
for code in ("t", "l", "w", "tl", "tw", "lw"):
    VARIANTS[code] = functools.partial(milp_perhour.build, per_hour=tuple(FAMILY[c] for c in code))
ALIASES = {"tardiness": "t", "links": "tl", "perhour-no-tardiness": "lw", "perhour-no-links": "tw",
           "perhour-no-windows": "tl", "tlw": "perhour"}


def canonical(v):
    v = ALIASES.get(v, v)
    if v not in VARIANTS:
        raise SystemExit(f"unknown variant {v}")
    return v


def load(name, data, routes):
    """(instance, routes, key, label) of a published instance or of an instance file."""
    if name.endswith(".json"):
        ns = types.SimpleNamespace(data=data, instance_json=os.path.join(REPO, name) if not os.path.isabs(name)
                                   else name, routes=None, sheets=None)
        inst, rd, key, label, _, _ = scaling.load_for_run(ns)
        return inst, rd, key, label
    scaling.set_horizon(scaling.H0)
    sheet, n = name.rsplit("-", 1)
    n = int(n)
    rd = routes.setdefault(n, bp.load_routes(paths.xlsx_path(data, n)))
    return bp.load_instance(paths.xlsx_path(data, n), sheet), rd, (sheet, n), name


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("instances", nargs="*", help="default: the instances of analysis/bounds/instances.txt")
    ap.add_argument("--variants", "--variant", required=True, help="comma list, e.g. compact,perhour")
    ap.add_argument("--data", default=paths.DATA, help="folder m69nbt37tz-1 of the Mendeley dataset")
    ap.add_argument("--timelimit", type=float, default=3600)
    ap.add_argument("--threads", type=int, default=2)
    ap.add_argument("--out-dir", default=os.path.join(REPO, "results", "bounds"))
    a = ap.parse_args()
    names = a.instances or open(os.path.join(HERE, "instances.txt")).read().split()
    variants = [canonical(v) for v in a.variants.split(",")]
    os.makedirs(a.out_dir, exist_ok=True)
    routes, files = {}, {}
    for v in variants:
        out = os.path.join(a.out_dir, f"lp_{v}.csv")
        done = {r["instance"] for r in csv.DictReader(open(out))} if os.path.exists(out) else set()
        f = open(out, "a", newline="")
        w = csv.DictWriter(f, fieldnames=["instance", "lp_status", "lp_obj", "lp_sec"])
        if not done:
            w.writeheader()
        files[v] = (f, w, done)
    with tempfile.TemporaryDirectory() as tmp:
        lp = os.path.join(tmp, "model.lp")
        for name in names:
            inst = None
            for v in variants:
                f, w, done = files[v]
                label = os.path.basename(name)[:-5] if name.endswith(".json") else name
                if label in done:
                    continue
                if inst is None:
                    inst, rd, key, label = load(name, a.data, routes)
                VARIANTS[v](inst, rd, key, out_path=lp)
                h = highspy.Highs()
                h.setOptionValue("output_flag", False)
                h.setOptionValue("solve_relaxation", True)
                h.setOptionValue("time_limit", a.timelimit)
                h.setOptionValue("threads", a.threads)
                h.readModel(lp)
                t0 = time.time()
                h.run()
                sec = time.time() - t0
                st = h.modelStatusToString(h.getModelStatus())
                obj = h.getInfo().objective_function_value
                w.writerow({"instance": label, "lp_status": st, "lp_obj": obj, "lp_sec": round(sec, 2)})
                f.flush()
                print(label, v, st, obj, f"{sec:.1f} s", flush=True)
    for f, _, _ in files.values():
        f.close()


if __name__ == "__main__":
    main()
