"""Onglet « M4 – Panne » : reroutage non fractionnable après une panne (PLNE)."""
import streamlit as st

import export
import pipeline
import ui_charts
from tabs import common
from ui_maps import build_m4_map

MODES = ["Scénario prédéfini", "Panne personnalisée"]
SEP = " – "


# --------------------------------------------------------------------------------------
# Panne choisie (lue aussi par la barre latérale pour construire params["m4"])
# --------------------------------------------------------------------------------------
def default_scenario(defs: dict):
    for name, sc in defs.items():
        if sc.get("failed_links") or sc.get("failed_nodes"):
            return name
    return next(iter(defs), None)


def describe(sc: dict) -> str:
    parts = []
    if sc.get("failed_links"):
        parts.append("liens " + ", ".join(SEP.join(map(str, e)) for e in sc["failed_links"]))
    if sc.get("failed_nodes"):
        parts.append("sites " + ", ".join(map(str, sc["failed_nodes"])))
    if sc.get("max_hops"):
        parts.append(f"≤ {sc['max_hops']} sauts")
    return "; ".join(parts) or "aucune panne (réseau sain)"


def failure_params(state) -> dict:
    hops = int(state.get("w_m4_max_hops") or 0) or None
    if state.get("w_m4_mode", MODES[0]) == MODES[0]:
        defs = state.get("m4_scen_defs") or {}
        name = state.get("w_m4_scen")
        sc = defs.get(name if name in defs else default_scenario(defs)) or {}
        return {"failed_links": [list(map(str, e)) for e in sc.get("failed_links", [])],
                "failed_nodes": [str(n) for n in sc.get("failed_nodes", [])],
                "max_hops": sc.get("max_hops", hops)}
    return {"failed_links": [lbl.split(SEP) for lbl in state.get("w_m4_links") or []],
            "failed_nodes": list(state.get("w_m4_nodes") or []), "max_hops": hops}


def current_period(state):
    return state.get("w_m4_period")


def _link_options(links) -> list:
    pairs = sorted({tuple(sorted((str(a), str(b)))) for a, b in zip(links["origine"], links["destination"])})
    return [SEP.join(p) for p in pairs]


def _clean_multiselect(key, options):
    if key in st.session_state:
        st.session_state[key] = [v for v in st.session_state[key] if v in options]


# --------------------------------------------------------------------------------------
def render(state):
    st.subheader("M4 – Reroutage après panne (PLNE)")
    st.caption("Après la coupure d'un lien ou d'un site, chaque site ouvert retrouve un chemin unique (non "
               "fractionnable) vers le cœur sur le réseau restant ; sinon son trafic est délesté.")
    if not common.upstream_ready(state, "m4"):
        return
    data, params = state["data"], state["params"]
    if data.get("links") is None:
        st.info("M4 désactivé : chargez le fichier des liens de backhaul (links.csv) dans l'onglet « Données ».")
        return
    res = state["res"]
    core = params["m3"]["core"]

    left, right = st.columns([3, 2])
    with left:
        mode = st.radio("Panne à simuler", MODES, key="w_m4_mode", horizontal=True)
        if mode == MODES[0]:
            defs = state.get("m4_scen_defs") or {}
            if not defs:
                st.warning("Aucun scénario de panne prédéfini (data/m4_scenarios.json) : utilisez une panne "
                           "personnalisée.")
            else:
                names = list(defs)
                if st.session_state.get("w_m4_scen") not in names:
                    st.session_state.pop("w_m4_scen", None)
                st.selectbox("Scénario de panne", names, index=names.index(default_scenario(defs)),
                             key="w_m4_scen", format_func=lambda n: f"{n} : {describe(defs[n])}")
                sc = defs[state.get("w_m4_scen") or default_scenario(defs)]
                if sc.get("upgrades"):
                    st.caption("Ce scénario de démonstration liste des améliorations de liens : dans la chaîne "
                               "intégrée, les améliorations viennent de M3 et cette clé est ignorée.")
        else:
            opts = _link_options(data["links"])
            _clean_multiselect("w_m4_links", opts)
            st.multiselect("Liens en panne", opts, key="w_m4_links")
            nodes = sorted({str(n) for n in data["links"]["origine"]} |
                           {str(n) for n in data["links"]["destination"]} - {core})
            _clean_multiselect("w_m4_nodes", nodes)
            st.multiselect("Sites en panne", nodes, key="w_m4_nodes")
    with right:
        st.number_input("Nombre maximal de sauts par chemin (0 = sans limite)", min_value=0, step=1,
                        key="w_m4_max_hops")
        period = common.period_select("Période étudiée (charges M2 et utilisation M3)",
                                      res["m1"]["periods"], "w_m4_period")

    if st.button("Simuler la panne (M4)", key="btn_m4", type="primary"):
        common.solve(state, "m4", lambda: pipeline.run_m4(data, params, res["m1"], res["m2"], res["m3"], period),
                     "Reroutage en cours…")
    r4 = state["res"]["m4"]
    if r4 is None:
        st.caption("Choisissez une panne puis cliquez sur « Simuler la panne (M4) ».")
        return
    if not common.show_result_header(state, "m4", extra=period):
        return

    after, comp = r4["apres"], r4.get("comparaison")
    kpi = after["kpi"]
    impacted = comp[comp["impacte"]] if comp is not None else comp
    extra_cost = kpi["cout_routage"] - r4["avant"]["kpi"]["cout_routage"]
    st.caption(f"Résultat pour la période {r4['period']} — panne : "
               f"{describe(r4['params'])}.")
    c = st.columns(5)
    c[0].metric("Taux de service", common.fmt_pct(kpi["taux_service"]))
    c[1].metric("Trafic perdu", f"{common.fmt_num(kpi['trafic_perdu_mbps'], 1)} Mbps")
    c[2].metric("Coût de reroutage", common.fmt_tnd(kpi["cout_routage"], 1),
                delta=f"{common.fmt_num(extra_cost, 1)} vs réseau sain", delta_color="inverse")
    c[3].metric("Sites impactés", 0 if impacted is None else len(impacted))
    c[4].metric("Utilisation max des liens", common.fmt_pct(kpi["utilisation_max"]))

    net = data["network"] | {"core": core}
    common.map_view(build_m4_map(data["sites"], net, data["links"], r4), key="map_m4")

    st.markdown("#### Sites impactés par la panne")
    if impacted is None or impacted.empty:
        st.caption("Aucun site impacté : tous les chemins sont inchangés.")
    else:
        st.dataframe(impacted[["site", "statut_avant", "chemin_avant", "statut_apres", "chemin_apres", "surcout"]],
                     hide_index=True, width="stretch", column_config={
                         "site": "Site", "statut_avant": "Statut avant", "chemin_avant": "Chemin avant",
                         "statut_apres": "Statut après", "chemin_apres": "Chemin après",
                         "surcout": st.column_config.NumberColumn("Surcoût", format="%.2f")})
    st.plotly_chart(ui_charts.m4_link_utilization(after["links"]), key="ch_m4_links")
    with st.expander("Détail des chemins après panne"):
        st.dataframe(after["sites"], hide_index=True, width="stretch")
    common.download("Télécharger Excel (M4)", export.m4_frames(r4), "m4_panne.xlsx", "dl_m4")
