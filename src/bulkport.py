"""Reader and solution checker for the bulk-port belt-conveyor routing dataset of Mallah et al.
(Mendeley Data, DOI 10.17632/m69nbt37tz.1). Every model and runner uses it.

  load_routes(xlsx)             equipment, routes and expected transfer time tte of one network
  load_instance(xlsx, sheet)    demands, qualities, periods and precedences of one instance
  parse_result(path)            a solution file published with the dataset
  check_solution(inst, rd, sol) the independent checker: rules (R1)-(R6) and the recomputed objective

A solution is a dict {"demands": [{"name", "T", "W", "Y", "qualities": [{"route", "start", "end", ...}]}]},
the format of the published result files. Every runner saves its plan in this format (solution.json)."""
import math
import re
from dataclasses import dataclass, field

import openpyxl

HMAX = 360
N_PERIODS = {"Vessel": 3, "Stock": 1, "Truck": 1}


@dataclass
class Route:
    idx: int
    path: str
    equipment: list
    capacity: float
    source: str
    destination: str
    ttr: float


@dataclass
class Quality:
    name: str
    h: float
    dest: str
    dest_idx: int
    src: str
    src_idx: int
    flow: float


@dataclass
class Demand:
    name: str
    es: float
    le: float
    n_equip: int
    nq1: int
    nq2: int
    qualities: list
    wait_cost: float
    tard_pen: float
    periods: list
    pre: float
    post: float


@dataclass
class Instance:
    sheet: str
    demands: list
    precedences: list = field(default_factory=list)


def load_routes(path):
    wb = openpyxl.load_workbook(path, read_only=False, data_only=True)
    eq_ws = wb["Equipment"]
    eq_rows = list(eq_ws.iter_rows(values_only=True))
    n_eq_declared = eq_rows[0][1]
    equipment = [r[1] for r in eq_rows[2:] if r[1] is not None]
    route_sheet = [s for s in wb.sheetnames if s.endswith(" routes")][0]
    rows = list(wb[route_sheet].iter_rows(values_only=True))
    tte = rows[1][6]
    routes = []
    for r in rows[1:]:
        if r[0] is None:
            continue
        routes.append(Route(idx=int(r[0]), path=str(r[1]), equipment=str(r[1]).split("-"),
                            capacity=float(r[2]), source=str(r[3]), destination=str(r[4]),
                            ttr=float(r[5])))
    sheets = [s for s in wb.sheetnames if re.fullmatch(r"I\d+-\d+", s)]
    wb.close()
    return {"equipment": equipment, "n_eq_declared": n_eq_declared, "routes": routes,
            "tte": float(tte), "sheets": sheets, "route_sheet": route_sheet}


def load_instance(path, sheet, wb=None):
    own = wb is None
    if own:
        wb = openpyxl.load_workbook(path, read_only=False, data_only=True)
    vals = [r[0] for r in wb[sheet].iter_rows(values_only=True)]
    if own:
        wb.close()
    while vals and vals[-1] is None:
        vals.pop()
    pos = 0

    def take():
        nonlocal pos
        v = vals[pos]
        pos += 1
        return v

    n_dem = int(take())
    demands = []
    for _ in range(n_dem):
        name = str(take())
        es, le = float(take()), float(take())
        n_equip = int(take())
        nq1 = int(take())
        nq2 = int(take()) if n_equip == 2 else 0
        total = int(take())
        if total != nq1 + nq2:
            raise ValueError(f"{sheet}/{name}: total {total} != {nq1}+{nq2}")
        quals = []
        for _ in range(total):
            quals.append(Quality(name=str(take()), h=float(take()), dest=str(take()),
                                 dest_idx=int(take()), src=str(take()), src_idx=int(take()),
                                 flow=float(take())))
        wait_cost, tard_pen = float(take()), float(take())
        kind = name.split("_")[0]
        periods = [(float(take()), float(take())) for _ in range(N_PERIODS[kind])]
        pre, post = float(take()), float(take())
        demands.append(Demand(name, es, le, n_equip, nq1, nq2, quals, wait_cost, tard_pen,
                              periods, pre, post))
    n_prec = int(take())
    precs = [(int(take()), int(take()), float(take())) for _ in range(n_prec)]
    inst = Instance(sheet, demands, precs)
    inst.trailing = len(vals) - pos
    return inst


