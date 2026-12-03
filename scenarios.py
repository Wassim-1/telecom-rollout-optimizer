"""Analyse de scénarios : surcharges de données/paramètres, comparaison de KPI, sensibilité.

Un scénario est un dictionnaire (voir data/scenarios.json) dont toutes les clés sont optionnelles :
- "description"  : texte libre
- "m1" ... "m4"  : surcharges de paramètres de chaque module (valeurs absolues)
- "scale"        : {"m1.rho": 0.67} multiplie un paramètre de base (scénarios relatifs à la base)
- "delta_factor" : multiplie la demande par habitant delta_t de M2
- "multiply"     : {"table.colonne": facteur} sur sites, zones, bands, spectrum, links ; "budget": facteur
- "remove_sites" : sites retirés des candidats (panne, refus de permis) ; leurs liens disparaissent aussi
- "drop_bands"   : bandes de fréquences non disponibles

Chaque scénario s'applique à une copie des données de base puis relance toute la chaîne.
"""
import copy
from pathlib import Path

import pandas as pd

import loader
import pipeline
import utils

SCENARIOS_FILE = pipeline.DATA_DIR / "scenarios.json"
M1_TIME_CAP = 10        # limite de temps de M1 (s) pendant les scénarios


def load_scenarios(path=SCENARIOS_FILE) -> dict:
    return loader.load_scenarios(path)


def _copy_data(data: dict) -> dict:
    return {k: (v.copy() if hasattr(v, "copy") else copy.deepcopy(v)) for k, v in data.items()}


def apply_scenario(data: dict, scenario: dict, base_params: dict | None = None) -> tuple[dict, dict]:
    """Renvoie (données modifiées, paramètres complets) sans toucher à data ni base_params."""
    d = _copy_data(data)
    sites_changed = False

    for key, factor in scenario.get("multiply", {}).items():
        if key == "budget":
            d["budget"] = d["budget"] * factor
            continue
        table, col = key.split(".", 1)
        if d.get(table) is not None and col in d[table].columns:
            d[table][col] = d[table][col] * factor
            sites_changed |= table == "sites" and col in ("lat", "lon")

    if scenario.get("remove_sites"):
        gone = [s for s in scenario["remove_sites"] if s in d["sites"].index]
        d["sites"] = d["sites"].drop(index=gone)
        if d.get("links") is not None:
            lk = d["links"]
            d["links"] = lk[~(lk["origine"].isin(gone) | lk["destination"].isin(gone))].reset_index(drop=True)
        sites_changed = True

    if scenario.get("drop_bands") and d.get("bands") is not None:
        d["bands"] = d["bands"].drop(index=[b for b in scenario["drop_bands"] if b in d["bands"].index])
        if d.get("spectrum") is not None:
            d["spectrum"] = d["spectrum"][~d["spectrum"]["bande"].isin(scenario["drop_bands"])]

    if sites_changed and d.get("sites") is not None and d.get("zones") is not None:
        d["dist"] = utils.dist_matrix(d["sites"], d["zones"])

    params = loader.merge_params(base_params)
    for key, factor in scenario.get("scale", {}).items():
        section, name = key.split(".", 1)
        value = params.get(section, {}).get(name)
        if isinstance(value, list):
            params[section][name] = [v * factor for v in value]
        elif value is not None:
            params[section][name] = value * factor
    for section in ("m1", "m2", "m3", "m4", "network"):
        params[section].update(copy.deepcopy(scenario.get(section, {})))
    if "delta_factor" in scenario:
        params["m2"]["delta"] = [v * scenario["delta_factor"] for v in params["m2"]["delta"]]
    return d, params


STATUS_FR = {"no_solution": "sans solution", "INFEASIBLE": "infaisable", "infaisable": "infaisable",
             "infeasible": "infaisable", "NO_INPUT": "sans entrée", "time_limit": "limite de temps",
             "erreur": "erreur"}


def status_fr(r) -> str:
    if r is None:
        return "non lancé"
    if pipeline.is_ok(r):
        return "ok"
    status = r.get("status")
    if status == "no_solution" and r.get("gurobi_status") in (3, 4):
        return "infaisable"
    if "apres" in r and r.get("apres") is None and r.get("avant"):
        status = r["avant"].get("status")
    return STATUS_FR.get(str(status), str(status))


