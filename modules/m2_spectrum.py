"""Module 2 : allocation du spectre radio multi-bandes (PL).

Pour chaque période, répartit le spectre de chaque bande de fréquences entre
les sites ouverts (issus de M1) et décide quel site sert quelle zone couverte,
sur quelle bande, au moindre coût de spectre.
Toutes les variables sont continues. Modèle complet : README, section 4.3.

Les bandes (data/bands.csv) forment un problème multi-produits :
- basse fréquence (700 MHz) : longue portée, faible efficacité, chère ;
- haute fréquence (3500 MHz) : courte portée, forte efficacité, bon marché.
"""
import gurobipy as gp
from gurobipy import GRB

DEFAULT_PARAMS = {
    "delta": [0.003, 0.004, 0.005],  # demande par habitant (Mbps) pour chaque période
    "eta_edge": 0.3,                 # efficacité au bord de la portée d'une bande, en fraction de eta_max
    "penalty": 1e5,                  # M : pénalité par Mbps non servi
    "max_unserved_share": 1.0,       # gamma : part max. de demande non servie par zone (1 = pas de contrainte)
    "fairness_weight": 0.0,          # F : pénalité sur la pire part non servie phi_t (0 = désactivé)
}


def efficiency(dist_km: float, reach_km: float, eta_max: float, eta_edge: float) -> float:
    """eta_kzb : décroît linéairement de eta_max (d = 0) à eta_edge * eta_max (d = portée)."""
    return eta_max * (1 - (1 - eta_edge) * dist_km / reach_km)


