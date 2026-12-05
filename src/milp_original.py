"""The original time-indexed MILP of Mallah et al., "Modeling the bulk port belt-conveyor routing problem
considering interactions", IEEE Access 11 (2023), called Rdq-routing in their paper. It is rebuilt so that
CPLEX 20.1 sees the same model as in their runs, and written as a CPLEX LP file, streamed row by row so that
large models never need the matrix in memory.

What comes from their paper: objective (1) and constraints (2)-(19) of the Rdq-routing model.
What comes from their CPLEX logs and published solutions (their paper does not state it):
  * x_dqrt exists for every route r and every hour t in [0, 359]; routes with the quality's source and
    destination but too little capacity appear in no constraint, so CPLEX never sees them
    (this gives their column counts exactly, 111 of 111 logs);
  * (5) is one row; (9), (4), (19) one row per quality; (11) one row per candidate route;
    the domains (15)-(18) are written as rows (x only for candidate routes, all 360 hours);
  * theta = 2 h for vessels, 1 h for stocks; b_dq = max(0, h_parallel - h_q);
  * the tte used in (3) is rounded to 0.1 (0.4 for the 55/105-route files, 0.5 for 1590), except
    I1-14-1590 and I4-14-1590 whose logs show 0.4 (see TTE_AS_RUN).
Their code is not public, so row counts can differ slightly from their logs; check_sizes.py compares them.

The other MILPs (milp_compact.py, milp_perhour.py) reuse the LP writer, the helpers and the variable names
of this module, so decode() reads the solutions of all three.
"""
import bisect
import contextlib
import gzip
import io
import json
import math

HMAX = 360
THETA = {"Vessel": 2, "Stock": 1, "Truck": 0}
# tte value their runs used in (3), read off the first incumbent ("serve nothing") in their logs
TTE_AS_RUN = {("I1-14", 1590): 0.4, ("I4-14", 1590): 0.4}


def lists_of(d):
    l1 = list(range(d.nq1))
    return [l1] + ([list(range(d.nq1, d.nq1 + d.nq2))] if d.n_equip == 2 else [])


def b_param(d):
    b = [0.0] * len(d.qualities)
    if d.n_equip == 2:
        l1, l2 = lists_of(d)
        for pos in range(min(len(l1), len(l2))):
            a, c = l1[pos], l2[pos]
            b[a] = max(0.0, d.qualities[c].h - d.qualities[a].h)
            b[c] = max(0.0, d.qualities[a].h - d.qualities[c].h)
    return b


def num(v):
    """Shortest string that reads back as the same double."""
    if float(v).is_integer():
        return str(int(v))
    return repr(float(v))


class LPWriter:
    """Minimal CPLEX-LP writer. Lines stay under 560 characters (CPLEX limit)."""

    def __init__(self, path, dry=False):
        self.dry = dry
        if dry:
            self.f = None
        elif path.endswith(".gz"):          # for the multi-GB models: CPLEX reads .lp.gz directly
            self.f = io.TextIOWrapper(io.BufferedWriter(gzip.GzipFile(path, "wb", compresslevel=1), 1 << 22),
                                      encoding="ascii")
        else:
            self.f = io.open(path, "w", encoding="ascii", buffering=1 << 22)
        self.nrows = 0
        self.nnz = 0
        self.cols = set() if not dry else None

    def write(self, s):
        if not self.dry:
            self.f.write(s)

    def terms(self, pairs):
        """pairs: iterable of (coef, name). Returns list of ' + 3 x1' strings (zero coefs dropped)."""
        out = []
        for c, n in pairs:
            if c == 0:
                continue
            if c == 1:
                out.append(" + " + n)
            elif c == -1:
                out.append(" - " + n)
            elif c > 0:
                out.append(" + " + num(c) + " " + n)
            else:
                out.append(" - " + num(-c) + " " + n)
        return out

    def row(self, parts, sense, rhs, n_terms=None):
        """parts: iterable of formatted term strings (streamed). In dry mode pass n_terms instead."""
        self.nrows += 1
        if self.dry:
            if n_terms is None:
                n_terms = sum(1 for _ in parts)
            self.nnz += n_terms
            return
        f = self.f
        head = f" c{self.nrows}:"
        f.write(head)
        line_len = len(head)
        k = 0
        for p in parts:
            if line_len + len(p) > 250:
                f.write("\n  ")
                line_len = 2
            f.write(p)
            line_len += len(p)
            k += 1
        if k == 0:              # keep the row (Concert extracts empty ranges); CPLEX needs one term
            f.write(" + 0 " + self.anycol)
        f.write(f" {sense} {num(rhs)}\n")
        self.nnz += k

    def close(self):
        if self.f:
            self.f.close()


