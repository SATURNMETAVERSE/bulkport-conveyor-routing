"""The time-indexed MILPs, by the name used on the command lines (--model):
  original              the MILP of Mallah et al. (2023), rebuilt (milp_original.py)
  compact               the compact MILP of our paper (milp_compact.py)
  perhour               the per-hour MILP of our paper: the compact MILP with its three families of per-hour rows
                        (tardiness, links, windows; milp_perhour.py)
  perhour-no-tardiness  the per-hour MILP without one family, which is then written as in the compact MILP
  perhour-no-links      (leave-one-out experiment)
  perhour-no-windows
Result files written before the code was released use the earlier names paper, strong and hourly."""
import functools

import milp_compact
import milp_original
import milp_perhour

BUILDERS = {"original": milp_original.build, "compact": milp_compact.build, "perhour": milp_perhour.build}
for _left_out in milp_perhour.FAMILIES:
    BUILDERS[f"perhour-no-{_left_out}"] = functools.partial(
        milp_perhour.build, per_hour=tuple(f for f in milp_perhour.FAMILIES if f != _left_out))
NAMES = list(BUILDERS)


def builder(name):
    return BUILDERS[name]
