"""Tables de résultats et export Excel (une feuille par table)."""
import io
import re

import pandas as pd

import pipeline
from modules import m2_spectrum


def _sheet(name: str, used: set) -> str:
    base = re.sub(r"[\[\]:*?/\\]", "_", name)[:31] or "feuille"
    out, i = base, 1
    while out in used:
        suffix = f"_{i}"
        out, i = base[:31 - len(suffix)] + suffix, i + 1
    used.add(out)
    return out


def frames_to_excel(frames: dict, target=None):
    """Écrit {nom: DataFrame} dans un classeur ; renvoie le BytesIO si target est None."""
    buf = target if target is not None else io.BytesIO()
    used = set()
    with pd.ExcelWriter(buf, engine="openpyxl") as xl:
        wrote = False
        for name, df in frames.items():
            if isinstance(df, pd.DataFrame):
                df.to_excel(xl, sheet_name=_sheet(name, used), index=False)
                wrote = True
        if not wrote:
            pd.DataFrame({"info": ["aucun résultat"]}).to_excel(xl, sheet_name="vide", index=False)
    if target is None:
        buf.seek(0)
    return buf


def excel_bytes(frames: dict) -> bytes:
    return frames_to_excel(frames).getvalue()


# --------------------------------------------------------------------------------------
# Tables par module
# --------------------------------------------------------------------------------------
def m1_frames(r1: dict, data: dict) -> dict:
    if not pipeline.is_ok(r1):
        return {}
    sites, zones = data["sites"], data["zones"]
    T = r1["periods"]
    built_at = {s: t for t in T for s in r1["built"][t]}
    schedule = pd.DataFrame({
        "site": list(sites.index),
        "periode_construction": [built_at.get(s) for s in sites.index],
        "cout_construction": [sites.at[s, "prix_construction"] if s in built_at else 0.0 for s in sites.index],
        "cout_exploitation_par_periode": list(sites["prix_operation"]),
    })
    schedule["construit"] = schedule["periode_construction"].notna()
    total = float(zones["population"].sum())
    coverage = pd.DataFrame({
        "periode": T,
        "sites_ouverts": [", ".join(r1["open_sites"][t]) for t in T],
        "zones_couvertes": [", ".join(map(str, r1["covered_zones"][t])) for t in T],
        "population_couverte": [r1["covered_pop"][t] for t in T],
        "taux_couverture": [r1["coverage_rate"][t] for t in T],
        "population_totale": total,
    })
    profit = pd.DataFrame({
        "poste": ["revenus", "cout_construction", "cout_exploitation", "profit"],
        "montant_TND": [r1["revenue"], -r1["build_cost_total"], -r1["operating_cost_total"], r1["profit"]],
    })
    return {"m1_calendrier": schedule, "m1_couverture": coverage, "m1_profit": profit}


def m2_frames(r2: dict, data: dict) -> dict:
    return m2_spectrum.to_frames(r2, data) if pipeline.is_ok(r2) else {}


def m3_frames(r3: dict) -> dict:
    if not pipeline.is_ok(r3):
        return {}
    perte = pd.DataFrame([(k, t, v) for (k, t), v in r3["perte"].items()],
                         columns=["site", "periode", "trafic_perdu_mbps"])
    upgraded = pd.DataFrame(r3["liens_ameliores"], columns=["origine", "destination"])
    return {"m3_liens": r3["liens"], "m3_ameliores": upgraded,
            "m3_critiques": r3["liens_critiques"], "m3_pertes": perte}


def m4_frames(r4: dict) -> dict:
    if not pipeline.is_ok(r4):
        return {}
    out = {"m4_sites_avant": r4["avant"]["sites"], "m4_sites_apres": r4["apres"]["sites"],
           "m4_liens_apres": r4["apres"]["links"]}
    if r4.get("comparaison") is not None:
        out["m4_comparaison"] = r4["comparaison"]
    out["m4_kpi"] = pd.DataFrame([r4["apres"]["kpi"]])
    return out


def export_all(res: dict, data: dict, scen=None) -> io.BytesIO:
    """Classeur complet : M1 (calendrier, couverture), M2 (to_frames), M3, M4, scénarios."""
    res = res or {}
    frames = {}
    frames.update(m1_frames(res.get("m1"), data))
    frames.update({f"m2_{k}": v for k, v in m2_frames(res.get("m2"), data).items()})
    frames.update(m3_frames(res.get("m3")))
    frames.update(m4_frames(res.get("m4")))
    if scen:
        if isinstance(scen.get("table"), pd.DataFrame):
            frames["scenarios"] = scen["table"].reset_index()
        for key in ("sens", "sens_surge"):
            if isinstance(scen.get(key), pd.DataFrame):
                frames[f"sensibilite_{key}"] = scen[key]
    return frames_to_excel(frames)
