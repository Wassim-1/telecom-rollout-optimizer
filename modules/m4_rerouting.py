"""Module 4 : Reroutage après panne (PLNE).

Quand un lien ou un site du backhaul tombe en panne, chaque site ouvert doit
retrouver UN chemin (non fractionnable) jusqu'au nœud cœur sur le réseau
restant, sans dépasser la capacité des liens survivants. Si aucun chemin
réalisable n'existe, le trafic du site est délesté (perdu) avec une pénalité
pondérée par la priorité du site.

Toutes les variables sont binaires -> PLNE.

Le plus court chemin de l'énoncé (une source s, le cœur t, w_ij binaire) est
le cas particulier : un seul site, charge 1, capacités infinies
(voir `shortest_path`).

Interface : fonction pure `solve(params, data) -> results`, aucune E/S fichier.
"""

from __future__ import annotations

import gurobipy as gp
import pandas as pd
from gurobipy import GRB

LINK_COLUMNS = [
    "origine",
    "destination",
    "capacite",
    "capacite_amelioration",
    "cout_unitaire",
    "cout_amelioration",
]

DEFAULT_PARAMS = {
    "core": "CORE",            # nœud cœur (destination de tout le trafic)
    "failed_links": [],        # liste de paires (i, j) en panne (non orientées)
    "failed_nodes": [],        # liste de sites en panne
    "penalty": 1e6,            # M : pénalité par Mbps délesté
    "beta": 1.0,               # sensibilité du coût à l'utilisation M3
    "max_hops": None,          # H : nb max de sauts par chemin (latence), None = libre
    "critical_threshold": 0.8, # seuil d'utilisation M3 au-delà duquel un lien est critique
    "critical_priority": 2.0,  # priorité des sites qui utilisaient un lien critique
    "time_limit": 20,
    "verbose": False,
}


def _key(i, j):
    """Clé non orientée d'un lien."""
    return tuple(sorted((str(i), str(j))))


def _prepare(params: dict, data: dict):
    p = {**DEFAULT_PARAMS, **(params or {})}
    links = data["links"].copy()
    missing = set(LINK_COLUMNS) - set(links.columns)
    if missing:
        raise ValueError(f"links : colonnes manquantes {sorted(missing)}")
    links["origine"] = links["origine"].astype(str)
    links["destination"] = links["destination"].astype(str)

    loads = {str(k): float(v) for k, v in dict(data["loads"]).items() if float(v) > 0}
    upgrades = {_key(*e): int(round(v)) for e, v in (data.get("upgrades") or {}).items()}
    util = {_key(*e): float(v) for e, v in (data.get("utilization") or {}).items()}

    failed_links = {_key(*e) for e in p["failed_links"]}
    failed_nodes = {str(n) for n in p["failed_nodes"]}
    core = str(p["core"])
    if core in failed_nodes:
        raise ValueError("Le nœud cœur ne peut pas être en panne dans ce modèle.")

    # Liens : capacité effective (C + ΔC·u de M3), coût dépendant de la charge M3
    edges = {}
    for r in links.itertuples(index=False):
        e = _key(r.origine, r.destination)
        cap = float(r.capacite) + float(r.capacite_amelioration) * upgrades.get(e, 0)
        cost = float(r.cout_unitaire) * (1.0 + p["beta"] * util.get(e, 0.0))
        down = e in failed_links or e[0] in failed_nodes or e[1] in failed_nodes
        edges[e] = {"cap": cap, "cost": cost, "down": down, "util_m3": util.get(e, 0.0)}

    # Priorité : un site qui passait par un lien critique (M3) est protégé en premier
    crit_edges = {e for e, v in util.items() if v >= p["critical_threshold"]}
    m3_paths = data.get("baseline_paths") or {}
    priority = {}
    for k in loads:
        used = {_key(*a) for a in m3_paths.get(k, [])}
        priority[k] = p["critical_priority"] if used & crit_edges else 1.0
    priority.update({str(k): float(v) for k, v in (data.get("priority") or {}).items()})

    return p, core, loads, edges, failed_nodes, priority


