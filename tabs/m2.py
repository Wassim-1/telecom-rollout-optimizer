"""Onglet « M2 – Spectre » : allocation multi-bandes du spectre (PL)."""
import streamlit as st

import export
import pipeline
import ui_charts
from modules import m2_spectrum
from tabs import common
from ui_maps import build_m2_map


def render(state):
    st.subheader("M2 – Allocation du spectre multi-bandes (PL)")
    st.caption("Répartit chaque bande entre les sites ouverts par M1 et sert les zones couvertes au moindre "
               "coût de spectre ; le trafic non servi est pénalisé.")
    if not common.upstream_ready(state, "m2"):
        return
    data, params = state["data"], state["params"]
    if data.get("bands") is None:
        st.info("M2 désactivé : chargez le fichier des bandes de fréquences (bands.csv) dans l'onglet "
                "« Données ».")
        return
    if "prix_mhz" not in data["sites"].columns:
        st.info("M2 désactivé : la table des sites doit contenir la colonne « prix_mhz ».")
        return

    if st.button("Allouer le spectre (M2)", key="btn_m2", type="primary"):
        common.solve(state, "m2", lambda: pipeline.run_m2(data, params, state["res"]["m1"]),
                     "Allocation du spectre…")
    r2 = state["res"]["m2"]
    if r2 is None:
        st.caption("Réglez δ et les pénalités dans la barre latérale (section M2) puis cliquez sur "
                   "« Allouer le spectre (M2) ».")
        return
    if not common.show_result_header(state, "m2"):
        return

    frames = m2_spectrum.to_frames(r2, data)
    T = r2["periods"]
    kpi = frames["kpi"].set_index("period")
    shadow = r2["mhz_shadow_price"]
    best = max(shadow, key=shadow.get)
    c = st.columns(4)
    c[0].metric("Coût du spectre (horizon)", common.fmt_tnd(r2["spectrum_cost"]))
    c[1].metric(f"Part servie (période {T[-1]})", common.fmt_pct(kpi.loc[T[-1], "served_share"]))
    c[2].metric("Pire zone : part non servie", common.fmt_pct(max(r2["worst_unserved_share"].values())))
    c[3].metric("Prix fantôme max du MHz", f"{common.fmt_num(shadow[best])} TND",
                help=f"Bande {best[0]}, période {best[1]}")

    left, right = st.columns(2)
    with left:
        st.plotly_chart(ui_charts.m2_spectrum_used(frames), key="ch_m2_used")
        st.plotly_chart(ui_charts.m2_service(frames), key="ch_m2_service")
    with right:
        st.plotly_chart(ui_charts.m2_shadow_price(frames), key="ch_m2_shadow")
        st.caption("Prix fantôme : coût total économisé si l'opérateur disposait de 1 MHz de plus dans la "
                   "bande (0 = la bande n'est pas saturée).")
        st.plotly_chart(ui_charts.m2_site_load(frames), key="ch_m2_load")

    period = common.period_select("Période affichée (carte et carte de chaleur)", T, "w_m2_period")
    left, right = st.columns([3, 2])
    with left:
        common.map_view(build_m2_map(data["sites"], data["zones"], frames, period), key="map_m2", height=480)
    with right:
        st.plotly_chart(ui_charts.m2_heatmap(frames, period), key="ch_m2_heat")

    st.markdown(f"#### Service des zones (période {period})")
    zs = frames["zone_service"]
    st.dataframe(zs[zs["period"] == period].drop(columns=["lat", "lon"]), width="stretch", hide_index=True,
                 column_config={
                     "zone": "Zone", "period": "Période", "population": "Population",
                     "demand_mbps": st.column_config.NumberColumn("Demande (Mbps)", format="%.1f"),
                     "served_mbps": st.column_config.NumberColumn("Servi (Mbps)", format="%.1f"),
                     "unserved_mbps": st.column_config.NumberColumn("Non servi (Mbps)", format="%.1f"),
                     "unserved_share": st.column_config.ProgressColumn("Part non servie", format="percent",
                                                                      min_value=0.0, max_value=1.0)})
    with st.expander("Tables brutes de M2"):
        for name, df in frames.items():
            st.markdown(f"**{name}**")
            st.dataframe(df, width="stretch", hide_index=True)
    common.download("Télécharger Excel (M2)", frames, "m2_spectre.xlsx", "dl_m2")
