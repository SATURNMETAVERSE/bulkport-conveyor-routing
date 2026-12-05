"""The compact time-indexed MILP of our paper: the original MILP (milp_original.py) with a smaller matrix.

Same decisions, data and objective as the original MILP, with three changes:
  * x_dqrt only for candidate routes r in R_dq and start hours t in H_d (no variables fixed to zero);
  * an explicit service variable u_d: sum_r,t x_dqrt = u_d for every quality, sum_p y_dp = u_d;
  * the big-M no-overlap constraint (10) is replaced by one capacity row per equipment e and hour tau:
        sum over (q, r) using e, t in [tau - h_q, tau]  x_qrt  <=  1,
    the clique form of time-indexed resource constraints. A transport started at t occupies its equipment
    during hours t..t+h (integer h, 0 < ttr < 1), as in the windows of the original MILP.
Constraints (2), (3), (6), (7), (8), (13), (14) are kept exactly as in the original MILP.
Variable names follow milp_original.py, so milp_original.decode() reads the solutions.
"""
import math

import milp_original as mo
from milp_original import HMAX, THETA, TTE_AS_RUN, lists_of, b_param


def build(inst, rd, key, out_path=None, dry=False, tte_as_run=True, count_nnz=True):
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
    lp.write(f"\\ Compact time-indexed MILP (clique no-overlap) -- instance {key[0]}-{key[1]}\n")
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
    # (3) tardiness per list
    for di, d in enumerate(D):
        for lst in lists_of(d):
            k = qidx[(di, lst[-1])]
            h = d.qualities[lst[-1]].h
            K = HMAX + th[di] * (len(lst) - 1)
            for kk in lst:
                K = K + (tte_r + d.qualities[kk].h)
            lp.row(lp.terms(sum_t(k, lambda r, t: (t + r.ttr + h) - K)) + lp.terms([(-1, T[di])]), "<=", d.le - K)
    # (4') each quality starts exactly once if and only if its demand is served
    for k, e in enumerate(Q):
        lp.row(lp.terms(sum_t(k, lambda r, t: 1)) + lp.terms([(-1, U[e["di"]])]), "=", 0)
    # (6) successive qualities, (7) parallel lists: as in the original MILP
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
    for di, d in enumerate(D):
        k = last1[di]
        h, b = d.qualities[d.nq1 - 1].h, bb[di][d.nq1 - 1]
        parts = lp.terms(sum_t(k, lambda r, t: t + r.ttr + h + b))
        parts += lp.terms([(-(a_f - d.post), Y[di][p]) for p, (a_s, a_f) in enumerate(d.periods)])
        lp.row(parts, "<=", 0)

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
    dmap = {"instance": f"{key[0]}-{key[1]}", "hmax": HMAX, "tte_used_in_3": tte_r, "model": "compact",
            "qualities": [{"d": e["di"], "q": e["qi"], "demand": e["d"].name, "quality": e["q"].name,
                           "base": e["base"], "routes": [r.idx for r in e["Rdq"]],
                           "candidates": [r.idx for r in e["Rdq"]]} for e in Q],
            "demands": [d.name for d in D], "periods": [len(d.periods) for d in D]}
    return {"rows": lp.nrows, "cols": n_cols, "nnz": lp.nnz, "map": dmap}
