"""Démo autonome du Module 4 (reroutage après panne, PLNE).

En attendant que M2 et M3 soient branchés dans pipeline.py, ce script fabrique
leurs sorties de façon simple :
  - charges L_k (M2)      : chaque zone à portée est servie par le site le plus proche,
                            L_k = sum(p_z) * delta   (Mbps)
  - utilisation des liens (M3) : routage en étoile, chaque site envoie sa charge
                            sur son lien direct vers le cœur (u = L_k / C).
Quand M2/M3 existent, il suffit de passer leurs vraies sorties à `m4.solve`.

Usage :
    python m4_plne.py                         # tous les scénarios de data/m4_scenarios.json
    python m4_plne.py --scenario panne_site_S3
    python m4_plne.py --delta 0.012 --upgrade S2-S4
"""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from modules import m4_rerouting as m4

DATA = Path(__file__).parent / "data"
OUT = Path(__file__).parent / "output"


def dist_km(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    h = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 6371 * 2 * np.arcsin(np.sqrt(h))


def stand_in_loads(sites, zones, radius_km, delta):
    """Substitut de M2 : zone -> site le plus proche à portée."""
    loads = {k: 0.0 for k in sites.index}
    for z, zr in zones.iterrows():
        d = {k: dist_km(sr.lat, sr.lon, zr.lat, zr.lon) for k, sr in sites.iterrows()}
        k, dk = min(d.items(), key=lambda kv: kv[1])
        if dk <= radius_km:
            loads[k] += zr.population * delta
    return loads


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", help="nom d'un scénario de m4_scenarios.json (défaut : tous)")
    ap.add_argument("--radius", type=float, default=5.0, help="rayon de couverture R (km)")
    ap.add_argument("--delta", type=float, default=0.01, help="demande par habitant (Mbps)")
    ap.add_argument("--upgrade", action="append", default=[], help="lien amélioré par M3, ex. S2-S4")
    args = ap.parse_args()

    sites = pd.read_csv(DATA / "sites.csv").set_index("id")
    zones = pd.read_csv(DATA / "zones.csv").set_index("id")
    links = pd.read_csv(DATA / "links.csv")
    scenarios = json.loads((DATA / "m4_scenarios.json").read_text(encoding="utf-8"))
    if args.scenario:
        scenarios = {args.scenario: scenarios[args.scenario]}

    loads = stand_in_loads(sites, zones, args.radius, args.delta)
    upgrades = {tuple(u.split("-")): 1 for u in args.upgrade}
    print("Charges (Mbps) :", {k: round(v, 1) for k, v in loads.items()})

    # Substitut de M3 : routage en étoile (site -> cœur en direct)
    direct = links[(links.destination == "CORE") | (links.origine == "CORE")]
    util, base_paths = {}, {}
    for r in direct.itertuples():
        k = r.origine if r.destination == "CORE" else r.destination
        util[(k, "CORE")] = loads.get(k, 0.0) / r.capacite
        base_paths[k] = [(k, "CORE")]

    OUT.mkdir(exist_ok=True)
    kpis = []
    with pd.ExcelWriter(OUT / "m4_results.xlsx") as xw:
        for name, sc in scenarios.items():
            sc = dict(sc)
            ups = {**upgrades, **{tuple(e): 1 for e in sc.pop("upgrades", [])}}
            data = {"links": links, "loads": loads, "upgrades": ups,
                    "utilization": util, "baseline_paths": base_paths}
            res = m4.solve_with_failure(sc, data)
            after = res["apres"]
            print(f"\n=== {name} ===")
            if after is None or after.get("objective") is None:
                print("  aucune solution :", (after or res["avant"])["status"])
                continue
            print(after["sites"].to_string(index=False))
            print(after["links"].round(2).to_string(index=False))
            print("KPI :", {k: round(v, 3) for k, v in after["kpi"].items()})
            impacted = res["comparaison"].query("impacte")["site"].tolist()
            print("Sites impactés par la panne :", impacted or "aucun")
            kpis.append({"scenario": name, "statut": after["status"],
                         **after["kpi"],
                         "sites_impactes": ", ".join(impacted)})
            sheet = name[:25]
            after["sites"].to_excel(xw, sheet_name=f"{sheet}_s", index=False)
            after["links"].to_excel(xw, sheet_name=f"{sheet}_l", index=False)
        pd.DataFrame(kpis).to_excel(xw, sheet_name="kpi", index=False)

    print("\nComparaison des scénarios :")
    print(pd.DataFrame(kpis).round(3).to_string(index=False))
    print(f"\nRésultats exportés : {OUT / 'm4_results.xlsx'}")

    sp = m4.shortest_path(links, "S4", "CORE", failed_links=[("S4", "CORE")])
    print("\nPlus court chemin (énoncé) S4 -> CORE avec S4-CORE en panne :", sp)


if __name__ == "__main__":
    main()
