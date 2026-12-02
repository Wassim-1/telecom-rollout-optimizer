"""Module 1 : localisation et phasage des sites (PLNE).

Maximise le profit (revenus de couverture - construction - exploitation) sous
budgets annuels et obligation de couverture à la dernière période.
Modèle complet : README, section 4.2.
"""
import gurobipy as gp
from gurobipy import GRB

from .geo import coverage

DEFAULT_PARAMS = {
    "rho": 120.0,        # revenu annuel par personne couverte
    "radius_km": 5.0,    # rayon de couverture R
    "min_cov": 0.9,      # alpha : part de population couverte à la fin
    "time_limit": 20,    # secondes
}


def solve(params: dict, data: dict) -> dict:
    """data : {"sites", "zones", "budget", "dist"} (voir pipeline.load_data).

    Renvoie un dictionnaire de résultats ; status != "OPTIMAL"/"TIME_LIMIT"
    signifie qu'aucune solution n'est disponible.
    """
    p_ = {**DEFAULT_PARAMS, **params}
    sites, zones, budget = data["sites"], data["zones"], data["budget"]
    rho, min_cov = p_["rho"], p_["min_cov"]

    K, Z, T = list(sites.index), list(zones.index), list(budget.index)
    f, o, p = sites["prix_construction"], sites["prix_operation"], zones["population"]
    a = coverage(data["dist"], p_["radius_km"])

    m = gp.Model("m1_placement")
    m.Params.OutputFlag = 0
    m.Params.TimeLimit = p_["time_limit"]

    y = m.addVars(K, T, vtype=GRB.BINARY, name="y")   # site existe à t
    b = m.addVars(K, T, vtype=GRB.BINARY, name="b")   # site construit à t
    c = m.addVars(Z, T, vtype=GRB.BINARY, name="c")   # zone couverte à t

    revenue = gp.quicksum(rho * p[z] * c[z, t] for z in Z for t in T)
    build_cost = gp.quicksum(f[k] * b[k, t] for k in K for t in T)
    op_cost = gp.quicksum(o[k] * y[k, t] for k in K for t in T)
    m.setObjective(revenue - build_cost - op_cost, GRB.MAXIMIZE)

    for k in K:
        for i, t in enumerate(T):
            prev = y[k, T[i - 1]] if i > 0 else 0           # y_{k,0} = 0
            m.addConstr(y[k, t] == prev + b[k, t], name=f"state[{k},{t}]")

    m.addConstrs((c[z, t] <= gp.quicksum(y[k, t] for k in K if a[k, z]) for z in Z for t in T),
                 name="cover")
    m.addConstrs((gp.quicksum(f[k] * b[k, t] for k in K) <= budget[t] for t in T), name="budget")
    m.addConstr(gp.quicksum(p[z] * c[z, T[-1]] for z in Z) >= min_cov * p.sum(), name="license")

    m.optimize()

    status = {GRB.OPTIMAL: "OPTIMAL", GRB.TIME_LIMIT: "TIME_LIMIT",
              GRB.INFEASIBLE: "INFEASIBLE"}.get(m.Status, str(m.Status))
    res = {"status": status, "params": p_, "periods": T, "coverage": a}
    if m.SolCount == 0:
        return res

    res.update({
        "profit": m.ObjVal,
        "gap": m.MIPGap,
        "revenue": revenue.getValue(),
        "build_cost": build_cost.getValue(),
        "op_cost": op_cost.getValue(),
        "built": {t: [k for k in K if b[k, t].X > 0.5] for t in T},
        "open_sites": {t: [k for k in K if y[k, t].X > 0.5] for t in T},
        "covered_zones": {t: [z for z in Z if c[z, t].X > 0.5] for t in T},
    })
    res["covered_pop"] = {t: int(p[res["covered_zones"][t]].sum()) for t in T}
    res["coverage_rate"] = {t: res["covered_pop"][t] / p.sum() for t in T}
    return res