def solve(params: dict, data: dict, m1: dict) -> dict:
    """data : {"sites", "zones", "bands", "dist"} et, en option, "spectrum" (largeur de chaque
    bande par période) ; m1 : résultat de m1_placement.solve."""
    p_ = {**DEFAULT_PARAMS, **params}
    if "open_sites" not in m1:
        return {"status": "NO_INPUT", "params": p_}

    sites, zones, bands, dist = data["sites"], data["zones"], data["bands"], data["dist"]
    T = m1["periods"]
    a = m1["coverage"]
    R = m1["params"]["radius_km"]
    pop = zones["population"]
    B = list(bands.index)

    if bands["portee_rel"].max() < 1.0:
        raise ValueError("au moins une bande doit avoir portee_rel = 1, sinon des zones couvertes par M1 "
                         "ne peuvent être servies par aucune bande")

    delta = p_["delta"]
    if len(delta) != len(T):
        raise ValueError(f"delta doit avoir {len(T)} valeurs (une par période), reçu {len(delta)}")
    delta = dict(zip(T, delta))

    reach = {b: bands.at[b, "portee_rel"] * R for b in B}                       # portée de la bande (km)
    price = {(k, b): sites.at[k, "prix_mhz"] * bands.at[b, "coef_prix"]          # pi_kb
             for k in sites.index for b in B}
    # W_bt : largeur par période si data["spectrum"] est fourni, sinon largeur_totale constante
    W = {(b, t): bands.at[b, "largeur_totale"] for b in B for t in T}
    spectrum = data.get("spectrum")
    if spectrum is not None:
        for row in spectrum.itertuples(index=False):
            if (row.bande, row.period) in W:
                W[row.bande, row.period] = row.largeur_totale
    w_max = bands["largeur_max_site"]

    # Ensembles issus de M1 : K_t (sites ouverts), Z_t (zones couvertes)
    K_t, Z_t = m1["open_sites"], m1["covered_zones"]
    KBT = [(k, b, t) for t in T for k in K_t[t] for b in B]
    ZT = [(z, t) for t in T for z in Z_t[t]]
    # Arc (k, z, b, t) : le site k ouvert peut servir la zone z couverte sur la bande b
    arcs = [(k, z, b, t) for t in T for k in K_t[t] for z in Z_t[t] for b in B
            if a[k, z] and dist.at[k, z] <= reach[b]]
    eta = {(k, z, b): efficiency(dist.at[k, z], reach[b], bands.at[b, "eta_max"], p_["eta_edge"])
           for (k, z, b, _) in arcs}
    demand = {(z, t): pop[z] * delta[t] for (z, t) in ZT}

    m = gp.Model("m2_spectrum")
    m.Params.OutputFlag = 0

    w = m.addVars(KBT, lb=0, name="w")     # bande b allouée au site k (MHz)
    x = m.addVars(arcs, lb=0, name="x")    # trafic site -> zone sur la bande b (Mbps)
    s = m.addVars(ZT, lb=0, name="s")      # demande non servie (Mbps)
    phi = m.addVars(T, lb=0, ub=1, name="phi")  # pire part de demande non servie à la période t

    spectrum_cost = gp.quicksum(price[k, b] * w[k, b, t] for (k, b, t) in KBT)
    unserved = gp.quicksum(s[z, t] for (z, t) in ZT)
    m.setObjective(spectrum_cost + p_["penalty"] * unserved + p_["fairness_weight"] * phi.sum(),
                   GRB.MINIMIZE)

    m.addConstrs((x.sum("*", z, "*", t) + s[z, t] == demand[z, t] for (z, t) in ZT), name="demand")
    zones_of = {kbt: [] for kbt in KBT}          # zones servables par (k, b, t)
    for (k, z, b, t) in arcs:
        zones_of[k, b, t].append(z)
    m.addConstrs((gp.quicksum(x[k, z, b, t] / eta[k, z, b] for z in zones_of[k, b, t]) <= w[k, b, t]
                  for (k, b, t) in KBT), name="band")
    m.addConstrs((w[k, b, t] <= w_max[b] for (k, b, t) in KBT), name="site_max")
    total = m.addConstrs((w.sum("*", b, t) <= W[b, t] for b in B for t in T), name="total_spectrum")
    # Équité : phi_t >= part non servie de chaque zone (min-max linéarisé)
    m.addConstrs((s[z, t] <= phi[t] * demand[z, t] for (z, t) in ZT), name="fairness")
    # Service minimum garanti : chaque zone reçoit au moins (1 - gamma) de sa demande
    if p_["max_unserved_share"] < 1.0:
        m.addConstrs((s[z, t] <= p_["max_unserved_share"] * demand[z, t] for (z, t) in ZT),
                     name="min_service")

    m.optimize()
    if m.Status != GRB.OPTIMAL:
        status = "INFEASIBLE" if m.Status in (GRB.INFEASIBLE, GRB.INF_OR_UNBD) else str(m.Status)
        return {"status": status, "params": p_}

    load = {(k, t): 0.0 for t in T for k in K_t[t]}
    for (k, _, _, t), v in x.items():
        load[k, t] += v.X
    return {
        "status": "OPTIMAL",
        "params": p_,
        "periods": T,
        "bands": B,
        "cost": m.ObjVal,
        "spectrum_cost": spectrum_cost.getValue(),
        "band": {kbt: w[kbt].X for kbt in KBT},                    # w_kbt (MHz)
        "load": load,                                               # L_kt (Mbps) -> M3
        "flows": {arc: x[arc].X for arc in arcs if x[arc].X > 1e-6},
        "demand": demand,
        "unserved": {zt: s[zt].X for zt in ZT if s[zt].X > 1e-6},
        "total_demand": {t: sum(demand[z, t] for z in Z_t[t]) for t in T},
        "total_unserved": {t: sum(s[z, t].X for z in Z_t[t]) for t in T},
        "worst_unserved_share": {t: max((s[z, t].X / demand[z, t] for z in Z_t[t]), default=0.0)
                                 for t in T},
        "spectrum_available": W,
        "spectrum_used": {(b, t): sum(w[k, b, t].X for k in K_t[t]) for b in B for t in T},
        # Prix fantôme : baisse du coût pour 1 MHz de plus dans la bande b (Pi <= 0 pour un min avec <=)
        "mhz_shadow_price": {(b, t): max(0.0, -total[b, t].Pi) for b in B for t in T},
    }