@contextlib.contextmanager
def redirect(writer):
    """Inside the block, every MILP builder (this module, milp_compact, milp_perhour) passes its rows to
    `writer`, an object with the interface of LPWriter, instead of writing a file. milp_check evaluates the
    rows at a plan; milp_to_ortools loads them into an OR-Tools model."""
    global LPWriter
    saved = LPWriter
    LPWriter = lambda path, dry=False: writer
    try:
        yield writer
    finally:
        LPWriter = saved


def build(inst, rd, key, out_path=None, dry=False, tte_as_run=True, count_nnz=True):
    """Write the model. key = (sheet, n_routes). Returns size info and the decoding map."""
    R = rd["routes"]
    D = inst.demands
    E = rd["equipment"]
    sheet, n_routes = key
    tte_r = TTE_AS_RUN.get(key, round(rd["tte"], 1)) if tte_as_run else round(rd["tte"], 1)
    ceil_tte = math.ceil(rd["tte"])
    M = sum(len(d.qualities) for d in D)

    # ---- columns -------------------------------------------------------------------------
    Q = []           # one entry per (d, q)
    base = 0
    for di, d in enumerate(D):
        for qi, q in enumerate(d.qualities):
            Rog = [r for r in R if r.source == q.src and r.destination == q.dest]
            Rdq = [r for r in Rog if q.flow <= r.capacity]
            og_ids = {r.idx for r in Rog}
            dq_ids = {r.idx for r in Rdq}
            kept = [r for r in R if r.idx not in og_ids or r.idx in dq_ids]
            pos = {r.idx: i for i, r in enumerate(kept)}
            Q.append({"di": di, "qi": qi, "d": d, "q": q, "Rdq": Rdq, "kept": kept, "pos": pos,
                      "base": base, "s": math.ceil(d.es), "not_og": [r for r in R if r.idx not in og_ids]})
            base += len(kept) * HMAX
    n_x = base
    qidx = {(e["di"], e["qi"]): k for k, e in enumerate(Q)}

    def X(k, r, t):
        e = Q[k]
        return "x" + str(e["base"] + e["pos"][r.idx] * HMAX + t)

    kind = [d.name.split("_")[0] for d in D]
    th = [THETA[kd] for kd in kind]
    bb = [b_param(d) for d in D]
    W = [f"W{di}" for di in range(len(D))]
    T = [f"T{di}" for di in range(len(D))]
    Y = [[f"y{di}_{p}" for p in range(len(d.periods))] for di, d in enumerate(D)]

    lp = LPWriter(out_path, dry=dry)
    lp.anycol = "x0"
    lp.write(f"\\ Rdq-routing MILP, Mallah et al. IEEE Access 2023 -- instance {sheet}-{n_routes}\n"
             f"\\ tte used in (3): {tte_r}; M = {M}; Hmax = {HMAX}\n")
    lp.write("Minimize\n obj:")
    objp = []
    for di, d in enumerate(D):
        objp += lp.terms([(d.tard_pen, T[di]), (d.wait_cost, W[di])])
    line = 0
    for p in objp:
        if line > 200:
            lp.write("\n  ")
            line = 0
        lp.write(p)
        line += len(p)
    lp.write("\nSubject To\n")

    def sum_t(k, coef_fn, t_range=None):
        """terms sum_{r in Rdq} sum_{t in H_d} coef_fn(r, t) * x_kr t"""
        e = Q[k]
        trange = range(e["s"], HMAX) if t_range is None else t_range
        return [(coef_fn(r, t), X(k, r, t)) for r in e["Rdq"] for t in trange]

    first = {di: qidx[(di, 0)] for di in range(len(D))}
    last1 = {di: qidx[(di, d.nq1 - 1)] for di, d in enumerate(D)}

    # (2) waiting time, q = 1:  sum (t - Hmax) x - W <= s - Hmax
    for di, d in enumerate(D):
        k = first[di]
        lp.row(lp.terms(sum_t(k, lambda r, t: t - HMAX)) + lp.terms([(-1, W[di])]), "<=", Q[k]["s"] - HMAX)
    # (3) tardiness per list i: sum (t + ttr + h - K) x - T <= f - K
    for di, d in enumerate(D):
        for lst in lists_of(d):
            k = qidx[(di, lst[-1])]
            h = d.qualities[lst[-1]].h
            K = HMAX + th[di] * (len(lst) - 1)
            for kk in lst:
                K = K + (tte_r + d.qualities[kk].h)
            lp.row(lp.terms(sum_t(k, lambda r, t: (t + r.ttr + h) - K)) + lp.terms([(-1, T[di])]), "<=",
                   d.le - K)
    # (4) at most one start per quality
    for k in range(len(Q)):
        lp.row(lp.terms(sum_t(k, lambda r, t: 1)), "<=", 1)
    # (5) no start before s_d (one row)
    if dry:
        lp.row(None, "=", 0, n_terms=sum(len(e["Rdq"]) * e["s"] for e in Q))
    else:
        lp.row((" + " + X(k, r, t) for k, e in enumerate(Q) for r in e["Rdq"] for t in range(0, e["s"])), "=", 0)
    # (6) successive qualities: sum (t + ceil(ttr) + h + theta + b) x_q - sum t x_q' = 0
    for di, d in enumerate(D):
        for lst in lists_of(d):
            for a, c in zip(lst, lst[1:]):
                ka, kc = qidx[(di, a)], qidx[(di, c)]
                ha, ba = d.qualities[a].h, bb[di][a]
                parts = lp.terms(sum_t(ka, lambda r, t: t + math.ceil(r.ttr) + ha + th[di] + ba))
                parts += lp.terms(sum_t(kc, lambda r, t: -t))
                lp.row(parts, "=", 0)
    # (7) parallel lists start together
    for di, d in enumerate(D):
        if d.n_equip == 2:
            k1, k2 = qidx[(di, 0)], qidx[(di, d.nq1)]
            parts = lp.terms(sum_t(k1, lambda r, t: t + math.ceil(r.ttr)))
            parts += lp.terms(sum_t(k2, lambda r, t: -(t + math.ceil(r.ttr))))
            lp.row(parts, "=", 0)
    # (8) precedence (d, d'): sum (t + ttr + h + b + eps) x_{d,nQ1} - sum (t - Hmax) x_{d',1} <= Hmax
    for (d0, d1, eps) in inst.precedences:
        A = D[d0]
        ka, kb = last1[d0], first[d1]
        ha, ba = A.qualities[A.nq1 - 1].h, bb[d0][A.nq1 - 1]
        parts = lp.terms(sum_t(ka, lambda r, t: t + r.ttr + ha + ba + eps))
        parts += lp.terms(sum_t(kb, lambda r, t: -(t - HMAX)))
        lp.row(parts, "<=", HMAX)
    # (9) capacity: sum (l - C) x <= 0
    for k, e in enumerate(Q):
        l_dq = e["q"].flow
        lp.row(lp.terms(sum_t(k, lambda r, t: l_dq - r.capacity)), "<=", 0)
    # (10) no overlap on shared equipment
    users = {}
    for k, e in enumerate(Q):
        for r in e["Rdq"]:
            for eq in r.equipment:
                users.setdefault(eq, []).append((k, r))
    for k, e in enumerate(Q):
        h = e["q"].h
        for eq in E:
            Rdqe = [r for r in e["Rdq"] if eq in r.equipment]
            if not Rdqe:
                continue
            others = [(k2, r2, Q[k2]["base"] + Q[k2]["pos"][r2.idx] * HMAX, Q[k2]["q"].h)
                      for (k2, r2) in users.get(eq, []) if k2 != k]
            for r in Rdqe:
                if dry and not count_nnz:          # same loop bounds, rows counted in bulk
                    lp.nrows += HMAX - e["s"]
                    continue
                xr = Q[k]["base"] + Q[k]["pos"][r.idx] * HMAX
                for t in range(e["s"], HMAX):
                    sig = math.floor(min(HMAX - 1, t + r.ttr + h))
                    if dry:
                        n = 1 + sum(max(0, sig - math.ceil(max(0, t - h2 - r2.ttr)) + 1)
                                    for (_, r2, _, h2) in others)
                        lp.row(None, "<=", M, n_terms=n)
                        continue
                    parts = []
                    for (_, r2, off, h2) in others:
                        phi = math.ceil(max(0, t - h2 - r2.ttr))
                        parts.extend(" + x" + str(i) for i in range(off + phi, off + sig + 1))
                    parts.append(" + " + str(M) + " x" + str(xr + t))
                    lp.row(parts, "<=", M)
    # (11) route endpoints: sum_t x <= e_o * e_g (= 1 for candidate routes)
    for k, e in enumerate(Q):
        for r in e["Rdq"]:
            if dry:
                lp.row(None, "<=", 1, n_terms=HMAX - e["s"])
            else:
                lp.row((" + " + X(k, r, t) for t in range(e["s"], HMAX)), "<=", 1)
    # (12) at most one available period
    for di, d in enumerate(D):
        lp.row(lp.terms([(1, y) for y in Y[di]]), "<=", 1)
    # (13) start inside the chosen period: sum (a_s + pre - ceil(tte)) y - sum t x_{d,1} <= 0
    for di, d in enumerate(D):
        parts = lp.terms([(a_s + d.pre - ceil_tte, Y[di][p]) for p, (a_s, a_f) in enumerate(d.periods)])
        parts += lp.terms(sum_t(first[di], lambda r, t: -t))
        lp.row(parts, "<=", 0)
    # (14) end inside the chosen period: sum (t + ttr + h + b) x_{d,nQ1} - sum (a_f - post) y <= 0
    for di, d in enumerate(D):
        k = last1[di]
        h, b = d.qualities[d.nq1 - 1].h, bb[di][d.nq1 - 1]
        parts = lp.terms(sum_t(k, lambda r, t: t + r.ttr + h + b))
        parts += lp.terms([(-(a_f - d.post), Y[di][p]) for p, (a_s, a_f) in enumerate(d.periods)])
        lp.row(parts, "<=", 0)
    # (15) (16) T >= 0, W >= 0 as rows
    for di in range(len(D)):
        lp.row([" + " + T[di]], ">=", 0)
    for di in range(len(D)):
        lp.row([" + " + W[di]], ">=", 0)
    # (17) 0 <= x <= 1 as rows, candidate routes, all hours
    for k, e in enumerate(Q):
        for r in e["Rdq"]:
            for t in range(HMAX):
                if dry:
                    lp.row(None, ">=", 0, n_terms=1)
                    lp.row(None, "<=", 1, n_terms=1)
                    continue
                n = X(k, r, t)
                lp.row([" + " + n], ">=", 0)
                lp.row([" + " + n], "<=", 1)
    # (18) 0 <= y <= 1 as rows
    for di in range(len(D)):
        for y in Y[di]:
            lp.row([" + " + y], ">=", 0)
            lp.row([" + " + y], "<=", 1)
    # (19) routes with another source or destination are forbidden
    for k, e in enumerate(Q):
        if dry:
            lp.row(None, "=", 0, n_terms=len(e["not_og"]) * HMAX)
        else:
            lp.row((" + " + X(k, r, t) for r in e["not_og"] for t in range(HMAX)), "=", 0)

    # ---- sections -------------------------------------------------------------------------
    lp.write("Bounds\n")
    for di in range(len(D)):
        lp.write(f" {T[di]} >= 0\n {W[di]} >= 0\n")
    lp.write("Binaries\n")
    if not dry:
        for k, e in enumerate(Q):
            for i in range(e["base"], e["base"] + len(e["kept"]) * HMAX, 20):
                lp.write(" " + " ".join("x" + str(j) for j in range(i, min(i + 20, e["base"] + len(e["kept"]) * HMAX))) + "\n")
        for di in range(len(D)):
            lp.write(" " + " ".join(Y[di]) + "\n")
    lp.write("End\n")
    lp.close()

    n_cols = n_x + 2 * len(D) + sum(len(y) for y in Y)
    dmap = {"instance": f"{sheet}-{n_routes}", "hmax": HMAX, "tte_used_in_3": tte_r,
            "qualities": [{"d": e["di"], "q": e["qi"], "demand": e["d"].name, "quality": e["q"].name,
                           "base": e["base"], "routes": [r.idx for r in e["kept"]],
                           "candidates": [r.idx for r in e["Rdq"]]} for e in Q],
            "demands": [d.name for d in D], "periods": [len(d.periods) for d in D]}
    return {"rows": lp.nrows, "cols": n_cols, "nnz": lp.nnz, "map": dmap}