def solve(params: dict, data: dict) -> dict:
    """Résout le reroutage.

    data :
        links          DataFrame (origine, destination, capacite, capacite_amelioration,
                       cout_unitaire, cout_amelioration)
        loads          {site: charge en Mbps}  (L_kt de M2 pour la période étudiée)
        upgrades       {(i, j): 0/1}            (u_ij de M3, optionnel)
        utilization    {(i, j): taux}           (x/(C+ΔC u) de M3, optionnel)
        baseline_paths {site: [(i, j), ...]}    (chemins avant panne, optionnel)
        priority       {site: poids}            (surcharge manuelle, optionnel)
    """
    p, core, loads, edges, failed_nodes, prio = _prepare(params, data)

    nodes = sorted({n for e in edges for n in e} | set(loads) | {core})
    K = sorted(k for k in loads if k != core)
    K_alive = [k for k in K if k not in failed_nodes]
    # arcs orientés des liens survivants
    A = [(i, j) for (a, b), v in edges.items() if not v["down"] for (i, j) in ((a, b), (b, a))]
    out_arcs = {n: [a for a in A if a[0] == n] for n in nodes}
    in_arcs = {n: [a for a in A if a[1] == n] for n in nodes}

    m = gp.Model("m4_rerouting")
    m.Params.OutputFlag = 1 if p["verbose"] else 0
    m.Params.TimeLimit = p["time_limit"]

    # w[i,j,k] = 1 si l'arc (i,j) est sur le chemin du site k
    w = m.addVars([(i, j, k) for (i, j) in A for k in K_alive], vtype=GRB.BINARY, name="w")
    # d[k] = 1 si le trafic du site k est délesté
    d = m.addVars(K_alive, vtype=GRB.BINARY, name="d")

    eps = 1e-3  # coût par saut : évite les cycles inutiles quand un coût est nul
    m.setObjective(
        gp.quicksum((loads[k] * edges[_key(i, j)]["cost"] + eps) * w[i, j, k]
                    for (i, j) in A for k in K_alive)
        + gp.quicksum(p["penalty"] * prio[k] * loads[k] * d[k] for k in K_alive),
        GRB.MINIMIZE,
    )

    # Conservation du flot : un chemin k -> cœur, ou délestage
    for k in K_alive:
        for n in nodes:
            rhs = (1 - d[k]) if n == k else (-(1 - d[k]) if n == core else 0)
            m.addConstr(
                gp.quicksum(w[i, j, k] for (i, j) in out_arcs[n])
                - gp.quicksum(w[i, j, k] for (i, j) in in_arcs[n]) == rhs,
                name=f"flow[{n},{k}]",
            )
        # un site au plus une fois dans le chemin (chemin élémentaire)
        for n in nodes:
            m.addConstr(gp.quicksum(w[i, j, k] for (i, j) in in_arcs[n]) <= 1, name=f"elem[{n},{k}]")

    # Capacité des liens survivants (lien non orienté : les deux sens partagent C)
    for e, v in edges.items():
        if v["down"]:
            continue
        a, b = e
        m.addConstr(
            gp.quicksum(loads[k] * (w[a, b, k] + w[b, a, k]) for k in K_alive) <= v["cap"],
            name=f"cap[{a}-{b}]",
        )

    # Latence : nombre de sauts limité
    if p["max_hops"]:
        for k in K_alive:
            m.addConstr(gp.quicksum(w[i, j, k] for (i, j) in A) <= p["max_hops"], name=f"hops[{k}]")

    m.optimize()

    status = {GRB.OPTIMAL: "optimal", GRB.TIME_LIMIT: "time_limit",
              GRB.INFEASIBLE: "infeasible"}.get(m.Status, str(m.Status))
    if m.SolCount == 0:
        return {"status": status, "objective": None}

    # --- extraction ---
    paths, rows = {}, []
    for k in K:
        if k in failed_nodes:
            rows.append({"site": k, "charge_mbps": loads[k], "statut": "site en panne",
                         "chemin": "", "sauts": 0, "cout": 0.0, "priorite": prio[k]})
            continue
        if d[k].X > 0.5:
            paths[k] = []
            rows.append({"site": k, "charge_mbps": loads[k], "statut": "délesté",
                         "chemin": "", "sauts": 0, "cout": 0.0, "priorite": prio[k]})
            continue
        succ = {i: j for (i, j) in A if w[i, j, k].X > 0.5}
        seq, n = [k], k
        while n != core and n in succ and len(seq) <= len(nodes):
            n = succ[n]
            seq.append(n)
        arcs = list(zip(seq[:-1], seq[1:]))
        paths[k] = arcs
        rows.append({"site": k, "charge_mbps": loads[k], "statut": "routé",
                     "chemin": " → ".join(seq), "sauts": len(arcs),
                     "cout": sum(loads[k] * edges[_key(*a)]["cost"] for a in arcs),
                     "priorite": prio[k]})

    link_rows = []
    for (a, b), v in edges.items():
        flow = sum(loads[k] for k, arcs in paths.items() for x in arcs if _key(*x) == (a, b))
        link_rows.append({"lien": f"{a}-{b}", "en_panne": v["down"], "capacite": v["cap"],
                          "charge_mbps": flow,
                          "utilisation": (flow / v["cap"]) if v["cap"] and not v["down"] else 0.0,
                          "utilisation_m3": v["util_m3"]})

    sites_df = pd.DataFrame(rows)
    lost = float(sites_df.loc[sites_df["statut"] != "routé", "charge_mbps"].sum())
    total = float(sites_df["charge_mbps"].sum())
    return {
        "status": status,
        "objective": m.ObjVal,
        "mip_gap": float(m.MIPGap) if m.IsMIP else 0.0,
        "paths": paths,
        "sites": sites_df,
        "links": pd.DataFrame(link_rows),
        "kpi": {
            "trafic_total_mbps": total,
            "trafic_perdu_mbps": lost,
            "taux_service": (1 - lost / total) if total else 1.0,
            "cout_routage": float(sites_df["cout"].sum()),
            "sites_deles": int((sites_df["statut"] == "délesté").sum()),
            "utilisation_max": float(pd.DataFrame(link_rows)["utilisation"].max()),
        },
    }


