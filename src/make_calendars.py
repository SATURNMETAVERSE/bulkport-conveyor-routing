"""Calendar experiment: the same demands, network and horizon under other port calendars.

In every published instance the vessels share one calendar, three loading periods [1, 25], [55, 140] and
[200, 360] (two closures, 90 closed hours); stocks and trucks can be served at any time. This script writes
copies of instances in which only the vessel calendar changes:
  c0  [1, 360]                                    no closure
  c1  [1, 140], [200, 360]                        one closure, 60 h
  c2  the published calendar                      two closures, 90 h (not written: the published instance)
  c3  [1, 25], [55, 140], [200, 265], [295, 360]  three closures, 120 h
and the task lists of the runs (slurm/tasks/calendars.txt, slurm/tasks/calendars_lp.txt).

  python src/make_calendars.py [--instances analysis/bounds/instances.txt]

Instance files: data/calendars/<sheet><code>-<routes>.json, e.g. I14-16c3-55.json (format of scaling.save).
"""
import argparse
import copy
import os

import bulkport as bp
import paths
import scaling

PUBLISHED = [(1.0, 25.0), (55.0, 140.0), (200.0, 360.0)]
CALENDARS = {"c0": [(1.0, 360.0)],
             "c1": [(1.0, 140.0), (200.0, 360.0)],
             "c3": [(1.0, 25.0), (55.0, 140.0), (200.0, 265.0), (295.0, 360.0)]}
LP_VARIANTS = "compact,perhour-no-windows,perhour"


def with_calendar(inst, periods, code):
    out = copy.deepcopy(inst)
    for d in out.demands:
        if d.name.startswith("Vessel"):
            assert [tuple(p) for p in d.periods] == PUBLISHED, (inst.sheet, d.name, d.periods)
            d.periods = list(periods)
    out.sheet = inst.sheet + code
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default=paths.DATA, help="folder m69nbt37tz-1 of the Mendeley dataset")
    ap.add_argument("--instances", default=os.path.join(paths.REPO, "analysis", "bounds", "instances.txt"),
                    help="published instances, e.g. I14-16-55, one per line or separated by spaces")
    ap.add_argument("--out", default=os.path.join(paths.REPO, "data", "calendars"))
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    names = open(a.instances).read().split()
    files = []
    for name in names:
        sheet, n = name.rsplit("-", 1)
        inst = bp.load_instance(paths.xlsx_path(a.data, int(n)), sheet)
        for code, periods in CALENDARS.items():
            v = with_calendar(inst, periods, code)
            p = os.path.join(a.out, f"{v.sheet}-{n}.json")
            scaling.save(v, p, int(n), scaling.H0, sheet, 1)
            files.append(os.path.relpath(p, paths.REPO))
    tasks = os.path.join(paths.REPO, "slurm", "tasks")
    with open(os.path.join(tasks, "calendars.txt"), "w") as f:
        for solver, model, seed in (("cpsat", "interval", 1), ("cplex", "compact", 0), ("cplex", "perhour", 0)):
            f.writelines(f"{solver} {model} {seed} {p}\n" for p in files)
    with open(os.path.join(tasks, "calendars_lp.txt"), "w") as f:
        f.writelines(f"{p} {LP_VARIANTS}\n" for p in files)
    print(f"{len(files)} instances in {a.out}; {3 * len(files)} runs in slurm/tasks/calendars.txt, "
          f"{len(files)} LP tasks in slurm/tasks/calendars_lp.txt")


if __name__ == "__main__":
    main()