def decode(values, dmap, routes, inst):
    """values: dict name -> value. Returns a solution dict in bulkport.parse_result format."""
    by_idx = {r.idx: r for r in routes}
    starts = {}
    for name, v in values.items():
        if name.startswith("x") and v > 0.5:
            starts[int(name[1:])] = v
    quals = dmap["qualities"]
    bases = [qq["base"] for qq in quals]
    chosen = {}
    for i in starts:
        k = bisect.bisect_right(bases, i) - 1
        off = i - quals[k]["base"]
        r = quals[k]["routes"][off // HMAX]
        t = off % HMAX
        chosen.setdefault(k, []).append((r, t))
    sol = {"demands": []}
    k = 0
    for di, d in enumerate(inst.demands):
        qs = []
        for qi, q in enumerate(d.qualities):
            c = chosen.get(k, [])
            if c:
                r, t = c[0]
                qs.append({"i": qi + 1, "name": q.name, "x": 1, "route": r, "start": float(t),
                           "end": t + by_idx[r].ttr + q.h, "n_starts": len(c)})
            else:
                qs.append({"i": qi + 1, "name": q.name, "x": 0, "route": None, "start": None, "end": None,
                           "n_starts": 0})
            k += 1
        ys = [1 if values.get(f"y{di}_{p}", 0) > 0.5 else 0 for p in range(len(d.periods))]
        sol["demands"].append({"name": d.name, "T": values.get(f"T{di}", 0.0), "W": values.get(f"W{di}", 0.0),
                               "qualities": qs, "Y": ys})
    return sol


if __name__ == "__main__":
    import argparse
    import bulkport as bp
    ap = argparse.ArgumentParser(description="Write the original MILP of one instance as a CPLEX LP file.")
    ap.add_argument("xlsx", help="network workbook, e.g. \"Routes and demands' data set on 55 routes.xlsx\"")
    ap.add_argument("sheet", help="instance sheet, e.g. I1-8")
    ap.add_argument("out", help="output .lp (or .lp.gz) path; the variable map goes to OUT.map.json")
    a = ap.parse_args()
    rd = bp.load_routes(a.xlsx)
    inst = bp.load_instance(a.xlsx, a.sheet)
    nr = len(rd["routes"])
    info = build(inst, rd, (a.sheet, nr), a.out)
    json.dump(info["map"], open(a.out + ".map.json", "w"))
    print(f"{a.sheet}-{nr}: rows {info['rows']}, cols {info['cols']}, nnz {info['nnz']}")
