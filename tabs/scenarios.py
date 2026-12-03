"""Onglet « Scénarios » : comparaison de KPI et sensibilité au spectre."""
import copy

import pandas as pd
import streamlit as st

import pipeline
import scenarios as scen
import ui_charts
from tabs import common
from ui_maps import build_map

KPI_LABELS = {
    "profit_M1": "Profit M1 (TND)",
    "couverture_finale": "Couverture finale",
    "revenu_M1": "Revenus M1 (TND)",
    "cout_construction_M1": "Coût de construction (TND)",
    "demande_totale_mbps": "Demande totale (Mbps)",
    "cout_spectre_M2": "Coût du spectre (TND)",
    "part_servie": "Part de la demande servie",
    "non_servi_mbps": "Trafic non servi (Mbps)",
    "pire_zone_non_servie": "Pire zone : part non servie",
    "prix_fantome_max": "Prix fantôme max (TND/MHz)",
    "cout_backhaul_M3": "Coût du backhaul M3 (TND)",
    "liens_ameliores_M3": "Liens améliorés (M3)",
    "trafic_perdu_backhaul_mbps": "Trafic perdu au backhaul (Mbps)",
    "liens_critiques_M3": "Liens critiques (M3)",
    "taux_service_M4": "Taux de service après panne",
    "trafic_perdu_panne_mbps": "Trafic perdu après panne (Mbps)",
    "sites_impactes_M4": "Sites impactés par la panne",
}
PCT = ("couverture_finale", "part_servie", "pire_zone_non_servie", "taux_service_M4")


def _base_params(state) -> dict:
    """Paramètres courants de l'interface, sans la panne choisie dans l'onglet M4."""
    p = copy.deepcopy(state["params"])
    p["m4"].update(failed_links=[], failed_nodes=[], max_hops=state["base_params"]["m4"].get("max_hops"))
    return p


def _column_config():
    cfg = {"description": st.column_config.TextColumn("Description", width="medium"),
           "sites_construits": "Sites construits (par période)",
           "bande_la_plus_chere": "Bande la plus contrainte"}
    for k, label in KPI_LABELS.items():
        cfg[k] = (st.column_config.NumberColumn(label, format="percent") if k in PCT
                  else st.column_config.NumberColumn(label, format="localized"))
    for s in ("M1", "M2", "M3", "M4"):
        cfg[f"statut_{s}"] = f"Statut {s}"
    return cfg


def _detail(state, store, name):
    item = store["details"].get(name)
    if not item:
        return
    res, d, p = item["result"], item["data"], item["params"]
    r1, r2, r4 = res.get("m1"), res.get("m2"), res.get("m4")
    if not pipeline.is_ok(r1):
        st.error(common.explain("m1", r1 or {"status": "erreur", "message": "M1 non lancé."}))
        return
    T = r1["periods"]
    c = st.columns(5)
    c[0].metric("Profit M1", common.fmt_tnd_short(r1["profit"]), help=common.fmt_tnd(r1["profit"]))
    c[1].metric("Couverture finale", common.fmt_pct(r1["coverage_rate"][T[-1]]))
    if pipeline.is_ok(r2):
        demand, unserved = sum(r2["total_demand"].values()), sum(r2["total_unserved"].values())
        c[2].metric("Coût du spectre", common.fmt_tnd_short(r2["spectrum_cost"]))
        c[3].metric("Part servie (M2)", common.fmt_pct(1 - unserved / demand if demand else 1))
    if pipeline.is_ok(r4):
        c[4].metric("Taux de service après panne", common.fmt_pct(r4["apres"]["kpi"]["taux_service"]))
    common.map_view(build_map(d["sites"], d["zones"], p["m1"]["radius_km"], r1), key="map_scen", height=440)


