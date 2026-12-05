"""Re-planning after a disruption: the demands that have started are frozen, the rest is solved again.

One scenario per instance and kind, built from a reference optimal plan P (CP-SAT, seed 1):
  * the served demands of P are ordered by first start; the disruption time t0 is the first start of the
    median one (index n // 2); the demands that started before t0 are frozen (same routes, same starts);
  * breakdown: one piece of equipment of the route that P uses for the median demand's first quality (or,
    if every one of them is busy with frozen transports, of the next demand's) is unavailable during
    [t0, t0 + L_BREAK); among the candidates, the one most used by the unfrozen part of P;
  * delay: the first vessel that P starts at or after t0 arrives DELAY hours later than P planned: its
    earliest start becomes its planned start + DELAY (waiting is then counted from the new arrival).
Every other demand is planned again from t0 on, with the original costs; it may also be left unserved.
Both models receive the same scenario: CP-SAT through cpsat_model.solve(extra=...), the per-hour MILP
through milp_perhour.build(xfix=...)."""
import copy

import bulkport as bp

L_BREAK = 24      # hours of unavailability of the broken equipment
DELAY = 24        # hours of delay of the vessel


def served(sd):
    return sd["qualities"][0]["route"] is not None


def make(inst, rd, plan, kind):
    """Returns (instance for the re-planning, scenario dict) or None when the scenario does not apply."""
    D = inst.demands
    routes = {r.idx: r for r in rd["routes"]}
    order = sorted((sd["qualities"][0]["start"], di) for di, sd in enumerate(plan["demands"]) if served(sd))
    if len(order) < 2:
        return None
    t0 = int(round(order[len(order) // 2][0]))
    frozen = {di for s, di in order if s < t0}
    occ, use = {}, {}                  # equipment -> frozen busy intervals / hours used by the unfrozen part
    for s, di in order:
        for qi, sq in enumerate(plan["demands"][di]["qualities"]):
            a = int(round(sq["start"]))
            b = a + int(round(D[di].qualities[qi].h)) + 1
            for e in set(routes[sq["route"]].equipment):
                if di in frozen:
                    occ.setdefault(e, []).append((a, b))
                else:
                    use[e] = use.get(e, 0) + (b - a)
    sc = {"kind": kind, "t0": t0, "frozen": sorted(frozen), "n_served_ref": len(order),
          "n_replanned": len(D) - len(frozen)}
    inst2 = copy.deepcopy(inst)
    if kind == "breakdown":
        for s, di in order[len(order) // 2:]:
            r = routes[plan["demands"][di]["qualities"][0]["route"]]
            cands = [e for e in sorted(set(r.equipment), key=str)
                     if all(b <= t0 or a >= t0 + L_BREAK for a, b in occ.get(e, []))]
            if cands:
                e = max(cands, key=lambda x: use.get(x, 0))
                sc.update({"equipment": e, "window": [t0, t0 + L_BREAK], "hit_demand": D[di].name})
                return inst2, sc
        return None
    if kind == "delay":
        for s, di in order:
            if di not in frozen and D[di].name.startswith("Vessel") and int(round(s)) + DELAY < bp.HMAX - 1:
                new_es = int(round(s)) + DELAY
                sc.update({"delayed": D[di].name, "es_old": D[di].es, "es_new": new_es})
                inst2.demands[di].es = new_es
                return inst2, sc
        return None
    raise ValueError(kind)


def cp_extra(sc, plan):
    """Constraints for cpsat_model.solve(extra=...)."""
    frozen = set(sc["frozen"])

    def add(m, V, by_equipment):
        for di, v in enumerate(V):
            if di in frozen:
                m.Add(v["p"] == 1)
                for qi, sq in enumerate(plan["demands"][di]["qualities"]):
                    qv = v["q"][qi]
                    m.Add(qv["s"] == int(round(sq["start"])))
                    for r, lit in qv["lits"]:
                        m.Add(lit == (1 if r.idx == sq["route"] else 0))
            else:
                m.Add(v["q"][0]["s"] >= sc["t0"]).OnlyEnforceIf(v["p"])
        if sc["kind"] == "breakdown":
            a, b = sc["window"]
            m.AddNoOverlap(list(by_equipment.get(sc["equipment"], [])) + [m.NewFixedSizeIntervalVar(a, b - a, "down")])
    return add


def milp_fix(sc, plan, inst2):
    """Fixings for milp_perhour.build(xfix=...): None = free, 0 or 1 = fixed."""
    fixed = {}
    for di in sc["frozen"]:
        for qi, sq in enumerate(plan["demands"][di]["qualities"]):
            fixed[(di, qi)] = (sq["route"], int(round(sq["start"])))
    t0, e, win = sc["t0"], sc.get("equipment"), sc.get("window")

    def fix(di, qi, r, t):
        if (di, qi) in fixed:
            ro, s = fixed[(di, qi)]
            return 1 if (r.idx == ro and t == s) else None   # the other x of the quality follow from sum = u
        if t < t0:
            return 0
        if win and e in r.equipment and t <= win[1] - 1 and t + int(round(inst2.demands[di].qualities[qi].h)) + 1 > win[0]:
            return 0
        return None
    return fix


def verify(inst2, rd, plan, sc, sol):
    """Independent check of a re-planned solution: the problem's rules (bulkport checker) plus the scenario."""
    chk = bp.check_solution(inst2, rd, sol)
    issues = [s for s in chk["issues"] if "not transported" not in s]
    routes = {r.idx: r for r in rd["routes"]}
    frozen = set(sc["frozen"])
    changed = service_changed = 0
    for di, (sd, sr) in enumerate(zip(sol["demands"], plan["demands"])):
        if di in frozen:
            for a, b in zip(sd["qualities"], sr["qualities"]):
                if a["route"] != b["route"] or abs((a["start"] or 0) - (b["start"] or 0)) > 1e-6:
                    issues.append(f"{sd['name']}: frozen transport changed")
            continue
        if served(sd) != served(sr):
            service_changed += 1
        for qi, (a, b) in enumerate(zip(sd["qualities"], sr["qualities"])):
            if a["route"] != b["route"] or (a["start"] is not None and abs(a["start"] - (b["start"] or -1)) > 1e-6):
                changed += 1
        if served(sd):
            if sd["qualities"][0]["start"] < sc["t0"] - 1e-6:
                issues.append(f"{sd['name']}: starts before t0")
            if sc["kind"] == "breakdown":
                lo, hi = sc["window"]
                for qi, q in enumerate(sd["qualities"]):
                    if sc["equipment"] in routes[q["route"]].equipment:
                        s, h = q["start"], inst2.demands[di].qualities[qi].h
                        if s < hi and s + h + 1 > lo:
                            issues.append(f"{sd['name']}: uses the broken equipment")
    return {"checker_obj": round(chk["obj"], 6), "issues": issues[:5], "n_issues": len(issues),
            "transports_changed": changed, "service_changed": service_changed}
