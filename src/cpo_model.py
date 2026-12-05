"""The CP model of cpsat_model.py written for IBM CP Optimizer (docplex.cp): one optional interval per
(demand, quality), an alternative over its candidate routes, no_overlap per equipment. Times in hours;
costs scaled by S = 100 so every value is an exact integer (all data has <= 2 decimals)."""
import math

from docplex.cp.model import CpoModel
from docplex.cp import modeler as cpm

import bulkport as bp
from cpsat_model import lists_of, b_param, THETA, non_service_T

S = 100


def build(inst, rd, tte_r=None):
    D, R, H = inst.demands, rd["routes"], bp.HMAX
    ceil_tte = math.ceil(rd["tte"])
    mdl = CpoModel()
    by_eq, V, obj = {}, [], []
    for di, d in enumerate(D):
        th = THETA[d.name.split("_")[0]]
        b = [int(round(x)) for x in b_param(d)]
        es = int(d.es)
        qv = []
        for qi, q in enumerate(d.qualities):
            h = int(round(q.h))
            cands = [r for r in R if r.source == q.src and r.destination == q.dest and q.flow <= r.capacity]
            I = mdl.interval_var(start=(es, H - 1), size=h + 1, optional=True, name=f"I_{di}_{qi}")
            alts = []
            for r in cands:
                Ir = mdl.interval_var(start=(es, H - 1), size=h + 1, optional=True, name=f"I_{di}_{qi}_{r.idx}")
                alts.append((r, Ir))
                for e in r.equipment:
                    by_eq.setdefault(e, []).append(Ir)
            if alts:
                mdl.add(cpm.alternative(I, [Ir for _, Ir in alts]))
                ttrS = cpm.sum([int(round(S * r.ttr)) * cpm.presence_of(Ir) for r, Ir in alts])
            else:
                mdl.add(cpm.presence_of(I) == 0)
                ttrS = 0
            endS = S * cpm.start_of(I, es) + S * h + ttrS          # S * (start + ttr + h)
            qv.append({"I": I, "alts": alts, "endS": endS})
        p = cpm.presence_of(qv[0]["I"])                            # demand served
        for k in range(1, len(qv)):
            mdl.add(cpm.presence_of(qv[k]["I"]) == p)
        for lst in lists_of(d):
            for a, c in zip(lst, lst[1:]):
                mdl.add(cpm.start_at_start(qv[a]["I"], qv[c]["I"], 1 + int(round(d.qualities[a].h)) + th + b[a]))
        if d.n_equip == 2:
            mdl.add(cpm.start_at_start(qv[0]["I"], qv[d.nq1]["I"], 0))
        last1 = d.nq1 - 1
        pv = mdl.integer_var(0, len(d.periods) - 1, name=f"period_{di}")
        lb = [int(a_s + d.pre - ceil_tte) for a_s, a_f in d.periods]
        ub = [int(round(S * (a_f - d.post))) for a_s, a_f in d.periods]
        mdl.add(cpm.if_then(p, cpm.start_of(qv[0]["I"], es) >= cpm.element(lb, pv)))
        mdl.add(cpm.if_then(p, qv[last1]["endS"] + S * b[last1] <= cpm.element(ub, pv)))
        W = p * (S * (cpm.start_of(qv[0]["I"], es) - es)) + (1 - p) * int(round(S * (H - d.es)))
        T_served = cpm.max([0] + [qv[lst[-1]]["endS"] - int(round(S * d.le)) for lst in lists_of(d)])
        T = p * T_served + (1 - p) * int(round(S * non_service_T(d, rd["tte"], tte_r)))
        obj.append(int(d.tard_pen) * T + int(d.wait_cost) * W)
        V.append({"q": qv, "p": p, "b": b, "W": W, "T": T})
    for (d0, d1, delta) in inst.precedences:
        A, B = V[d0], V[d1]
        last1 = D[d0].nq1 - 1
        lhs = A["q"][last1]["endS"] + S * A["b"][last1] + int(round(S * delta))
        mdl.add(cpm.if_then(cpm.logical_and(A["p"], B["p"]), S * cpm.start_of(B["q"][0]["I"], 0) >= lhs))
        mdl.add(cpm.if_then(cpm.logical_and(A["p"], cpm.logical_not(B["p"])), lhs <= S * H))
    for e, ivs in by_eq.items():
        if len(ivs) > 1:
            mdl.add(cpm.no_overlap(ivs))
    mdl.add(cpm.minimize(cpm.sum(obj)))
    return mdl, V


def solution_from(res, inst, V, rd, tte_r=None):
    """Read a CP Optimizer result into the bulkport solution format (exact W, T and chosen period)."""
    by_idx = {r.idx: r for r in rd["routes"]}
    ceil_tte = math.ceil(rd["tte"])
    sol = {"demands": []}
    for d, v in zip(inst.demands, V):
        quals = []
        for qi, (q, qv) in enumerate(zip(d.qualities, v["q"])):
            s = res.get_var_solution(qv["I"])
            if s is not None and s.is_present():
                r = [r for r, Ir in qv["alts"] if res.get_var_solution(Ir).is_present()][0]
                t = s.get_start()
                quals.append({"i": qi + 1, "name": q.name, "x": 1, "route": r.idx, "start": float(t),
                              "end": t + by_idx[r.idx].ttr + q.h})
            else:
                quals.append({"i": qi + 1, "name": q.name, "x": 0, "route": None, "start": None, "end": None})
        if quals[0]["route"] is not None:
            start, last1 = quals[0]["start"], d.nq1 - 1
            b = b_param(d)[last1]
            W = start - d.es
            T = max([0.0] + [quals[lst[-1]]["end"] - d.le for lst in lists_of(d)])
            fits = [i for i, (a_s, a_f) in enumerate(d.periods)
                    if start >= a_s + d.pre - ceil_tte and quals[last1]["end"] + b <= a_f - d.post + 1e-9]
            ys = [1 if fits and i == fits[0] else 0 for i in range(len(d.periods))]
        else:
            W, T, ys = bp.HMAX - d.es, non_service_T(d, rd["tte"], tte_r), [0] * len(d.periods)
        sol["demands"].append({"name": d.name, "T": T, "W": W, "qualities": quals, "Y": ys})
    return sol
