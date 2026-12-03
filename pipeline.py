"""Enchaînement des modules M1 -> M2 -> M3 -> M4.

C'est le seul endroit qui adapte les sorties d'un module aux entrées du suivant :
les signatures des modules restent celles de leurs auteurs.

    data, params = load_data()
    res = run(params, data)          # {"m1": ..., "m2": ..., "m3": ..., "m4": ...}

Chaque résultat reçoit une clé "_fp" (empreinte des paramètres et des données
utilisés) pour que l'interface signale les résultats obsolètes.
"""
import copy
import hashlib
import json
from pathlib import Path

import pandas as pd

import loader
from modules import m1_placement, m2_spectrum, m3_backhaul, m4_rerouting

DATA_DIR = loader.DATA_DIR          # = Path(__file__).parent / "data" (indépendant du dossier courant)
STAGES = ("m1", "m2", "m3", "m4")
UPSTREAM = {"m1": ("m1",), "m2": ("m1", "m2"), "m3": ("m1", "m2", "m3"), "m4": ("m1", "m2", "m3", "m4")}


# --------------------------------------------------------------------------------------
# Données
# --------------------------------------------------------------------------------------
def load_data(sample: bool = True, sources: dict | None = None, params_src=None) -> tuple[dict, dict]:
    """Charge les données (exemple du dossier data/ ou fichiers fournis) et les paramètres."""
    if params_src is None and sample and loader.SAMPLE_FILES["params"].exists():
        params_src = loader.SAMPLE_FILES["params"]
    params = loader.load_params(params_src)
    data, _ = loader.load_all(sources, sample=sample, network=params.get("network"))
    return data, params


# --------------------------------------------------------------------------------------
# Statuts
# --------------------------------------------------------------------------------------
_OK = {"ok", "optimal"}


def is_ok(res) -> bool:
    """Vrai si le résultat d'une étape contient une solution exploitable.

    Normalise les vocabulaires : M1 ok/no_solution, M2 OPTIMAL/INFEASIBLE/NO_INPUT,
    M3 ok/infaisable, M4 optimal/time_limit/infeasible (time_limit avec solution = ok).
    """
    if not isinstance(res, dict):
        return False
    if "apres" in res and "avant" in res:              # résultat de solve_with_failure
        return is_ok(res.get("apres"))
    status = str(res.get("status", "")).lower()
    if status in _OK:
        return True
    if status == "time_limit":
        return res.get("objective") is not None or "profit" in res
    return False


# --------------------------------------------------------------------------------------
# Empreintes (résultats obsolètes)
# --------------------------------------------------------------------------------------
def _hash_obj(obj) -> str:
    h = hashlib.sha1()
    if isinstance(obj, (pd.DataFrame, pd.Series)):
        cols = list(obj.columns) if isinstance(obj, pd.DataFrame) else [obj.name]
        h.update(str(cols).encode())
        h.update(pd.util.hash_pandas_object(obj, index=True).to_numpy().tobytes())
    else:
        h.update(json.dumps(obj, sort_keys=True, default=str).encode())
    return h.hexdigest()


def data_fingerprint(data: dict) -> str:
    keys = ("sites", "zones", "budget", "bands", "spectrum", "links", "network")
    return _hash_obj({k: (_hash_obj(data[k]) if data.get(k) is not None else None) for k in keys})


def fingerprint(data: dict, params: dict, stage: str, extra=None) -> str:
    """Empreinte des données et des paramètres dont dépend une étape (amont compris)."""
    sub = {s: params.get(s) for s in UPSTREAM[stage]}
    return _hash_obj({"data": data_fingerprint(data), "params": sub, "extra": extra})


def is_stale(res, data: dict, params: dict, stage: str, extra=None) -> bool:
    return isinstance(res, dict) and "_fp" in res and res["_fp"] != fingerprint(data, params, stage, extra)


# --------------------------------------------------------------------------------------
# Étapes
# --------------------------------------------------------------------------------------
def _p(params: dict, section: str) -> dict:
    return copy.deepcopy((params or {}).get(section) or {})


def run_m1(data: dict, params: dict) -> dict:
    loader.check_m1(data)
    p1 = {**m1_placement.DEFAULT_PARAMS, **_p(params, "m1")}
    r1 = m1_placement.solve(data["sites"], data["zones"], data["budget"], p1)
    r1["_fp"] = fingerprint(data, params, "m1")
    return r1


def run_m2(data: dict, params: dict, r1: dict) -> dict:
    if not is_ok(r1):
        raise ValueError("M2 : résolvez d'abord M1 avec succès.")
    p2 = {**m2_spectrum.DEFAULT_PARAMS, **_p(params, "m2")}
    loader.check_m2(data, len(r1["periods"]), p2["delta"])
    r2 = m2_spectrum.solve(p2, data, r1)
    r2["_fp"] = fingerprint(data, params, "m2")
    return r2


