"""Onglet « M1 – Localisation » : placement et phasage des sites (PLNE)."""
import pandas as pd
import streamlit as st

import export
import pipeline
import ui_charts
from modules import m1_placement
from tabs import common
from ui_maps import build_map


def _diagnostic(state, r1):
    """Couverture maximale atteignable (modèle auxiliaire), affichée si M1 est infaisable."""
    if r1.get("gurobi_status") not in (3, 4):
        return
    if "_diag" not in r1:
        data, p1 = state["data"], r1.get("params") or state["params"]["m1"]
        try:
            r1["_diag"] = m1_placement.max_coverage(data["sites"], data["zones"], data["budget"], p1)
        except Exception:  # diagnostic facultatif
            r1["_diag"] = None
    diag = r1.get("_diag")
    if diag and diag.get("status") == "ok":
        target = (r1.get("params") or {}).get("min_cov", state["params"]["m1"]["min_cov"])
        st.info(f"Couverture maximale atteignable avec ces budgets et ce rayon : "
                f"**{common.fmt_pct(diag['coverage_rate'])}** (objectif demandé : {common.fmt_pct(target)}), "
                f"avec les sites {', '.join(diag['open_sites']) or 'aucun'}.")


def render(state):
    st.subheader("M1 – Localisation et phasage des sites (PLNE)")
    st.caption("Maximise revenus − coûts de construction − coûts d'exploitation sous budgets annuels, "
               "avec une couverture minimale de la population à la dernière période.")
    if not common.upstream_ready(state, "m1"):
        return
    data, params = state["data"], state["params"]
    if st.button("Résoudre M1", key="btn_m1", type="primary"):
        common.solve(state, "m1", lambda: pipeline.run_m1(data, params), "Résolution de M1…")

    r1 = state["res"]["m1"]
    if r1 is None:
        st.caption("Réglez les paramètres de M1 dans la barre latérale puis cliquez sur « Résoudre M1 ».")
        return
    if not common.show_result_header(state, "m1"):
        _diagnostic(state, r1)
        return

    T = r1["periods"]
    total_pop = float(data["zones"]["population"].sum())
    n_built = sum(len(r1["built"][t]) for t in T)
    c = st.columns(4)
    c[0].metric("Profit", common.fmt_tnd(r1["profit"]))
    c[1].metric("Couverture finale", common.fmt_pct(r1["coverage_rate"][T[-1]]))
    c[2].metric("Sites construits", f"{n_built} / {len(data['sites'])}")
    c[3].metric("Écart MIP", common.fmt_pct(r1["gap"], 2))

    radius = (r1.get("params") or params["m1"])["radius_km"]
    common.map_view(build_map(data["sites"], data["zones"], radius, r1), key="map_m1")

    frames = export.m1_frames(r1, data)
    left, right = st.columns(2)
    with left:
        st.plotly_chart(ui_charts.m1_coverage(r1, total_pop, (r1.get("params") or params["m1"])["min_cov"]),
                        key="ch_m1_cov")
    with right:
        st.plotly_chart(ui_charts.m1_profit_breakdown(r1), key="ch_m1_profit")

    st.markdown("#### Calendrier de construction")
    sched = frames["m1_calendrier"].copy()
    sched["periode_construction"] = sched["periode_construction"].map(
        lambda v: "jamais" if pd.isna(v) else (str(int(v)) if isinstance(v, (int, float)) else str(v)))
    st.dataframe(sched, width="stretch", hide_index=True, column_config={
        "site": "Site",
        "periode_construction": "Période de construction",
        "cout_construction": st.column_config.NumberColumn("Coût de construction (TND)", format="localized"),
        "cout_exploitation_par_periode": st.column_config.NumberColumn("Exploitation / période (TND)",
                                                                       format="localized"),
        "construit": st.column_config.CheckboxColumn("Construit"),
    })
    with st.expander("Couverture par période"):
        st.dataframe(frames["m1_couverture"], width="stretch", hide_index=True, column_config={
            "taux_couverture": st.column_config.ProgressColumn("Taux de couverture", format="percent",
                                                              min_value=0.0, max_value=1.0)})
    common.download("Télécharger Excel (M1)", frames, "m1_localisation.xlsx", "dl_m1")
