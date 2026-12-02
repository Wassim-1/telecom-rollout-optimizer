"""Chargement des données et enchaînement des modules (M1 -> M2 pour l'instant)."""
from pathlib import Path

import pandas as pd

from modules import m1_placement, m2_spectrum
from modules.geo import distance_matrix

DATA_DIR = Path(__file__).parent / "data"


def load_data(folder: Path = DATA_DIR) -> dict:
    folder = Path(folder)
    sites = pd.read_csv(folder / "sites.csv").set_index("id")
    zones = pd.read_csv(folder / "zones.csv").set_index("id")
    budget = pd.read_excel(folder / "budget.xlsx").set_index("period")["budget"]
    bands = pd.read_csv(folder / "bands.csv").set_index("id")
    # Optionnel : largeur de chaque bande par période (sinon largeur_totale constante)
    spectrum_file = folder / "spectrum.csv"
    spectrum = pd.read_csv(spectrum_file) if spectrum_file.exists() else None
    return {"sites": sites, "zones": zones, "budget": budget, "bands": bands,
            "spectrum": spectrum, "dist": distance_matrix(sites, zones)}


def run(params: dict | None = None, data: dict | None = None) -> dict:
    """params : {"m1": {...}, "m2": {...}} ; les valeurs absentes prennent les défauts."""
    params = params or {}
    data = data or load_data()
    r1 = m1_placement.solve(params.get("m1", {}), data)
    r2 = m2_spectrum.solve(params.get("m2", {}), data, r1)
    return {"m1": r1, "m2": r2}


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")   # accents corrects dans la console Windows
    res = run()
    r1, r2 = res["m1"], res["m2"]
    print(f"M1 [{r1['status']}] profit = {r1.get('profit', float('nan')):,.0f}")
    for t in r1.get("periods", []):
        print(f"  t={t}: construits {r1['built'][t]}, ouverts {r1['open_sites'][t]}, "
              f"couverture {r1['coverage_rate'][t]:.1%}")
    print(f"\nM2 [{r2['status']}]")
    if r2["status"] == "OPTIMAL":
        print(f"  coût spectre = {r2['spectrum_cost']:,.0f}")
        for t in r2["periods"]:
            loads = {k: round(L, 1) for (k, tt), L in r2["load"].items() if tt == t}
            print(f"  t={t}: demande {r2['total_demand'][t]:.1f} Mbps, "
                  f"non servie {r2['total_unserved'][t]:.1f} "
                  f"(pire zone {r2['worst_unserved_share'][t]:.0%}), charge (Mbps) {loads}")
            for b in r2["bands"]:
                per_site = {k: round(w, 1) for (k, bb, tt), w in r2["band"].items()
                            if bb == b and tt == t and w > 1e-6}
                print(f"        {b}: {r2['spectrum_used'][b, t]:.1f}/{r2['spectrum_available'][b, t]} MHz "
                      f"{per_site}  prix fantôme {r2['mhz_shadow_price'][b, t]:,.0f}")