def candidate_routes(routes, q):
    return [r for r in routes if r.source == q.src and r.destination == q.dest and q.flow <= r.capacity]


def parse_result(path):
    text = open(path, encoding="utf-8", errors="replace").read().replace("\r\n", "\n")
    out = {"obj": None, "status": None, "minutes": None, "demands": []}
    m = re.search(r"^\s*obj = ([-\d.e+]+)", text, re.M)
    out["obj"] = float(m.group(1)) if m else None
    m = re.search(r"^\s*status (\d+)", text, re.M)
    out["status"] = int(m.group(1)) if m else None
    m = re.search(r"elapsed time \(minutes\) : ([\d.e+-]+)", text)
    out["minutes"] = float(m.group(1)) if m else None
    blocks = re.split(r"\n\*+\nDemand of ", text)[1:]
    for b in blocks:
        name = b.split("\n", 1)[0].strip()
        T = float(re.search(r"Tardiness\[\d+\]=\s*(-?[\d.e+-]+)", b).group(1))
        W = float(re.search(r"Waiting time\[\d+\] =\s*(-?[\d.e+-]+)", b).group(1))
        quals = []
        heads = list(re.finditer(r"--Quality (\d+) : (\S+)\n", b))
        for k, hm in enumerate(heads):
            seg_end = heads[k + 1].start() if k + 1 < len(heads) else len(b)
            seg = b[hm.end():seg_end]
            best = None
            for em in re.finditer(r"X of this quality of the demand in question = ([-\d.e+]+)\n"
                                  r"Chosen route: (\d+)\nTransport start date: ([-\d.e+]+)\n"
                                  r"Transport end date: ([-\d.e+]+)", seg):
                xv = float(em.group(1))
                if xv >= 0.5:
                    best = (xv, int(em.group(2)), float(em.group(3)), float(em.group(4)))
            quals.append({"i": int(hm.group(1)), "name": hm.group(2), "x": 1 if best else 0,
                          "route": best[1] if best else None,
                          "start": best[2] if best else None,
                          "end": best[3] if best else None})
        ys = [1 if float(y) >= 0.5 else 0
              for y in re.findall(r"available period(?: number \d+)? \? Y = ([-\d.e+]+)", b)]
        out["demands"].append({"name": name, "T": T, "W": W, "qualities": quals, "Y": ys})
    return out


def _b_last1(d):
    """b of the last quality of list 1 (parallel-handling delay), as in constraints (8) and (14) of the original MILP."""
    if d.n_equip != 2:
        return 0.0
    l1 = list(range(d.nq1)); l2 = list(range(d.nq1, d.nq1 + d.nq2))
    pos = d.nq1 - 1
    if pos >= len(l2):
        return 0.0
    return max(0.0, d.qualities[l2[pos]].h - d.qualities[l1[pos]].h)


