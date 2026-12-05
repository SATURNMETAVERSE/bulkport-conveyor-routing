"""The interval CP model of our paper, solved by CP-SAT (OR-Tools).

It states the rules of the original MILP (Mallah et al., IEEE Access 2023) with interval variables instead of
hour-indexed binaries (all transfer times ttr are below 1 hour):
- one optional interval per (demand, quality, candidate route), of size h + ceil(ttr) = h + 1 hours,
  so two transports on a shared piece of equipment can neither touch nor overlap (constraint 10);
- successive qualities: start' = start + 1 + h + theta + b  (theta: 2 h vessels, 1 h stocks,
  inferred from the published solutions; b = max(0, h_parallel - h) for parallel demands);
- parallel lists start together (7); precedence (8); available periods (12-14);
- waiting (2) and tardiness (3), with the same cost for an unserved demand as the MILP.
Times in the objective are scaled by S = 100, because transfer times have two decimals; the objective is
then an integer, and an OPTIMAL status is an exact proof.
"""
import math
import time

from ortools.sat.python import cp_model

import bulkport as bp

THETA = {"Vessel": 2, "Stock": 1, "Truck": 0}
S = 100


def lists_of(d):
    l1 = list(range(d.nq1))
    return [l1] + ([list(range(d.nq1, d.nq1 + d.nq2))] if d.n_equip == 2 else [])


def b_param(d):
    """Extra delay b_dq = max(0, h_parallel - h_q) for qualities that have a parallel partner."""
    b = [0] * len(d.qualities)
    if d.n_equip == 2:
        l1, l2 = lists_of(d)
        for pos in range(min(len(l1), len(l2))):
            a, c = l1[pos], l2[pos]
            b[a] = max(0, int(round(d.qualities[c].h - d.qualities[a].h)))
            b[c] = max(0, int(round(d.qualities[a].h - d.qualities[c].h)))
    return b


def non_service_T(d, tte, tte_r=None):
    """Tardiness charged when a demand is not transported (constraint (3) with all x = 0):
    max over lists of Hmax + theta*(L-1) + sum(tte + h) - latest end, with tte rounded to 0.1
    as in the published logs."""
    th = THETA[d.name.split("_")[0]]
    tte_r = round(tte, 1) if tte_r is None else tte_r
    vals = []
    for lst in lists_of(d):
        vals.append(bp.HMAX + th * (len(lst) - 1) + sum(tte_r + d.qualities[k].h for k in lst) - d.le)
    return max(0.0, max(vals))


