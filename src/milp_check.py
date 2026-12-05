"""Evaluate plans against every row of a time-indexed MILP, without a solver.

A plan (bulkport solution format) is turned into values of the MILP's variables; the builder then passes its
rows to an evaluator instead of writing a file, and each row is checked at that point. Used to check that
solver plans satisfy the original MILP (verify_solutions.py), that the published plans satisfy our rebuilt
MILP (audit_published_solutions.py), and that the per-hour MILP keeps the optimal plans (check_perhour_rows.py).
"""
import math

import milp_original as mo


class EvalWriter(mo.LPWriter):
    """Same interface as the LP writer, but evaluates each row at a point instead of writing it."""

    def __init__(self, values, tol=1e-6):
        super().__init__(None, dry=True)
        self.dry, self.f, self.values, self.tol = False, None, values, tol
        self.violations, self.head, self.in_obj = [], [], True

    def write(self, s):
        if self.in_obj:
            if "Subject To" in s:
                self.head.append(s.split("Subject To")[0])
                self.in_obj = False
            else:
                self.head.append(s)

    def row(self, parts, sense, rhs, n_terms=None):
        self.nrows += 1
        act, vals = 0.0, self.values
        for p in parts:
            v = vals.get(p.rsplit(" ", 1)[1])
            if v:
                tok = p.split()
                coef = 1.0 if len(tok) == 2 else float(tok[1])
                act += (-coef if tok[0] == "-" else coef) * v
        if not satisfied(act, sense, rhs, self.tol):
            self.violations.append((self.nrows, sense, rhs, act))

    def objective(self):
        """The objective, evaluated as written in the LP text."""
        txt = "".join(self.head).split("obj:", 1)[1].split()
        val, i = 0.0, 0
        while i < len(txt):
            sign = -1.0 if txt[i] == "-" else 1.0
            if not txt[i + 1][0].isalpha():
                coef, name, i = float(txt[i + 1]), txt[i + 2], i + 3
            else:
                coef, name, i = 1.0, txt[i + 1], i + 2
            val += sign * coef * self.values.get(name, 0.0)
        return val

    def close(self):
        pass


class MultiEvalWriter(EvalWriter):
    """Evaluates every row at several points in one pass (the row terms are generated only once)."""

    def __init__(self, points, tol=1e-6):
        super().__init__({}, tol)
        self.points = points
        self.index = {}
        for i, v in enumerate(points):
            for name, x in v.items():
                if x:
                    self.index.setdefault(name, []).append((i, x))
        self.viol = [[] for _ in points]

    def row(self, parts, sense, rhs, n_terms=None):
        self.nrows += 1
        act = [0.0] * len(self.points)
        idx = self.index
        for p in parts:
            hits = idx.get(p.rsplit(" ", 1)[1])
            if hits:
                tok = p.split()
                coef = 1.0 if len(tok) == 2 else float(tok[1])
                coef = -coef if tok[0] == "-" else coef
                for i, x in hits:
                    act[i] += coef * x
        for i, a in enumerate(act):
            if not satisfied(a, sense, rhs, self.tol):
                self.viol[i].append((self.nrows, sense, rhs, a))

    def objectives(self):
        out = []
        for v in self.points:
            self.values = v
            out.append(self.objective())
        return out


def satisfied(act, sense, rhs, tol):
    if sense == "<=":
        return act <= rhs + tol
    if sense == ">=":
        return act >= rhs - tol
    return abs(act - rhs) <= tol


def point_from_solution(sol, dmap, inst, tte, notes=None):
    """MILP variable values of a plan (bulkport solution format), for any of the three MILPs: x, y, T, W, and
    the service variables u of the compact and per-hour MILPs (absent from the original MILP, so unused there).
    If the period of a served demand is missing (one published file is truncated), the period that fits is
    used and a note is appended to `notes`."""
    vals, k = {}, 0
    for di, (d, sd) in enumerate(zip(inst.demands, sol["demands"])):
        vals[f"T{di}"] = sd["T"]
        vals[f"W{di}"] = sd["W"]
        for p, y in enumerate(sd.get("Y") or []):
            if y:
                vals[f"y{di}_{p}"] = 1.0
        served = any(q["route"] is not None for q in sd["qualities"])
        if served:
            vals[f"u{di}"] = 1.0
        if served and not sd.get("Y"):
            s0, e1 = sd["qualities"][0]["start"], sd["qualities"][d.nq1 - 1]["end"]
            ok = [p for p, (a_s, a_f) in enumerate(d.periods)
                  if s0 >= a_s + d.pre - math.ceil(tte) and e1 <= a_f - d.post]
            vals[f"y{di}_{ok[0]}"] = 1.0
            if notes is not None:
                notes.append(f"{d.name}: period {ok[0] + 1} of {len(d.periods)} (Y missing in file)")
        for qi, sq in enumerate(sd["qualities"]):
            qm = dmap["qualities"][k]
            k += 1
            if sq["route"] is not None:
                t = int(round(sq["start"]))
                vals[f"x{qm['base'] + qm['routes'].index(sq['route']) * mo.HMAX + t}"] = 1.0
    return vals


def evaluate(builder, inst, rd, key, sol, values=None):
    """(rows checked, violated rows, objective) of a plan in the MILP that `builder` writes.
    `values` replaces the point computed from the plan (to test corrupted points)."""
    dry = builder(inst, rd, key, dry=True, count_nnz=False)
    vals = values if values is not None else point_from_solution(sol, dry["map"], inst, rd["tte"])
    with mo.redirect(EvalWriter(vals)) as ev:
        builder(inst, rd, key, "unused.lp")
    return ev.nrows, ev.violations, ev.objective()


def evaluate_many(builder, inst, rd, key, sols):
    """Like evaluate() for several plans of one instance, in one pass: [(rows checked, violations, objective)]."""
    dry = builder(inst, rd, key, dry=True, count_nnz=False)
    points = [point_from_solution(s, dry["map"], inst, rd["tte"]) for s in sols]
    with mo.redirect(MultiEvalWriter(points)) as ev:
        builder(inst, rd, key, "unused.lp")
    return [(ev.nrows, ev.viol[i], o) for i, o in enumerate(ev.objectives())]
