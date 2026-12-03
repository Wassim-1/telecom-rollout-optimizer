"""Onglet « M3 – Backhaul » : flots vers le cœur et améliorations de liens (PLM)."""
import streamlit as st

import export
import pipeline
import ui_charts
from tabs import common
from ui_maps import build_network_map


def render(state):
    st.subheader("M3 – Capacité du backhaul et améliorations de liens (PLM)")
    st.caption("Achemine la charge de chaque site (issue de M2) jusqu'au nœud cœur au moindre coût, en "
               "décidant quels liens améliorer (variables binaires).")
    if not common.upstream_ready(state, "m3"):
        return
    data, params = state["data"], state["params"]
    if data.get("links") is None:
        st.info("M3 désactivé : chargez le fichier des liens de backhaul (links.csv) dans l'onglet « Données ».")
        return

    if st.button("Résoudre le backhaul (M3)", key="btn_m3", type="primary"):
        res = state["res"]
        common.solve(state, "m3", lambda: pipeline.run_m3(data, params, res["m1"], res["m2"]),
                     "Résolution de M3…")
    r3 = state["res"]["m3"]
    if r3 is None:
        st.caption("Réglez le seuil critique et la pénalité dans la barre latérale (section M3) puis cliquez "
                   "sur « Résoudre le backhaul (M3) ».")
        return
    if not common.show_result_header(state, "m3"):
        return

    frames = export.m3_frames(r3)
    liens, crit, perte = r3["liens"], r3["liens_critiques"], frames["m3_pertes"]
    threshold = params["m3"]["critical_threshold"]
    n_crit = len({(a, b) for a, b in zip(crit["origine"], crit["destination"])})
    c = st.columns(4)
    c[0].metric("Coût total (objectif)", common.fmt_tnd(r3["cout_total"]),
                help="Acheminement + améliorations + pénalité du trafic perdu")
    c[1].metric("Liens améliorés", len(r3["liens_ameliores"]))
    c[2].metric("Trafic perdu", f"{common.fmt_num(perte['trafic_perdu_mbps'].sum(), 1)} Mbps")
    c[3].metric(f"Liens critiques (≥ {threshold:.0%})", n_crit)

    T = r3.get("periods") or sorted(liens["periode"].unique())
    period = common.period_select("Période affichée sur la carte", T, "w_m3_period")
    r1 = state["res"]["m1"]
    common.map_view(build_network_map(data["sites"], data["network"] | {"core": params["m3"]["core"]},
                                      data["links"], liens, period, r1["open_sites"][period], threshold),
                    key="map_m3")
    st.plotly_chart(ui_charts.m3_utilization(liens, threshold), key="ch_m3_util")

    left, mid, right = st.columns(3)
    with left:
        st.markdown("**Liens améliorés**")
        if frames["m3_ameliores"].empty:
            st.caption("Aucun lien amélioré : les capacités de base suffisent.")
        else:
            st.dataframe(frames["m3_ameliores"], hide_index=True, width="stretch")
    with mid:
        st.markdown("**Liens critiques**")
        if crit.empty:
            st.caption("Aucun lien au-dessus du seuil.")
        else:
            st.dataframe(crit[["origine", "destination", "periode", "utilisation"]], hide_index=True,
                         width="stretch", column_config={"utilisation": st.column_config.ProgressColumn(
                             "Utilisation", format="percent", min_value=0.0, max_value=1.0)})
    with right:
        st.markdown("**Trafic perdu par site et période**")
        if perte.empty:
            st.caption("Aucun trafic perdu.")
        else:
            st.dataframe(perte, hide_index=True, width="stretch")
    with st.expander("Flots par lien et par période"):
        st.dataframe(liens, hide_index=True, width="stretch", column_config={
            "utilisation": st.column_config.ProgressColumn("Utilisation", format="percent",
                                                          min_value=0.0, max_value=1.0)})
    common.download("Télécharger Excel (M3)", frames, "m3_backhaul.xlsx", "dl_m3")
