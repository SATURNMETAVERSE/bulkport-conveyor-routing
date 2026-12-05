"""Where the data are. Every path is relative to the repository, so the scripts run from any folder.

  DATA            the Mendeley dataset of Mallah et al., unzipped (folder m69nbt37tz-1); the environment
                  variable BULKPORT_DATA or the --data option of each script can point elsewhere
  PUBLISHED_LOGS  facts read from the 111 CPLEX logs published with the dataset (parse_published_logs.py)
  HORIZONS        the 36 longer-horizon instances (make_horizons.py)
"""
import functools
import json
import os

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.environ.get("BULKPORT_DATA", os.path.join(REPO, "data", "m69nbt37tz-1"))
PUBLISHED_LOGS = os.path.join(REPO, "data", "published_logs.json")
HORIZONS = os.path.join(REPO, "data", "longer-horizons")
NETWORKS = (55, 105, 1590)


def xlsx_path(data_dir, n_routes):
    """The workbook of one network: its routes, equipment and the 42 instance sheets."""
    return os.path.join(data_dir, "01-Routes and demands' instances",
                        f"Routes and demands' data set on {n_routes} routes.xlsx")


def published_results_dir(data_dir):
    """The CPLEX logs and solutions published with the dataset, one file Res_<instance>.txt per run."""
    return os.path.join(data_dir, "02-Results", "01-Rdq_Results")


@functools.lru_cache(maxsize=1)
def published_logs():
    return json.load(open(PUBLISHED_LOGS))


def published_log(name):
    """Facts of the published CPLEX run of an instance such as I1-8-55, or None (no log: out of memory)."""
    return published_logs().get(name)


def instance_json(path):
    """A longer-horizon instance file. Result files record the path the run used; if that path does not
    exist here, the file of the same name in data/longer-horizons is used."""
    if path and not os.path.exists(path):
        alt = os.path.join(HORIZONS, os.path.basename(path))
        if os.path.exists(alt):
            return alt
    return path
