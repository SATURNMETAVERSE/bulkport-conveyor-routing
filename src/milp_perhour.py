"""The per-hour time-indexed MILP of our paper: the compact MILP (milp_compact.py) with per-hour links.

Same variables, data and objective as milp_compact.py (candidate routes only, service variable u_d,
clique no-overlap rows). The compact MILP writes the rules that tie a demand's qualities together on
average start times (sum_t t x); a fractional plan can then put part of a vessel between two of its
windows. This model states those links hour by hour instead, in three families of rows:
  tardiness (3h) tardiness charged per start hour, for each list i with last quality q:
                   T_d >= sum_{r,t} max(0, t + ttr_r + h_q - f_d) x_dqrt + max(0, K_i - f_d) (1 - u_d)
                 (dominates row (3), since max(0, a) >= a);
  links     (6h) successive qualities q -> q' of a list, for every start hour t' of q':
                   sum_r' x_dq'r't' = sum_r x_dqr(t' - c_r),  c_r = ceil(ttr_r) + h_q + theta_d + b_dq,
                 and x_dqrt = 0 when t + c_r falls outside the horizon of q';
            (7h) parallel lists, for every value v: sum_r x_d,q1,r,(v - ceil(ttr_r)) = sum_r x_d,q2,r,(v - ceil(ttr_r));
  windows  (13h) sum_r x_d1rt <= sum of y_dp over the periods p in which a start at t meets the start bound
                 of (13) and lets list 1 end in time on its fastest routes (a necessary condition of (14)).
Every row holds for every integer solution of milp_compact.py, so both models have the same integer
solutions and the same optimum. Rows (2), (4'), (8), (10'), (12'), (13) and (14) are those of milp_compact.py.
build(per_hour=...) keeps only some families, the others being written as in the compact MILP: the bounds
analysis adds them one at a time. The default, all three, is the per-hour MILP of the experiments.
Variable names follow milp_original.py, so milp_original.decode() reads the solutions.
"""
import math

import milp_original as mo
from milp_original import HMAX, THETA, TTE_AS_RUN, lists_of, b_param

FAMILIES = ("tardiness", "links", "windows")


