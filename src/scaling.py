"""Longer planning horizons built from the published instances.

replicate(inst, k) repeats a 15-day instance k times, giving a horizon of 360k hours:
  * the demands of copy j arrive 360j hours later (earliest start and latest end shifted);
  * the vessels' port calendar (windows 1-25, 55-140, 200-360 in every instance of the dataset) repeats every
    360 hours, and every vessel may use any window, so late ships can still be served in a later window;
  * stock and truck demands keep one window that covers the whole horizon, as in the data;
  * the precedences are copied inside each copy (no precedence between copies).
k = 1 gives back the original instance. All models read the horizon from the HMAX of their module, which
set_horizon() changes together (default 360 hours, as in the dataset)."""
import copy
import json
from dataclasses import asdict

import bulkport as bp
import milp_original as mo
import milp_compact as mc
import milp_perhour as mp
import paths

H0 = 360
VESSEL_WINDOWS = [(1.0, 25.0), (55.0, 140.0), (200.0, 360.0)]


def set_horizon(h):
    bp.HMAX = mo.HMAX = mc.HMAX = mp.HMAX = int(h)


def replicate(inst, k):
    demands, precs = [], []
    n = len(inst.demands)
    for j in range(k):
        off = H0 * j
        for d in inst.demands:
            e = copy.deepcopy(d)
            if k > 1:
                e.name = f"{d.name}_c{j + 1}"
            e.es, e.le = d.es + off, d.le + off
            kind = d.name.split("_")[0]
            if kind == "Vessel":
                assert [tuple(p) for p in d.periods] == VESSEL_WINDOWS, (inst.sheet, d.name, d.periods)
                e.periods = [(a + H0 * i, b + H0 * i) for i in range(k) for (a, b) in VESSEL_WINDOWS]
            else:
                assert [tuple(p) for p in d.periods] == [(1.0, 360.0)], (inst.sheet, d.name, d.periods)
                e.periods = [(1.0, float(H0 * k))]
            demands.append(e)
        precs += [(a + n * j, b + n * j, delta) for (a, b, delta) in inst.precedences]
    name = inst.sheet if k == 1 else f"{inst.sheet}x{k}"
    return bp.Instance(name, demands, precs)


def save(inst, path, n_routes, hmax, base, k):
    data = {"name": inst.sheet, "n_routes": n_routes, "hmax": hmax, "base": base, "k": k,
            "demands": [asdict(d) for d in inst.demands], "precedences": [list(p) for p in inst.precedences]}
    with open(path, "w") as f:
        json.dump(data, f)


def load(path):
    data = json.load(open(path))
    demands = []
    for d in data["demands"]:
        d = dict(d)
        d["qualities"] = [bp.Quality(**q) for q in d["qualities"]]
        d["periods"] = [tuple(p) for p in d["periods"]]
        demands.append(bp.Demand(**d))
    inst = bp.Instance(data["name"], demands, [tuple(p) for p in data["precedences"]])
    return inst, data


def load_for_run(a):
    """For the runners: (inst, rd, key, instance name, tte used for unserved demands, meta).
    Either a published instance (a.routes and a.sheets) or a longer-horizon instance (a.instance_json),
    in which case the horizon is set from the file."""
    if getattr(a, "instance_json", None):
        inst, meta = load(paths.instance_json(a.instance_json))
        set_horizon(meta["hmax"])
        n_routes = meta["n_routes"]
        rd = bp.load_routes(paths.xlsx_path(a.data, n_routes))
        tte_r = mo.TTE_AS_RUN.get((meta["base"], n_routes), round(rd["tte"], 1))
        mo.TTE_AS_RUN[(inst.sheet, n_routes)] = tte_r          # the MILP writers look tte up by key
        return inst, rd, (inst.sheet, n_routes), f"{inst.sheet}-{n_routes}", tte_r, meta
    if a.routes is None or a.sheets is None:
        raise SystemExit("give --routes and --sheets, or --instance-json")
    set_horizon(H0)
    xlsx = paths.xlsx_path(a.data, a.routes)
    rd = bp.load_routes(xlsx)
    inst = bp.load_instance(xlsx, a.sheets)
    key = (a.sheets, a.routes)
    return inst, rd, key, f"{a.sheets}-{a.routes}", mo.TTE_AS_RUN.get(key, round(rd["tte"], 1)), None