def compare(before: dict, after: dict) -> pd.DataFrame:
    """Sites dont le chemin change entre le réseau sain et le réseau en panne."""
    b = before["sites"].set_index("site")[["statut", "chemin", "cout"]]
    a = after["sites"].set_index("site")[["statut", "chemin", "cout"]]
    df = b.join(a, lsuffix="_avant", rsuffix="_apres")
    df["impacte"] = (df["chemin_avant"] != df["chemin_apres"]) | (df["statut_avant"] != df["statut_apres"])
    df["surcout"] = df["cout_apres"] - df["cout_avant"]
    return df.reset_index()


def solve_with_failure(params: dict, data: dict) -> dict:
    """Résout le réseau sain puis le réseau en panne, et compare."""
    healthy = solve({**params, "failed_links": [], "failed_nodes": []}, data)
    if healthy.get("objective") is None:
        return {"avant": healthy, "apres": None, "comparaison": None}
    data2 = {**data, "baseline_paths": data.get("baseline_paths") or healthy["paths"]}
    failed = solve(params, data2)
    comp = compare(healthy, failed) if failed.get("objective") is not None else None
    return {"avant": healthy, "apres": failed, "comparaison": comp}


def shortest_path(links: pd.DataFrame, source, target="CORE", failed_links=()) -> dict:
    """Plus court chemin PLNE de l'énoncé : source -> target, arcs en panne interdits."""
    res = solve(
        {"core": target, "failed_links": list(failed_links), "penalty": 1e9},
        {"links": links.assign(capacite=1e12, capacite_amelioration=0), "loads": {source: 1.0}},
    )
    return {"status": res["status"], "chemin": res["paths"].get(str(source), []),
            "cout": res["kpi"]["cout_routage"] if res.get("kpi") else None}