def build(inst, rd, key, out_path=None, dry=False, tte_as_run=True, count_nnz=True, xfix=None,
          per_hour=FAMILIES):
    """Write the model. xfix(di, qi, route, t) -> None (free), 0 or 1 fixes start variables (re-planning)."""
    per_hour = set(per_hour)
    assert per_hour <= set(FAMILIES), per_hour
    R = rd["routes"]
    D = inst.demands
    E = rd["equipment"]
    tte_r = TTE_AS_RUN.get(key, round(rd["tte"], 1)) if tte_as_run else round(rd["tte"], 1)
    ceil_tte = math.ceil(rd["tte"])

    Q, base = [], 0
    for di, d in enumerate(D):
        for qi, q in enumerate(d.qualities):
            Rdq = [r for r in R if r.source == q.src and r.destination == q.dest and q.flow <= r.capacity]
            Q.append({"di": di, "qi": qi, "d": d, "q": q, "Rdq": Rdq, "pos": {r.idx: i for i, r in enumerate(Rdq)},
                      "base": base, "s": math.ceil(d.es)})
            base += len(Rdq) * HMAX
    qidx = {(e["di"], e["qi"]): k for k, e in enumerate(Q)}

    def X(k, r, t):
        e = Q[k]
        return "x" + str(e["base"] + e["pos"][r.idx] * HMAX + t)

    kind = [d.name.split("_")[0] for d in D]
    th = [THETA[kd] for kd in kind]
    bb = [b_param(d) for d in D]
    W = [f"W{di}" for di in range(len(D))]
    T = [f"T{di}" for di in range(len(D))]
    U = [f"u{di}" for di in range(len(D))]
    Y = [[f"y{di}_{p}" for p in range(len(d.periods))] for di, d in enumerate(D)]

    lp = mo.LPWriter(out_path, dry=dry)
    lp.anycol = U[0]
    lp.write(f"\\ Per-hour time-indexed MILP -- instance {key[0]}-{key[1]}\n")
    lp.write("Minimize\n obj:")
    line = 0
    for di, d in enumerate(D):
        for p in lp.terms([(d.tard_pen, T[di]), (d.wait_cost, W[di])]):
            if line > 200:
                lp.write("\n  ")
                line = 0
            lp.write(p)
            line += len(p)
    lp.write("\nSubject To\n")

    def sum_t(k, coef_fn):
        e = Q[k]
        return [(coef_fn(r, t), X(k, r, t)) for r in e["Rdq"] for t in range(e["s"], HMAX)]

    first = {di: qidx[(di, 0)] for di in range(len(D))}
    last1 = {di: qidx[(di, d.nq1 - 1)] for di, d in enumerate(D)}

    # (2) waiting time
    for di, d in enumerate(D):
        k = first[di]
        lp.row(lp.terms(sum_t(k, lambda r, t: t - HMAX)) + lp.terms([(-1, W[di])]), "<=", Q[k]["s"] - HMAX)
    # (3h) tardiness per list, charged per start hour; (3) of the compact MILP without this family
    for di, d in enumerate(D):
        for lst in lists_of(d):
            k = qidx[(di, lst[-1])]
            h = d.qualities[lst[-1]].h
            K = HMAX + th[di] * (len(lst) - 1)
            for kk in lst:
                K = K + (tte_r + d.qualities[kk].h)
            if "tardiness" in per_hour:
                Kf = max(0.0, K - d.le)
                parts = lp.terms(sum_t(k, lambda r, t: max(0.0, (t + r.ttr + h) - d.le)))
                lp.row(parts + lp.terms([(-Kf, U[di]), (-1, T[di])]), "<=", -Kf)
            else:
                lp.row(lp.terms(sum_t(k, lambda r, t: (t + r.ttr + h) - K)) + lp.terms([(-1, T[di])]), "<=", d.le - K)
    # (4') each quality starts exactly once if and only if its demand is served
    for k, e in enumerate(Q):
        lp.row(lp.terms(sum_t(k, lambda r, t: 1)) + lp.terms([(-1, U[e["di"]])]), "=", 0)
    # (6h) successive qualities linked hour by hour
    def link(ka, kb, off_a, off_b):
        """For every value v: sum_r x[ka, r, v - off_a(r)] - sum_r x[kb, r, v - off_b(r)] = 0, and
        x = 0 for every start of either quality whose value v is never reachable by the other one."""
        ea, eb = Q[ka], Q[kb]
        va = {}
        for r in ea["Rdq"]:
            for t in range(ea["s"], HMAX):
                va.setdefault(t + off_a(r), []).append(X(ka, r, t))
        vb = {}
        for r in eb["Rdq"]:
            for t in range(eb["s"], HMAX):
                vb.setdefault(t + off_b(r), []).append(X(kb, r, t))
        for v in sorted(set(va) | set(vb)):
            parts = [" + " + x for x in va.get(v, [])] + [" - " + x for x in vb.get(v, [])]
            lp.row(parts, "=", 0)

    if "links" in per_hour:
        for di, d in enumerate(D):
            for lst in lists_of(d):
                for a, c in zip(lst, lst[1:]):
                    ka, kc = qidx[(di, a)], qidx[(di, c)]
                    ha, ba = d.qualities[a].h, bb[di][a]
                    link(ka, kc, lambda r, ha=ha, ba=ba, td=th[di]: int(round(math.ceil(r.ttr) + ha + td + ba)),
                         lambda r: 0)
        # (7h) parallel lists start together, hour by hour
        for di, d in enumerate(D):
            if d.n_equip == 2:
                link(qidx[(di, 0)], qidx[(di, d.nq1)], lambda r: math.ceil(r.ttr), lambda r: math.ceil(r.ttr))
    else:   # (6) and (7) of the compact MILP, on average start times
        for di, d in enumerate(D):
            for lst in lists_of(d):
                for a, c in zip(lst, lst[1:]):
                    ka, kc = qidx[(di, a)], qidx[(di, c)]
                    ha, ba = d.qualities[a].h, bb[di][a]
                    parts = lp.terms(sum_t(ka, lambda r, t: t + math.ceil(r.ttr) + ha + th[di] + ba))
                    parts += lp.terms(sum_t(kc, lambda r, t: -t))
                    lp.row(parts, "=", 0)
        for di, d in enumerate(D):
            if d.n_equip == 2:
                k1, k2 = qidx[(di, 0)], qidx[(di, d.nq1)]
                parts = lp.terms(sum_t(k1, lambda r, t: t + math.ceil(r.ttr)))
                parts += lp.terms(sum_t(k2, lambda r, t: -(t + math.ceil(r.ttr))))
                lp.row(parts, "=", 0)
    # (8) precedence: as in the original MILP
    for (d0, d1, eps) in inst.precedences:
        A = D[d0]
        ka, kb = last1[d0], first[d1]
        ha, ba = A.qualities[A.nq1 - 1].h, bb[d0][A.nq1 - 1]
        parts = lp.terms(sum_t(ka, lambda r, t: t + r.ttr + ha + ba + eps))
        parts += lp.terms(sum_t(kb, lambda r, t: -(t - HMAX)))
        lp.row(parts, "<=", HMAX)
    # (10') no overlap: one capacity row per equipment and hour (only where >= 2 qualities compete)
    users = {}
    for k, e in enumerate(Q):
        for r in e["Rdq"]:
            for eq in r.equipment:
                users.setdefault(eq, []).append((k, r))
    for eq in E:
        U_e = users.get(eq, [])
        if len({k for k, r in U_e}) < 2:
            continue
        for tau in range(HMAX):
            parts, ks = [], set()
            for k, r in U_e:
                lo, hi = max(Q[k]["s"], tau - int(Q[k]["q"].h)), tau
                if lo <= hi:
                    ks.add(k)
                    off = Q[k]["base"] + Q[k]["pos"][r.idx] * HMAX
                    parts.extend(" + x" + str(off + t) for t in range(lo, hi + 1))
            if len(ks) >= 2:
                lp.row(parts, "<=", 1)
    # (12') one available period if and only if served; (13) and (14) as in the original MILP
    for di, d in enumerate(D):
        lp.row(lp.terms([(1, y) for y in Y[di]]) + lp.terms([(-1, U[di])]), "=", 0)
    for di, d in enumerate(D):
        parts = lp.terms([(a_s + d.pre - ceil_tte, Y[di][p]) for p, (a_s, a_f) in enumerate(d.periods)])
        parts += lp.terms(sum_t(first[di], lambda r, t: -t))
        lp.row(parts, "<=", 0)
    # (13h) windows per hour: the first quality may start at t only in a chosen period that admits t
    for di, d in enumerate(D):
        if "windows" not in per_hour:
            break
        kf, lst1 = first[di], lists_of(d)[0]
        if any(not Q[qidx[(di, q)]]["Rdq"] for q in lst1):     # cannot be served: u_d = 0 by (4')
            continue
        L = 0.0
        for q in lst1[:-1]:
            L += min(math.ceil(r.ttr) for r in Q[qidx[(di, q)]]["Rdq"]) + d.qualities[q].h + th[di] + bb[di][q]
        L += min(r.ttr for r in Q[qidx[(di, lst1[-1])]]["Rdq"]) + d.qualities[lst1[-1]].h + bb[di][lst1[-1]]
        for t in range(Q[kf]["s"], HMAX):
            ok = [Y[di][p] for p, (a_s, a_f) in enumerate(d.periods)
                  if a_s + d.pre - ceil_tte <= t and t + L <= a_f - d.post + 1e-9]
            lp.row([" + " + X(kf, r, t) for r in Q[kf]["Rdq"]] + [" - " + y for y in ok], "<=", 0)
    for di, d in enumerate(D):
        k = last1[di]
        h, b = d.qualities[d.nq1 - 1].h, bb[di][d.nq1 - 1]
        parts = lp.terms(sum_t(k, lambda r, t: t + r.ttr + h + b))
        parts += lp.terms([(-(a_f - d.post), Y[di][p]) for p, (a_s, a_f) in enumerate(d.periods)])
        lp.row(parts, "<=", 0)

    if xfix is not None:                      # fixings are written as rows, since LP readers reset the
        for k, e in enumerate(Q):             # bounds of binary variables
            for r in e["Rdq"]:
                for t in range(e["s"], HMAX):
                    v = xfix(e["di"], e["qi"], r, t)
                    if v is not None:
                        lp.row([" + " + X(k, r, t)], "=", int(v))
    lp.write("Bounds\n")
    for di in range(len(D)):
        lp.write(f" {T[di]} >= 0\n {W[di]} >= 0\n")
    lp.write("Binaries\n")
    if not dry:
        names = [X(k, r, t) for k, e in enumerate(Q) for r in e["Rdq"] for t in range(e["s"], HMAX)]
        names += [y for ys in Y for y in ys] + U
        for i in range(0, len(names), 20):
            lp.write(" " + " ".join(names[i:i + 20]) + "\n")
    lp.write("End\n")
    lp.close()
    n_cols = sum(len(e["Rdq"]) * (HMAX - e["s"]) for e in Q) + 3 * len(D) + sum(len(y) for y in Y)
    dmap = {"instance": f"{key[0]}-{key[1]}", "hmax": HMAX, "tte_used_in_3": tte_r, "model": "perhour",
            "qualities": [{"d": e["di"], "q": e["qi"], "demand": e["d"].name, "quality": e["q"].name,
                           "base": e["base"], "routes": [r.idx for r in e["Rdq"]],
                           "candidates": [r.idx for r in e["Rdq"]]} for e in Q],
            "demands": [d.name for d in D], "periods": [len(d.periods) for d in D]}
    return {"rows": lp.nrows, "cols": n_cols, "nnz": lp.nnz, "map": dmap}