def run_m3(data: dict, params: dict, r1: dict, r2: dict) -> dict:
    if not (is_ok(r1) and is_ok(r2)):
        raise ValueError("M3 : résolvez d'abord M1 et M2 avec succès.")
    p3 = {**m3_backhaul.DEFAULT_PARAMS, **_p(params, "m3"), "periods": r1["periods"]}
    loader.check_links(data, p3["core"], "M3")
    data3 = {"links": data["links"], "loads": r2["load"], "open_sites": r1["open_sites"]}
    r3 = m3_backhaul.solve(p3, data3)
    r3["periods"] = r1["periods"]
    r3["_fp"] = fingerprint(data, params, "m3")
    return r3


def m4_inputs(data: dict, r1: dict, r2: dict, r3: dict, period=None) -> dict:
    """Adaptateur M2/M3 -> M4 pour une période (dernière par défaut)."""
    period = r1["periods"][-1] if period is None else period
    loads = {k: float(L) for (k, t), L in r2["load"].items() if t == period}
    upgrades = {m4_rerouting._key(i, j): 1 for (i, j) in r3.get("liens_ameliores", [])}
    utilization = {}
    liens = r3.get("liens")
    if isinstance(liens, pd.DataFrame) and not liens.empty:
        for row in liens[liens["periode"] == period].itertuples(index=False):
            key = m4_rerouting._key(row.origine, row.destination)
            utilization[key] = max(utilization.get(key, 0.0), float(row.utilisation))
    return {"links": data["links"], "loads": loads, "upgrades": upgrades, "utilization": utilization}


def run_m4(data: dict, params: dict, r1: dict, r2: dict, r3: dict, period=None) -> dict:
    if not (is_ok(r1) and is_ok(r2) and is_ok(r3)):
        raise ValueError("M4 : résolvez d'abord M1, M2 et M3 avec succès.")
    period = r1["periods"][-1] if period is None else period
    if period not in r1["periods"]:
        raise ValueError(f"M4 : période {period} inconnue (périodes : {r1['periods']}).")
    core = _p(params, "m3").get("core", m3_backhaul.DEFAULT_PARAMS["core"])
    p4 = {**m4_rerouting.DEFAULT_PARAMS, **_p(params, "m4"), "core": core}
    loader.check_links(data, core, "M4")
    r4 = m4_rerouting.solve_with_failure(p4, m4_inputs(data, r1, r2, r3, period))
    main = r4.get("apres") or r4.get("avant") or {}
    r4.update({"status": main.get("status"), "period": period, "params": p4,
               "_fp": fingerprint(data, params, "m4", extra=period)})
    return r4


RUNNERS = {"m1": run_m1, "m2": run_m2, "m3": run_m3, "m4": run_m4}


def run(params: dict | None = None, data: dict | None = None, stages=STAGES, progress=None,
        period=None) -> dict:
    """Lance la chaîne ; s'arrête à la première étape en échec (étapes suivantes = None).

    Une erreur de validation ou de Gurobi est notée {"status": "erreur", "message": ...}
    au lieu d'être propagée, pour que les scénarios continuent.
    progress : rappel optionnel progress(index, total, étape).
    """
    if data is None:
        data, base = load_data()
        params = loader.merge_params(base, params)
    params = params if params is not None else loader.merge_params()
    res = {s: None for s in STAGES}
    for i, stage in enumerate(stages):
        if progress:
            progress(i, len(stages), stage)
        args = [res[s] for s in STAGES[:STAGES.index(stage)]]
        try:
            if stage == "m4":
                res[stage] = run_m4(data, params, *args, period=period)
            else:
                res[stage] = RUNNERS[stage](data, params, *args)
        except Exception as e:  # ValueError (validation) ou GurobiError (licence, modèle)
            res[stage] = {"status": "erreur", "message": str(e)}
        if not is_ok(res[stage]):
            break
    if progress:
        progress(len(stages), len(stages), "fin")
    return res


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")   # accents corrects dans la console Windows
    data, params = load_data()
    res = run(params, data)
    r1, r2, r3, r4 = (res[s] for s in STAGES)
    print(f"M1 [{r1['status']}] profit = {r1.get('profit', float('nan')):,.0f}")
    for t in r1.get("periods", []):
        print(f"  t={t}: construits {r1['built'][t]}, ouverts {r1['open_sites'][t]}, "
              f"couverture {r1['coverage_rate'][t]:.1%}")
    if r2:
        print(f"M2 [{r2['status']}] coût spectre = {r2.get('spectrum_cost', float('nan')):,.0f}")
    if r3:
        print(f"M3 [{r3['status']}] coût total = {r3.get('cout_total', float('nan')):,.0f}, "
              f"liens améliorés {r3.get('liens_ameliores')}")
    if r4:
        print(f"M4 [{r4['status']}] KPI = {(r4.get('apres') or {}).get('kpi')}")
