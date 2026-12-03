"""Analyse de scénarios : surcharges de données/paramètres, comparaison de KPI, sensibilité.

Un scénario est un dictionnaire (voir data/scenarios.json) dont toutes les clés sont optionnelles :
- "description"  : texte libre
- "m1", "m2"     : surcharges de paramètres de chaque module
- "delta_factor" : multiplie la demande par habitant delta_t de M2
- "multiply"     : {"table.colonne": facteur} sur sites, zones, bands, spectrum ; "budget": facteur
- "remove_sites" : sites retirés des candidats (panne, refus de permis)
- "drop_bands"   : bandes de fréquences non disponibles

Chaque scénario s'applique à une copie des données de base puis relance toute la chaîne.
"""
import copy
import json
from pathlib import Path

import pandas as pd

import pipeline
from modules import m2_spectrum
from modules.geo import distance_matrix

SCENARIOS_FILE = pipeline.DATA_DIR / "scenarios.json"


def load_scenarios(path: Path = SCENARIOS_FILE) -> dict:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def apply_scenario(data: dict, scenario: dict) -> tuple[dict, dict]:
    """Renvoie (données modifiées, paramètres {"m1": ..., "m2": ...}) sans toucher à data."""
    d = {k: (v.copy() if hasattr(v, "copy") else v) for k, v in data.items()}

    for key, factor in scenario.get("multiply", {}).items():
        if key == "budget":
            d["budget"] = d["budget"] * factor
            continue
        table, col = key.split(".")
        if d.get(table) is not None:
            d[table][col] = d[table][col] * factor

    if scenario.get("remove_sites"):
        d["sites"] = d["sites"].drop(index=scenario["remove_sites"])
        d["dist"] = distance_matrix(d["sites"], d["zones"])

    if scenario.get("drop_bands"):
        d["bands"] = d["bands"].drop(index=scenario["drop_bands"])
        if d.get("spectrum") is not None:
            d["spectrum"] = d["spectrum"][~d["spectrum"]["bande"].isin(scenario["drop_bands"])]

    params = {"m1": dict(scenario.get("m1", {})), "m2": dict(scenario.get("m2", {}))}
    if "delta_factor" in scenario:
        base_delta = params["m2"].get("delta", m2_spectrum.DEFAULT_PARAMS["delta"])
        params["m2"]["delta"] = [v * scenario["delta_factor"] for v in base_delta]
    return d, params


def kpis(res: dict, data: dict) -> dict:
    """Indicateurs d'un scénario (une ligne du tableau comparatif)."""
    r1, r2 = res["m1"], res["m2"]
    row = {"statut_M1": r1["status"], "statut_M2": r2["status"]}
    if "profit" in r1:
        T = r1["periods"]
        row.update({
            "profit_M1": r1["profit"],
            "couverture_finale": r1["coverage_rate"][T[-1]],
            "sites_construits": " / ".join(",".join(r1["built"][t]) or "-" for t in T),
        })
    if r2["status"] == "OPTIMAL":
        T = r2["periods"]
        demand = sum(r2["total_demand"].values())
        unserved = sum(r2["total_unserved"].values())
        row.update({
            "cout_spectre_M2": r2["spectrum_cost"],
            "demande_totale_mbps": demand,
            "non_servi_mbps": unserved,
            "part_servie": 1 - unserved / demand if demand else 1.0,
            "pire_zone_non_servie": max(r2["worst_unserved_share"].values()),
            "prix_fantome_max": max(r2["mhz_shadow_price"].values()),
            "bande_la_plus_chere": max(r2["mhz_shadow_price"], key=r2["mhz_shadow_price"].get)[0]
            if max(r2["mhz_shadow_price"].values()) > 0 else "-",
        })
    return row


def run_scenarios(scenarios: dict | None = None, data: dict | None = None) -> tuple[pd.DataFrame, dict]:
    """Lance chaque scénario ; renvoie (tableau comparatif, résultats complets par scénario)."""
    scenarios = scenarios if scenarios is not None else load_scenarios()
    base = data if data is not None else pipeline.load_data()
    rows, results = [], {}
    for name, sc in scenarios.items():
        d, params = apply_scenario(base, sc)
        res = pipeline.run(params, d)
        results[name] = {"result": res, "data": d, "params": params}
        rows.append({"scenario": name, "description": sc.get("description", ""), **kpis(res, d)})
    return pd.DataFrame(rows).set_index("scenario"), results


def spectrum_sensitivity(factors=None, data: dict | None = None, scenario: dict | None = None) -> pd.DataFrame:
    """Fait varier la largeur de toutes les bandes (facteur sur W_bt) et relève, pour la dernière
    période, le trafic non servi et le prix fantôme de chaque bande.

    M1 ne dépend pas du spectre : il est résolu une seule fois, seul M2 est relancé.
    """
    from modules import m1_placement

    factors = factors if factors is not None else [0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.3, 1.5]
    base = data if data is not None else pipeline.load_data()
    d0, params = apply_scenario(base, scenario or {})
    r1 = m1_placement.solve(params["m1"], d0)
    rows = []
    for f in factors:
        d, _ = apply_scenario(d0, {"multiply": {"bands.largeur_totale": f, "spectrum.largeur_totale": f}})
        r2 = m2_spectrum.solve(params["m2"], d, r1)
        if r2["status"] != "OPTIMAL":
            rows.append({"facteur_spectre": f, "statut": r2["status"]})
            continue
        t = r2["periods"][-1]
        row = {"facteur_spectre": f, "statut": "OPTIMAL",
               "spectre_total_mhz": sum(r2["spectrum_available"][b, t] for b in r2["bands"]),
               "non_servi_mbps": r2["total_unserved"][t],
               "part_servie": 1 - r2["total_unserved"][t] / r2["total_demand"][t],
               "cout_spectre": r2["spectrum_cost"]}
        for b in r2["bands"]:
            row[f"prix_fantome_{b}"] = r2["mhz_shadow_price"][b, t]
        rows.append(row)
    return pd.DataFrame(rows)


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    pd.set_option("display.width", 250, "display.max_columns", 30)

    table, _ = run_scenarios()
    sens = spectrum_sensitivity(scenario={"delta_factor": 1.0})
    sens_surge = spectrum_sensitivity(scenario={"delta_factor": 1.3})

    print("=== Comparaison des scénarios ===")
    print(table.drop(columns="description").round(3).to_string())
    print("\n=== Sensibilité au spectre (période finale, demande de base) ===")
    print(sens.round(2).to_string(index=False))
    print("\n=== Sensibilité au spectre (période finale, demande +30 %) ===")
    print(sens_surge.round(2).to_string(index=False))

    out = Path(__file__).parent / "results"
    out.mkdir(exist_ok=True)
    with pd.ExcelWriter(out / "scenarios.xlsx", engine="openpyxl") as xl:
        table.to_excel(xl, sheet_name="comparaison")
        sens.to_excel(xl, sheet_name="sensibilite_spectre", index=False)
        sens_surge.to_excel(xl, sheet_name="sensibilite_spectre_+30%", index=False)
    print(f"\nRésultats écrits dans {out / 'scenarios.xlsx'}")