def check_solution(inst, rdata, sol, eps=1e-6):
    """Check a reported solution against the rebuilt instance. Returns a dict of findings."""
    routes = {r.idx: r for r in rdata["routes"]}
    tte = rdata["tte"]
    issues = []
    slack = []
    gaps_succ = []
    obj = 0.0
    service = []                  # per demand: served or not, waiting and tardiness hours, their costs
    transports = []
    by_name = {d["name"]: d for d in sol["demands"]}
    for di, d in enumerate(inst.demands):
        sd = by_name.get(d.name)
        if sd is None:
            issues.append(f"{d.name}: missing in result")
            continue
        qs = sd["qualities"]
        if len(qs) != len(d.qualities):
            issues.append(f"{d.name}: {len(qs)} qualities in result vs {len(d.qualities)}")
            continue
        if any(sq["x"] != 1 or sq["route"] is None for sq in qs):
            issues.append(f"{d.name}: some qualities not transported in reported solution")
            if any(sq["route"] is not None for sq in qs):
                issues.append(f"{d.name}: partially transported (model forbids this)")
            th = {"Vessel": 2, "Stock": 1, "Truck": 0}[d.name.split("_")[0]]
            lsts = [list(range(d.nq1))] + ([list(range(d.nq1, d.nq1 + d.nq2))] if d.n_equip == 2 else [])
            T_ns = max(0.0, max(HMAX + th * (len(l) - 1) + sum(round(tte, 1) + d.qualities[k].h for k in l) - d.le
                                for l in lsts))
            W_ns = HMAX - d.es
            if abs(T_ns - sd["T"]) > 1e-3 or abs(W_ns - sd["W"]) > 1e-3:
                issues.append(f"{d.name}: non-service T/W {T_ns}/{W_ns} vs reported {sd['T']}/{sd['W']}")
            obj += d.tard_pen * T_ns + d.wait_cost * W_ns
            service.append({"name": d.name, "kind": d.name.split("_")[0], "served": False, "W": W_ns, "T": T_ns,
                            "wait_cost": d.wait_cost * W_ns, "tard_cost": d.tard_pen * T_ns})
            continue
        for q, sq in zip(d.qualities, qs):
            if sq["x"] != 1 or sq["route"] is None:
                issues.append(f"{d.name}/{q.name}: not transported")
                continue
            r = routes[sq["route"]]
            if r.source != q.src or r.destination != q.dest:
                issues.append(f"{d.name}/{q.name}: route {r.idx} {r.source}->{r.destination} vs {q.src}->{q.dest}")
            if q.flow > r.capacity + eps:
                issues.append(f"{d.name}/{q.name}: flow {q.flow} > cap {r.capacity}")
            if abs(sq["end"] - (sq["start"] + r.ttr + q.h)) > 1e-4:
                issues.append(f"{d.name}/{q.name}: end {sq['end']} != start+ttr+h {sq['start'] + r.ttr + q.h}")
            transports.append((di, d.name, q.name, r, sq["start"], sq["end"]))
        lists = [list(range(0, d.nq1))]
        if d.n_equip == 2:
            lists.append(list(range(d.nq1, d.nq1 + d.nq2)))
        # (R2): next quality starts ceil(ttr) + h + theta + b after the previous one, where theta is the
        # gap of the demand kind and b waits for the quality at the same position of the other list
        theta = {"Vessel": 2, "Stock": 1, "Truck": 0}[d.name.split("_")[0]]
        for li, lst in enumerate(lists):
            other = lists[1 - li] if len(lists) == 2 else []
            for pos, (a, b) in enumerate(zip(lst, lst[1:])):
                qa, qb = qs[a], qs[b]
                ra = routes[qa["route"]]
                gap = qb["start"] - (qa["start"] + math.ceil(ra.ttr) + d.qualities[a].h)
                gaps_succ.append(gap)
                b_a = max(0, d.qualities[other[pos]].h - d.qualities[a].h) if pos < len(other) else 0
                if abs(gap - (theta + b_a)) > eps:
                    issues.append(f"{d.name}/{d.qualities[b].name}: starts {gap} h after the previous quality ends, "
                                  f"rule (R2) requires {theta + b_a}")
        if d.n_equip == 2:
            q1, q2 = qs[0], qs[d.nq1]
            s1 = q1["start"] + math.ceil(routes[q1["route"]].ttr)
            s2 = q2["start"] + math.ceil(routes[q2["route"]].ttr)
            if abs(s1 - s2) > eps:
                issues.append(f"{d.name}: parallel handling starts differ {s1} vs {s2}")
        start_first = qs[0]["start"]
        if start_first < d.es - eps:
            issues.append(f"{d.name}: starts {start_first} before es {d.es}")
        ends_last = [qs[lst[-1]]["end"] for lst in lists]
        end_all = max(q["end"] for q in qs)
        ys = sd["Y"]
        if sum(ys) != 1:
            issues.append(f"{d.name}: Y sum {sum(ys)}")
        else:
            p = ys.index(1)
            a_s, a_f = d.periods[p]
            if start_first < a_s + d.pre - math.ceil(tte) - eps:
                issues.append(f"{d.name}: start {start_first} before period start {a_s}+pre {d.pre}")
            if end_all > a_f - d.post + eps:
                issues.append(f"{d.name}: end {end_all} after period end {a_f}-post {d.post}")
        W = max(0.0, start_first - d.es)
        T = max(0.0, max(ends_last) - d.le)
        if sd["W"] < W - 1e-3 or sd["T"] < T - 1e-3:            # under-reported cost: a real error
            issues.append(f"{d.name}: recomputed W={W},T={T} vs reported W={sd['W']},T={sd['T']}")
        elif abs(W - sd["W"]) > 1e-3 or abs(T - sd["T"]) > 1e-3:   # over-reported: slack, objective overstated
            slack.append(f"{d.name}: reported W={sd['W']},T={sd['T']} above recomputed W={W},T={T}")
        obj += d.tard_pen * T + d.wait_cost * W
        service.append({"name": d.name, "kind": d.name.split("_")[0], "served": True, "W": W, "T": T,
                        "wait_cost": d.wait_cost * W, "tard_cost": d.tard_pen * T})
    for (d0, d1, delta) in inst.precedences:
        # same rule as the paper's constraint (8): start_B >= end_A + b_A + delta when both are served,
        # and end_A + b_A + delta <= Hmax when A is served but B is not
        A, B = inst.demands[d0], inst.demands[d1]
        sa = by_name.get(A.name, {}).get("qualities", [])
        sb = by_name.get(B.name, {}).get("qualities", [])
        if len(sa) < A.nq1 or not sb:
            issues.append(f"prec {A.name}->{B.name}: cannot check (result block incomplete)")
            continue
        if sa[A.nq1 - 1]["end"] is None:          # A not served: (8) imposes nothing
            continue
        lim = sa[A.nq1 - 1]["end"] + _b_last1(A) + delta
        if sb[0]["start"] is None:
            if lim > HMAX + eps:
                issues.append(f"prec {A.name}->{B.name}: B not served but end_A+b+delta={lim} > {HMAX}")
        elif sb[0]["start"] < lim - eps:
            issues.append(f"prec {A.name}->{B.name}: start {sb[0]['start']} < end_A+b+delta {lim}")
    overlaps, touches = 0, 0
    eq_sets = [set(t[3].equipment) for t in transports]
    for i in range(len(transports)):
        for j in range(i + 1, len(transports)):
            if transports[i][0] == transports[j][0] and transports[i][2] == transports[j][2]:
                continue
            if not (eq_sets[i] & eq_sets[j]):
                continue
            s1, e1 = transports[i][4], transports[i][5]
            s2, e2 = transports[j][4], transports[j][5]
            if s1 < e2 - eps and s2 < e1 - eps:
                overlaps += 1
                if overlaps <= 3:
                    issues.append(f"overlap on {sorted(eq_sets[i] & eq_sets[j])[:3]}: "
                                  f"{transports[i][1]}/{transports[i][2]} [{s1},{e1}] vs "
                                  f"{transports[j][1]}/{transports[j][2]} [{s2},{e2}]")
            elif abs(s1 - e2) < eps or abs(s2 - e1) < eps:
                touches += 1
    return {"issues": issues, "slack": slack, "obj": obj, "succ_gaps": gaps_succ, "overlaps": overlaps,
            "touches": touches, "service": service}
