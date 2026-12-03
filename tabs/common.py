"""Outils partagés par les onglets : formats, statuts en français, résolution protégée."""
import gurobipy as gp
import streamlit as st
from streamlit_folium import st_folium

import export
import pipeline

STAGE_LABELS = {"m1": "M1", "m2": "M2", "m3": "M3", "m4": "M4"}
TAB_NAMES = {"m1": "M1 – Localisation", "m2": "M2 – Spectre", "m3": "M3 – Backhaul", "m4": "M4 – Panne"}

GUROBI_STATUS = {
    1: "non résolu", 2: "optimal", 3: "infaisable", 4: "infaisable ou non borné", 5: "non borné",
    6: "seuil d'arrêt atteint", 7: "limite d'itérations atteinte", 8: "limite de nœuds atteinte",
    9: "limite de temps atteinte", 10: "limite de solutions atteinte", 11: "interrompu",
    12: "difficultés numériques", 13: "solution sous-optimale",
}


# --------------------------------------------------------------------------------------
# Formats
# --------------------------------------------------------------------------------------
def fmt_num(x, dec=0) -> str:
    """Séparateur de milliers français (espace), virgule décimale."""
    if x is None:
        return "—"
    s = f"{float(x):,.{dec}f}"
    return s.replace(",", " ").replace(".", ",")


def fmt_tnd(x, dec=0) -> str:
    return "—" if x is None else f"{fmt_num(x, dec)} TND"


def fmt_tnd_short(x) -> str:
    """Montant compact pour les bandeaux de KPI : 93,3 M TND, 986,8 k TND."""
    if x is None:
        return "—"
    x = float(x)
    for div, unit in ((1e9, "Md"), (1e6, "M"), (1e3, "k")):
        if abs(x) >= div:
            return f"{fmt_num(x / div, 1)} {unit} TND"
    return fmt_tnd(x)


def fmt_pct(x, dec=1) -> str:
    return "—" if x is None else f"{float(x) * 100:.{dec}f} %".replace(".", ",")


def gurobi_text(code) -> str:
    try:
        return GUROBI_STATUS.get(int(code), f"code {code}")
    except (TypeError, ValueError):
        return str(code)


# --------------------------------------------------------------------------------------
# Statuts
# --------------------------------------------------------------------------------------
def explain(stage: str, res: dict) -> str:
    """Message en français pour un résultat sans solution exploitable."""
    if res is None:
        return "Étape non lancée."
    status = str(res.get("status"))
    if status == "erreur":
        return res.get("message", "Erreur inconnue.")
    if stage == "m1":
        code = res.get("gurobi_status")
        if code in (3, 4):
            return ("M1 infaisable : l'objectif de couverture finale ne peut pas être atteint avec ces "
                    "budgets annuels et ce rayon de couverture. Baissez la couverture minimale, augmentez "
                    "le rayon ou le budget.")
        if code == 9:
            return "M1 : limite de temps atteinte sans solution réalisable. Augmentez la limite de temps."
        return f"M1 sans solution (Gurobi : {gurobi_text(code)})."
    if stage == "m2":
        if status == "INFEASIBLE":
            return ("M2 infaisable : la part maximale non servie par zone (γ) est trop stricte pour le "
                    "spectre disponible. Augmentez γ ou la largeur des bandes.")
        if status == "NO_INPUT":
            return "M2 : aucun résultat de M1 exploitable."
        return f"M2 sans solution optimale (Gurobi : {gurobi_text(status)})."
    if stage == "m3":
        return "M3 : aucune solution de routage du backhaul (vérifiez les liens, les capacités et le nœud cœur)."
    if stage == "m4":
        sub = res.get("apres") or res.get("avant") or {}
        st4 = str(sub.get("status", status))
        if res.get("apres") is None and res.get("avant") is not None:
            prefix = "M4 : le réseau sain lui-même n'a pas de solution"
        else:
            prefix = "M4 : aucune solution de reroutage"
        if st4 == "time_limit":
            return f"{prefix} (limite de temps atteinte). Augmentez la limite de temps."
        if st4 == "infeasible":
            return f"{prefix} (infaisable : limite de sauts trop stricte ?)."
        return f"{prefix} (Gurobi : {gurobi_text(st4)})."
    return f"Statut : {status}"


def solve(state, stage: str, fn, spinner: str):
    """Lance une étape ; erreurs -> résultat {"status": "erreur"} ; invalide les étapes aval."""
    try:
        with st.spinner(spinner):
            res = fn()
    except ValueError as e:
        res = {"status": "erreur", "message": str(e)}
    except gp.GurobiError as e:
        res = {"status": "erreur", "message": f"Erreur Gurobi : {e}. Avec la licence restreinte (pip), "
                                               "les modèles sont limités à 2000 variables et contraintes."}
    state["res"][stage] = res
    for s in pipeline.STAGES[pipeline.STAGES.index(stage) + 1:]:
        state["res"][s] = None
    return res


def upstream_ready(state, stage: str) -> bool:
    """Affiche un st.info et renvoie False tant que l'amont n'est pas résolu."""
    if state.get("data") is None:
        st.info("Chargez d'abord des données valides dans l'onglet « Données ».")
        return False
    for s in pipeline.STAGES[:pipeline.STAGES.index(stage)]:
        if not pipeline.is_ok(state["res"].get(s)):
            st.info(f"Résolvez d'abord {STAGE_LABELS[s]} (onglet « {TAB_NAMES[s]} ») "
                    f"ou lancez toute la chaîne depuis la barre latérale.")
            return False
    return True


def show_result_header(state, stage: str, extra=None) -> bool:
    """Avertit si obsolète ; affiche l'erreur éventuelle. Renvoie True si le résultat est exploitable."""
    res = state["res"].get(stage)
    if res is None:
        return False
    chain = pipeline.STAGES[:pipeline.STAGES.index(stage) + 1]       # l'étape et tout l'amont
    if any(pipeline.is_stale(state["res"].get(s), state["data"], state["params"], s,
                             extra if s == stage else None) for s in chain):
        st.warning("Résultats obsolètes : les paramètres ont changé depuis la dernière résolution.")
    if not pipeline.is_ok(res):
        st.error(explain(stage, res))
        return False
    return True


# --------------------------------------------------------------------------------------
# Affichage
# --------------------------------------------------------------------------------------
def map_view(m, key: str, height: int = 520):
    center = getattr(m, "location", None)
    zoom = m.options.get("zoom") if hasattr(m, "options") else None
    st_folium(m, key=key, height=height, use_container_width=True, returned_objects=[],
              center=center, zoom=zoom)


def download(label: str, frames: dict, file_name: str, key: str):
    if not frames:
        return
    st.download_button(label, data=export.excel_bytes(frames), file_name=file_name, key=key,
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                       on_click="ignore")


def period_select(label: str, periods, key: str):
    periods = list(periods)
    if key in st.session_state and st.session_state[key] not in periods:
        del st.session_state[key]
    return st.selectbox(label, periods, index=len(periods) - 1, key=key)
