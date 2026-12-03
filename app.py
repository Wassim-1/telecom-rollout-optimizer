"""Telecom OR Suite : application Streamlit (page, état de session, barre latérale, onglets).

Lancer :  streamlit run app.py
"""
import streamlit as st

import loader
import pipeline
from tabs import common, data as data_tab, m1, m2, m3, m4, scenarios as scen_tab, sidebar

st.set_page_config(page_title="Telecom OR Suite", layout="wide")

state = st.session_state
state.setdefault("res", {s: None for s in pipeline.STAGES})
state.setdefault("scen_results", None)
state.setdefault("data", None)
state.setdefault("base_params", loader.merge_params())

st.title("Telecom OR Suite")
st.caption("Déploiement d'un réseau mobile : localisation des sites (M1) → spectre (M2) → backhaul (M3) → "
           "reroutage après panne (M4), puis comparaison de scénarios.")
kpi_strip = st.container()

tabs = st.tabs(["Données", "M1 – Localisation", "M2 – Spectre", "M3 – Backhaul", "M4 – Panne", "Scénarios"])
with tabs[0]:
    data_tab.render(state)
sidebar.render(state)                 # paramètres (dépendent des périodes des données chargées)
for tab, module in zip(tabs[1:], (m1, m2, m3, m4, scen_tab)):
    with tab:
        module.render(state)


def _strip():
    res = state["res"]
    r1, r2, r3, r4 = (res.get(s) for s in pipeline.STAGES)
    if not pipeline.is_ok(r1):
        return
    T = r1["periods"]
    c = st.columns(5)
    c[0].metric("Profit M1", common.fmt_tnd_short(r1["profit"]), help=common.fmt_tnd(r1["profit"]))
    c[1].metric("Couverture finale", common.fmt_pct(r1["coverage_rate"][T[-1]]))
    served = None
    if pipeline.is_ok(r2):
        t = r2["periods"][-1]
        d = r2["total_demand"][t]
        served = 1 - r2["total_unserved"][t] / d if d else 1.0
    c[2].metric("Part servie M2 (dernière période)", common.fmt_pct(served))
    c[3].metric("Coût total M3", common.fmt_tnd_short(r3["cout_total"]) if pipeline.is_ok(r3) else "—")
    c[4].metric("Taux de service M4", common.fmt_pct(r4["apres"]["kpi"]["taux_service"])
                if pipeline.is_ok(r4) else "—")


with kpi_strip:
    _strip()
