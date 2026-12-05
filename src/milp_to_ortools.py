"""Load a time-indexed MILP (milp_original.py, milp_compact.py or milp_perhour.py), row by row, into an
OR-Tools model_builder model (no file conversion), so that CP-SAT solves exactly the same MILP (the ablation).

Memory-lean: each row goes straight into OR-Tools' model and no Python copy of the matrix is kept, so the
bridge stays small next to the solver even for the 1590-route models (up to 34 M columns).
x, y and u are binary; T and W are integers in hundredths of an hour (all data has <= 2 decimals), so the
model CP-SAT receives is exactly the MILP."""
from array import array
import numpy as np
from ortools.linear_solver.python import model_builder as mb
from ortools.linear_solver.python import model_builder_helper as mbh
import milp_original as mo

INF = float("inf")


class MBWriter(mo.LPWriter):
    def __init__(self):
        super().__init__(None, dry=True)
        self.dry, self.f = False, None
        self.m = mb.Model()
        self.h = self.m.helper
        self.xid = np.full(1 << 16, -1, dtype=np.int32)   # x-number -> column
        self.oid = {}                                        # other names (y, u, T, W) -> column
        self.names_o = {}                                    # column -> other name
        self.vscale = array("d")                             # 1 for binaries, 0.01 for T and W
        self.xnum = array("i")                               # column -> x-number (-1 if not x)
        self.head, self.in_obj = [], True

    def _new(self, ub, scale, xnum):
        j = self.h.add_var()
        self.h.set_var_lower_bound(j, 0.0)
        self.h.set_var_upper_bound(j, ub)
        self.h.set_var_integrality(j, True)
        self.vscale.append(scale)
        self.xnum.append(xnum)
        return j

    def var(self, name):
        if name[0] == "x":
            k = int(name[1:])
            if k >= len(self.xid):
                grown = np.full(max(2 * len(self.xid), k + 1), -1, dtype=np.int32)
                grown[:len(self.xid)] = self.xid
                self.xid = grown
            j = int(self.xid[k])
            if j < 0:
                j = self._new(1.0, 1.0, k)
                self.xid[k] = j
            return j
        j = self.oid.get(name)
        if j is None:
            if name[0] in "yu":
                j = self._new(1.0, 1.0, -1)
            else:                                           # T, W >= 0, integer hundredths of an hour
                j = self._new(1e7, 0.01, -1)
            self.oid[name] = j
            self.names_o[j] = name
        return j

    def write(self, s):
        if self.in_obj:
            if "Subject To" in s:
                self.head.append(s.split("Subject To")[0])
                self.in_obj = False
            else:
                self.head.append(s)

    def row(self, parts, sense, rhs, n_terms=None):
        """One constraint straight into OR-Tools' model (no Python copy of the matrix is kept)."""
        self.nrows += 1
        idx, cof = [], []
        for p in parts:
            tok = p.split()
            c = 1.0 if len(tok) == 2 else float(tok[1])
            if tok[0] == "-":
                c = -c
            if c == 0:
                continue
            j = self.var(tok[-1])
            idx.append(j)
            cof.append(c * self.vscale[j])
        if not idx:
            return
        if len(set(idx)) < len(idx):                         # OR-Tools rejects repeated columns in a row
            acc = {}
            for j, c in zip(idx, cof):
                acc[j] = acc.get(j, 0.0) + c
            idx, cof = list(acc), list(acc.values())
        self.nnz += len(idx)
        h = self.h
        r = h.add_linear_constraint()
        h.set_constraint_lower_bound(r, rhs if sense in (">=", "=") else -INF)
        h.set_constraint_upper_bound(r, rhs if sense in ("<=", "=") else INF)
        h.add_terms_to_constraint(r, [mbh.Variable(h, j) for j in idx], cof)

    def close(self):
        txt = "".join(self.head).split("obj:", 1)[1].split()
        obj = {}
        i = 0
        while i < len(txt):
            sign = -1.0 if txt[i] == "-" else 1.0
            if not txt[i + 1][0].isalpha():
                coef, name, i = float(txt[i + 1]), txt[i + 2], i + 3
            else:
                coef, name, i = 1.0, txt[i + 1], i + 2
            j = self.var(name)
            obj[j] = obj.get(j, 0.0) + sign * coef * self.vscale[j]
        for j, c in obj.items():
            self.h.set_var_objective_coefficient(j, c)
        self.h.set_maximize(False)
        self.xnum_np = np.frombuffer(self.xnum, dtype=np.int32)
        self.scale_np = np.frombuffer(self.vscale, dtype=np.float64)
        self.closed = True

    def values(self, solver):
        """name -> value for the nonzero columns of the solver's solution (T and W back in hours)."""
        v = np.asarray(solver._Solver__solve_helper.variable_values()) * self.scale_np
        out = {}
        for j in np.flatnonzero(np.abs(v) > 1e-9):
            k = int(self.xnum_np[j])
            out["x" + str(k) if k >= 0 else self.names_o[int(j)]] = float(v[j])
        return out


def build_model(builder, inst, rd, key):
    """builder: the build() of one of the three MILP modules. Returns (mb.Model, writer, variable map)."""
    with mo.redirect(MBWriter()) as w:
        info = builder(inst, rd, key, "unused.lp")
    if not getattr(w, "closed", False):
        w.close()
    return w.m, w, info["map"]