def render(state):
    st.subheader("Scénarios")
    st.caption("Chaque scénario modifie une copie des données ou des paramètres courants, relance toute la "
               "chaîne M1 → M4, puis on compare les indicateurs côte à côte.")
    if state.get("data") is None:
        st.info("Chargez d'abord des données valides dans l'onglet « Données ».")
        return
    defs = state.get("scen_defs") or {}
    if not defs:
        st.info("Aucun scénario défini : importez un fichier scenarios.json dans l'onglet « Données ».")
        return

    names = list(defs)
    kept = [n for n in st.session_state.get("w_scen_pick", []) if n in names]
    if "w_scen_pick" in st.session_state and len(kept) != len(st.session_state["w_scen_pick"]):
        st.session_state["w_scen_pick"] = kept        # scénarios disparus (nouveau fichier)
    picked = st.multiselect("Scénarios à lancer", names, default=names, key="w_scen_pick")
    with st.expander("Description des scénarios"):
        st.dataframe(pd.DataFrame({"scénario": names,
                                   "description": [defs[n].get("description", "") for n in names]}),
                     hide_index=True, width="stretch")

    if st.button("Lancer les scénarios", key="btn_scen", type="primary", disabled=not picked):
        bar = st.progress(0.0, text="Démarrage…")

        def progress(i, n, name):
            bar.progress(i / n, text=f"Scénario {min(i + 1, n)}/{n} : {name}" if name != "fin" else "Terminé")

        table, details = scen.run_scenarios({n: defs[n] for n in picked}, state["data"], _base_params(state),
                                            progress=progress)
        prev = state.get("scen_results") or {}
        state["scen_results"] = {**prev, "table": table, "details": details}

    store = state.get("scen_results") or {}
    table = store.get("table")
    if table is not None:
        st.markdown("#### Comparaison des scénarios")
        st.dataframe(table, width="stretch", column_config=_column_config())
        kpis = [k for k in KPI_LABELS if k in table.columns]
        if kpis:
            kpi = st.selectbox("Indicateur à comparer", kpis, format_func=KPI_LABELS.get, key="w_scen_kpi")
            base = "base" if "base" in table.index else table.index[0]
            st.plotly_chart(ui_charts.scenario_bar(table, kpi, KPI_LABELS[kpi], base), key="ch_scen_kpi")
        detail = st.selectbox("Détail d'un scénario", list(table.index), key="w_scen_detail")
        _detail(state, store, detail)

    st.divider()
    st.markdown("#### Sensibilité au spectre")
    st.caption("On multiplie la largeur de toutes les bandes par un facteur (M1 résolu une fois, M2 relancé "
               "pour chaque facteur) et on relève, pour la dernière période, le trafic non servi et le prix "
               "fantôme de chaque bande ; avec la demande de base puis avec une demande +30 %.")
    if st.button("Calculer la sensibilité au spectre", key="btn_sens"):
        base = _base_params(state)
        with st.spinner("Analyse de sensibilité…"):
            sens = scen.spectrum_sensitivity(data=state["data"], scenario={}, base_params=base)
            surge = scen.spectrum_sensitivity(data=state["data"], scenario={"delta_factor": 1.3},
                                              base_params=base)
        state["scen_results"] = {**(state.get("scen_results") or {}), "sens": sens, "sens_surge": surge}
        store = state["scen_results"]
    sens, surge = store.get("sens"), store.get("sens_surge")
    if sens is not None:
        if "non_servi_mbps" not in sens:
            st.error(f"Sensibilité impossible : {sens['statut'].iloc[0]}")
        else:
            st.plotly_chart(ui_charts.sensitivity_unserved(sens, surge), key="ch_sens_unserved")
            left, right = st.columns(2)
            with left:
                st.plotly_chart(ui_charts.sensitivity_shadow(sens, "Prix fantôme du MHz (demande de base)"),
                                key="ch_sens_shadow")
            with right:
                if "non_servi_mbps" in surge:
                    st.plotly_chart(ui_charts.sensitivity_shadow(surge, "Prix fantôme du MHz (demande +30 %)"),
                                    key="ch_sens_shadow_surge")
            with st.expander("Tables de sensibilité"):
                st.dataframe(sens, hide_index=True, width="stretch")
                st.dataframe(surge, hide_index=True, width="stretch")

    frames = {}
    if table is not None:
        frames["comparaison"] = table.reset_index()
    if sens is not None:
        frames["sensibilite_base"] = sens
        frames["sensibilite_demande_+30%"] = surge
    common.download("Télécharger Excel (scénarios)", frames, "scenarios.xlsx", "dl_scen")