def kpis(res: dict, data: dict | None = None) -> dict:
    """Indicateurs d'un scénario (une ligne du tableau comparatif)."""
    r1, r2, r3, r4 = (res.get(s) for s in pipeline.STAGES)
    row = {}
    for s, r in zip(("M1", "M2", "M3", "M4"), (r1, r2, r3, r4)):
        row[f"statut_{s}"] = status_fr(r)

    if pipeline.is_ok(r1):
        T = r1["periods"]
        row.update({
            "profit_M1": r1["profit"],
            "revenu_M1": r1["revenue"],
            "cout_construction_M1": r1["build_cost_total"],
            "couverture_finale": r1["coverage_rate"][T[-1]],
            "sites_construits": " / ".join(",".join(r1["built"][t]) or "-" for t in T),
        })
    if pipeline.is_ok(r2):
        demand = sum(r2["total_demand"].values())
        unserved = sum(r2["total_unserved"].values())
        shadow = r2["mhz_shadow_price"]
        row.update({
            "cout_spectre_M2": r2["spectrum_cost"],
            "demande_totale_mbps": demand,
            "non_servi_mbps": unserved,
            "part_servie": 1 - unserved / demand if demand else 1.0,
            "pire_zone_non_servie": max(r2["worst_unserved_share"].values()),
            "prix_fantome_max": max(shadow.values()),
            "bande_la_plus_chere": max(shadow, key=shadow.get)[0] if max(shadow.values()) > 0 else "-",
        })
    if pipeline.is_ok(r3):
        crit = r3["liens_critiques"]
        row.update({
            "cout_backhaul_M3": r3["cout_total"],
            "liens_ameliores_M3": len(r3["liens_ameliores"]),
            "trafic_perdu_backhaul_mbps": sum(r3["perte"].values()),
            "liens_critiques_M3": len({(a, b) for a, b in zip(crit["origine"], crit["destination"])}),
        })
    if pipeline.is_ok(r4):
        kpi = r4["apres"]["kpi"]
        comp = r4.get("comparaison")
        row.update({
            "taux_service_M4": kpi["taux_service"],
            "trafic_perdu_panne_mbps": kpi["trafic_perdu_mbps"],
            "sites_impactes_M4": int(comp["impacte"].sum()) if comp is not None else 0,
        })
    return row


def run_scenarios(scenarios: dict | None = None, data: dict | None = None,
                  base_params: dict | None = None, progress=None,
                  m1_time_cap: float = M1_TIME_CAP) -> tuple[pd.DataFrame, dict]:
    """Lance chaque scénario ; renvoie (tableau comparatif, résultats complets par scénario).

    Une étape en échec est notée dans le tableau ; on passe au scénario suivant.
    progress : rappel optionnel progress(index, total, nom).
    """
    scenarios = scenarios if scenarios is not None else load_scenarios()
    if data is None:
        data, json_params = pipeline.load_data()
        base_params = loader.merge_params(json_params, base_params)
    rows, results = [], {}
    names = list(scenarios)
    for i, name in enumerate(names):
        if progress:
            progress(i, len(names), name)
        sc = scenarios[name]
        try:
            d, params = apply_scenario(data, sc, base_params)
            params["m1"]["time_limit"] = min(params["m1"].get("time_limit", 20), m1_time_cap)
            res = pipeline.run(params, d)
        except Exception as e:          # scénario mal formé : on note et on continue
            d, params, res = data, base_params, {s: None for s in pipeline.STAGES}
            res["m1"] = {"status": "erreur", "message": str(e)}
        results[name] = {"result": res, "data": d, "params": params}
        rows.append({"scenario": name, "description": sc.get("description", ""), **kpis(res, d)})
    if progress:
        progress(len(names), len(names), "fin")
    return pd.DataFrame(rows).set_index("scenario"), results


def spectrum_sensitivity(factors=None, data: dict | None = None, scenario: dict | None = None,
                         base_params: dict | None = None) -> pd.DataFrame:
    """Fait varier la largeur de toutes les bandes (facteur sur W_bt) et relève, pour la dernière
    période, le trafic non servi et le prix fantôme de chaque bande.

    M1 ne dépend pas du spectre : il est résolu une seule fois (pipeline.run_m1), seul M2 est relancé.
    """
    factors = factors if factors is not None else [0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.3, 1.5]
    if data is None:
        data, json_params = pipeline.load_data()
        base_params = loader.merge_params(json_params, base_params)
    d0, params = apply_scenario(data, scenario or {}, base_params)
    params["m1"]["time_limit"] = min(params["m1"].get("time_limit", 20), M1_TIME_CAP)
    try:
        r1 = pipeline.run_m1(d0, params)
    except Exception as e:
        return pd.DataFrame([{"facteur_spectre": f, "statut": f"M1 : {e}"} for f in factors])
    if not pipeline.is_ok(r1):
        return pd.DataFrame([{"facteur_spectre": f, "statut": f"M1 {r1['status']}"} for f in factors])
    rows = []
    for f in factors:
        d, _ = apply_scenario(d0, {"multiply": {"bands.largeur_totale": f, "spectrum.largeur_totale": f}})
        try:
            r2 = pipeline.run_m2(d, params, r1)
        except Exception as e:
            rows.append({"facteur_spectre": f, "statut": str(e)})
            continue
        if not pipeline.is_ok(r2):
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
    pd.set_option("display.width", 250, "display.max_columns", 40)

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
