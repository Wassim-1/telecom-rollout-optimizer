import gurobipy as gp
from gurobipy import GRB
import pandas as pd

DEFAULT_PARAMS = {
    "core": "CORE",              # noeud coeur (destination de tout le trafic)
    "penalty": 1e6,              # M : penalite par Mbps perdu
    "critical_threshold": 0.8,   # seuil d'utilisation au-dela duquel un lien est critique
}


def solve(params, data):
    # "periods" reste obligatoire (injecte par pipeline.run_m3)
    params = {**DEFAULT_PARAMS, **params}
    links = data["links"]
    charges = data["loads"]
    sites_ouverts = data.get("open_sites")

    coeur = params["core"]
    periodes = params["periods"]
    M = params.get("penalty", 1e6)
    seuil = params.get("critical_threshold", 0.8)

    # lecture des liens
    arcs = []
    cap, cap_plus, cout, cout_amel = {}, {}, {}, {}
    for _, row in links.iterrows():
        a = (str(row["origine"]), str(row["destination"]))
        arcs.append(a)
        cap[a] = row["capacite"]
        cap_plus[a] = row["capacite_amelioration"]
        cout[a] = row["cout_unitaire"]
        cout_amel[a] = row["cout_amelioration"]

    noeuds = set()
    for i, j in arcs:
        noeuds.add(i)
        noeuds.add(j)
    sites = [n for n in noeuds if n != coeur]

    def ouvert(k, t):
        if sites_ouverts is None:
            return True
        return k in sites_ouverts[t]

    m = gp.Model("backhaul")
    m.Params.OutputFlag = 0

    x = m.addVars(arcs, periodes, lb=0, name="x")
    u = m.addVars(arcs, vtype=GRB.BINARY, name="u")
    e = m.addVars(sites, periodes, lb=0, name="e")

    m.setObjective(
        gp.quicksum(cout[a] * x[a[0], a[1], t] for a in arcs for t in periodes)
        + gp.quicksum(cout_amel[a] * u[a] for a in arcs)
        + M * gp.quicksum(e[k, t] for k in sites for t in periodes),
        GRB.MINIMIZE)

    for t in periodes:
        # conservation du flot
        for k in sites:
            L = charges.get((k, t), 0) if ouvert(k, t) else 0
            sortie = gp.quicksum(x[i, j, t] for (i, j) in arcs if i == k)
            entree = gp.quicksum(x[i, j, t] for (i, j) in arcs if j == k)
            m.addConstr(sortie - entree == L - e[k, t])
            m.addConstr(e[k, t] <= L)

        # capacite des liens
        for (i, j) in arcs:
            m.addConstr(x[i, j, t] <= cap[i, j] + cap_plus[i, j] * u[i, j])
            # pas de trafic si un des sites n'est pas encore construit
            if (i != coeur and not ouvert(i, t)) or (j != coeur and not ouvert(j, t)):
                m.addConstr(x[i, j, t] == 0)

    m.optimize()

    if m.SolCount == 0:
        return {"status": "infaisable"}

    res = []
    for (i, j) in arcs:
        c = cap[i, j] + cap_plus[i, j] * round(u[i, j].X)
        for t in periodes:
            f = x[i, j, t].X
            res.append([i, j, t, f, c, u[i, j].X > 0.5, f / c if c > 0 else 0])

    df = pd.DataFrame(res, columns=["origine", "destination", "periode", "flot",
                                    "capacite", "ameliore", "utilisation"])
    critiques = df[df["utilisation"] >= seuil]

    perte = {}
    for k in sites:
        for t in periodes:
            if e[k, t].X > 1e-6:
                perte[k, t] = e[k, t].X

    return {
        "status": "ok",
        "cout_total": m.ObjVal,
        "gap": m.MIPGap,
        "liens": df,
        "liens_ameliores": [a for a in arcs if u[a].X > 0.5],
        "liens_critiques": critiques,
        "perte": perte,
    }