def solve(inst, rd, time_limit=60.0, workers=8, log=False, seed=None, tte_r=None, trace=None, extra=None):
    """Build and solve the model. trace: a list that receives (seconds, objective, bound) at each solution;
    extra(model, demand variables, intervals by equipment): adds constraints (re-planning, replan.py).
    Returns the status, the objective and bound, the wall time and the plan in bulkport format."""
    routes = rd["routes"]
    tte = rd["tte"]
    ceil_tte = math.ceil(tte)
    m = cp_model.CpModel()
    D = inst.demands
    by_equipment = {}
    V = []  # per demand variables
    for di, d in enumerate(D):
        kind = d.name.split("_")[0]
        th = THETA[kind]
        b = b_param(d)
        p = m.NewBoolVar(f"serve_{di}")
        qv = []
        for qi, q in enumerate(d.qualities):
            cands = bp.candidate_routes(routes, q)
            s = m.NewIntVar(int(d.es), bp.HMAX - 1, f"s_{di}_{qi}")
            lits = []
            for r in cands:
                lit = m.NewBoolVar(f"x_{di}_{qi}_{r.idx}")
                iv = m.NewOptionalFixedSizeIntervalVar(s, int(round(q.h)) + 1, lit, f"iv_{di}_{qi}_{r.idx}")
                for e in set(r.equipment):
                    by_equipment.setdefault(e, []).append(iv)
                lits.append((r, lit))
            if lits:
                m.Add(sum(l for _, l in lits) == 1).OnlyEnforceIf(p)
                m.Add(sum(l for _, l in lits) == 0).OnlyEnforceIf(p.Not())
            else:
                m.Add(p == 0)
            endS = S * s + int(round(S * q.h)) + sum(int(round(S * r.ttr)) * l for r, l in lits)
            qv.append({"s": s, "lits": lits, "endS": endS})
        for lst in lists_of(d):
            for a, c in zip(lst, lst[1:]):
                m.Add(qv[c]["s"] == qv[a]["s"] + 1 + int(round(d.qualities[a].h)) + th + b[a]).OnlyEnforceIf(p)
        if d.n_equip == 2:
            m.Add(qv[0]["s"] == qv[d.nq1]["s"]).OnlyEnforceIf(p)
        ys = [m.NewBoolVar(f"y_{di}_{k}") for k in range(len(d.periods))]
        m.Add(sum(ys) == 1).OnlyEnforceIf(p)
        m.Add(sum(ys) == 0).OnlyEnforceIf(p.Not())
        last1 = d.nq1 - 1
        for y, (a_s, a_f) in zip(ys, d.periods):
            m.Add(qv[0]["s"] >= int(a_s + d.pre - ceil_tte)).OnlyEnforceIf(y)
            m.Add(qv[last1]["endS"] + S * b[last1] <= int(round(S * (a_f - d.post)))).OnlyEnforceIf(y)
        # W and T are defined exactly (not just bounded below), so every solution's objective is its true cost
        W = m.NewIntVar(0, S * bp.HMAX, f"W_{di}")
        m.Add(W == S * (qv[0]["s"] - int(d.es))).OnlyEnforceIf(p)
        m.Add(W == int(round(S * (bp.HMAX - d.es)))).OnlyEnforceIf(p.Not())
        T = m.NewIntVar(0, S * 3 * bp.HMAX, f"T_{di}")
        T_served = m.NewIntVar(0, S * 3 * bp.HMAX, f"Ts_{di}")
        m.AddMaxEquality(T_served, [0] + [qv[lst[-1]]["endS"] - int(round(S * d.le)) for lst in lists_of(d)])
        m.Add(T == T_served).OnlyEnforceIf(p)
        m.Add(T == int(round(S * non_service_T(d, tte, tte_r)))).OnlyEnforceIf(p.Not())
        V.append({"p": p, "q": qv, "y": ys, "W": W, "T": T, "b": b})
    for (d0, d1, delta) in inst.precedences:
        A, B = V[d0], V[d1]
        last1 = D[d0].nq1 - 1
        m.Add(S * B["q"][0]["s"] >= A["q"][last1]["endS"] + S * A["b"][last1] + int(round(S * delta))) \
            .OnlyEnforceIf([A["p"], B["p"]])
        # MILP (8) with B not served: end_A + b_A + delta <= Hmax
        m.Add(A["q"][last1]["endS"] + S * A["b"][last1] + int(round(S * delta)) <= S * bp.HMAX) \
            .OnlyEnforceIf([A["p"], B["p"].Not()])
    for e, ivs in by_equipment.items():
        if len(ivs) > 1:
            m.AddNoOverlap(ivs)
    if extra is not None:                       # e.g. re-planning: frozen demands, release time, breakdown
        extra(m, V, by_equipment)
    m.Minimize(sum(int(d.tard_pen) * V[i]["T"] + int(d.wait_cost) * V[i]["W"] for i, d in enumerate(D)))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit
    solver.parameters.num_workers = workers
    solver.parameters.log_search_progress = log
    if seed is not None:
        solver.parameters.random_seed = int(seed)
    t0 = time.time()
    if trace is not None:                       # anytime profile: (seconds, objective, bound) per solution
        class CB(cp_model.CpSolverSolutionCallback):
            def on_solution_callback(self):
                trace.append((round(time.time() - t0, 3), self.ObjectiveValue() / S, self.BestObjectiveBound() / S))
        st = solver.Solve(m, CB())
    else:
        st = solver.Solve(m)
    wall = time.time() - t0
    out = {"status": solver.StatusName(st), "wall": wall, "obj": None, "bound": None,
           "n_intervals": sum(len(v) for v in by_equipment.values()), "n_noover": len(by_equipment)}
    if st in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        out["obj"] = solver.ObjectiveValue() / S
        out["bound"] = solver.BestObjectiveBound() / S
        sol = {"demands": []}
        for i, d in enumerate(D):
            served = solver.Value(V[i]["p"]) == 1
            quals = []
            for qi, q in enumerate(d.qualities):
                qv = V[i]["q"][qi]
                if served:
                    r = [r for r, l in qv["lits"] if solver.Value(l)][0]
                    s = solver.Value(qv["s"])
                    quals.append({"i": qi + 1, "name": q.name, "x": 1, "route": r.idx, "start": float(s),
                                  "end": s + r.ttr + q.h})
                else:
                    quals.append({"i": qi + 1, "name": q.name, "x": 0, "route": None, "start": None, "end": None})
            sol["demands"].append({"name": d.name, "T": solver.Value(V[i]["T"]) / S,
                                   "W": solver.Value(V[i]["W"]) / S, "qualities": quals,
                                   "Y": [solver.Value(y) for y in V[i]["y"]]})
        out["solution"] = sol
    return out
