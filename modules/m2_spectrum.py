"""Module 2 : allocation du spectre radio (PL).

Pour chaque période, répartit le spectre entre les sites ouverts (issus de M1)
et décide quel site sert quelle zone couverte, au moindre coût de spectre.
Toutes les variables sont continues. Modèle complet : README, section 4.3.
"""
import gurobipy as gp
from gurobipy import GRB

DEFAULT_PARAMS = {
    "delta": [0.003, 0.004, 0.005],  # demande par habitant (Mbps) pour chaque période
    "W": 100.0,                      # spectre total disponible (MHz)
    "w_max": 40.0,                   # bande maximale par site (MHz)
    "eta_max": 5.0,                  # efficacité spectrale au pied du site (Mbps/MHz)
    "eta_edge": 0.3,                 # efficacité au bord de la cellule, en fraction de eta_max
    "penalty": 1e5,                  # M : pénalité par Mbps non servi
}


def efficiency(dist_km: float, radius_km: float, eta_max: float, eta_edge: float) -> float:
    """eta_kz : décroît linéairement de eta_max (d = 0) à eta_edge * eta_max (d = R)."""
    return eta_max * (1 - (1 - eta_edge) * dist_km / radius_km)


def solve(params: dict, data: dict, m1: dict) -> dict:
    """data : {"sites", "zones", "dist"} ; m1 : résultat de m1_placement.solve."""
    p_ = {**DEFAULT_PARAMS, **params}
    if "open_sites" not in m1:
        return {"status": "NO_INPUT", "params": p_}

    sites, zones, dist = data["sites"], data["zones"], data["dist"]
    T = m1["periods"]
    a = m1["coverage"]
    R = m1["params"]["radius_km"]
    pi, pop = sites["prix_mhz"], zones["population"]

    delta = p_["delta"]
    if len(delta) != len(T):
        raise ValueError(f"delta doit avoir {len(T)} valeurs (une par période), reçu {len(delta)}")
    delta = dict(zip(T, delta))

    # Ensembles issus de M1 : K_t (sites ouverts), Z_t (zones couvertes)
    K_t, Z_t = m1["open_sites"], m1["covered_zones"]
    KT = [(k, t) for t in T for k in K_t[t]]
    ZT = [(z, t) for t in T for z in Z_t[t]]
    arcs = [(k, z, t) for t in T for k in K_t[t] for z in Z_t[t] if a[k, z]]
    eta = {(k, z): efficiency(dist.at[k, z], R, p_["eta_max"], p_["eta_edge"])
           for (k, z, _) in arcs}
    demand = {(z, t): pop[z] * delta[t] for (z, t) in ZT}

    m = gp.Model("m2_spectrum")
    m.Params.OutputFlag = 0

    w = m.addVars(KT, lb=0, ub=p_["w_max"], name="w")    # bande du site (w <= w_max)
    x = m.addVars(arcs, lb=0, name="x")                   # trafic site -> zone
    s = m.addVars(ZT, lb=0, name="s")                     # demande non servie

    spectrum_cost = gp.quicksum(pi[k] * w[k, t] for (k, t) in KT)
    unserved = gp.quicksum(s[z, t] for (z, t) in ZT)
    m.setObjective(spectrum_cost + p_["penalty"] * unserved, GRB.MINIMIZE)

    m.addConstrs((x.sum("*", z, t) + s[z, t] == demand[z, t] for (z, t) in ZT), name="demand")
    m.addConstrs((gp.quicksum(x[k, z, t] / eta[k, z] for z in Z_t[t] if a[k, z]) <= w[k, t]
                  for (k, t) in KT), name="band")
    total = m.addConstrs((w.sum("*", t) <= p_["W"] for t in T), name="total_spectrum")

    m.optimize()
    if m.Status != GRB.OPTIMAL:
        return {"status": str(m.Status), "params": p_}

    load = {(k, t): sum(x[k, z, t].X for z in Z_t[t] if a[k, z]) for (k, t) in KT}
    return {
        "status": "OPTIMAL",
        "params": p_,
        "periods": T,
        "cost": m.ObjVal,
        "spectrum_cost": spectrum_cost.getValue(),
        "band": {kt: w[kt].X for kt in KT},                       # w_kt (MHz)
        "load": load,                                              # L_kt (Mbps) -> M3
        "flows": {arc: x[arc].X for arc in arcs if x[arc].X > 1e-6},
        "demand": demand,
        "unserved": {zt: s[zt].X for zt in ZT if s[zt].X > 1e-6},
        "total_demand": {t: sum(demand[z, t] for z in Z_t[t]) for t in T},
        "total_unserved": {t: sum(s[z, t].X for z in Z_t[t]) for t in T},
        "spectrum_used": {t: sum(w[k, t].X for k in K_t[t]) for t in T},
        # Prix fantôme : baisse du coût pour 1 MHz de plus (Pi <= 0 pour un min avec <=)
        "mhz_shadow_price": {t: max(0.0, -total[t].Pi) for t in T},
    }
