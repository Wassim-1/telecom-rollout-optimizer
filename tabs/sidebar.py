"""Barre latérale : paramètres de tous les modules, chaîne complète, export global.

Les widgets sont toujours créés (jamais conditionnés à un résultat) pour que leur état
survive aux reruns. Ils sont pré-remplis à partir des paramètres de base
(params.json fusionné avec les DEFAULT_PARAMS) ; priorité : widget > JSON > défauts.
"""
import streamlit as st

import export
import loader
import pipeline
from tabs import common, m4 as m4_tab


def periods_of(state) -> list:
    data = state.get("data")
    if data is not None and data.get("budget") is not None:
        return list(data["budget"].index)
    n = len(state["base_params"]["m2"].get("delta") or [0])
    return list(range(1, n + 1))


def init_widgets(state, base: dict, periods: list):
    """(Ré)initialise les valeurs des widgets quand les paramètres de base ou les périodes changent."""
    sig = pipeline._hash_obj({"base": base, "periods": periods})
    if state.get("_widget_sig") == sig:
        return
    state["_widget_sig"] = sig
    m1, m2, m3, m4 = (base[s] for s in ("m1", "m2", "m3", "m4"))
    state["w_m1_rho"] = float(m1["rho"])
    state["w_m1_radius_km"] = float(m1["radius_km"])
    state["w_m1_min_cov"] = float(m1["min_cov"])
    state["w_m1_time_limit"] = int(m1.get("time_limit", 20))
    delta, resized = loader.fit_delta(m2.get("delta"), len(periods))
    for i, v in enumerate(delta):
        state[f"w_m2_delta_{i}"] = float(v)
    state["delta_resized"] = resized
    state["w_m2_penalty"] = float(m2["penalty"])
    state["w_m2_eta_edge"] = float(m2["eta_edge"])
    state["w_m2_max_unserved_share"] = float(m2["max_unserved_share"])
    state["w_m2_fairness_weight"] = float(m2["fairness_weight"])
    state["w_m3_core"] = str(m3["core"])
    state["w_m3_penalty"] = float(m3["penalty"])
    state["w_m3_critical_threshold"] = float(m3["critical_threshold"])
    state["w_m4_penalty"] = float(m4["penalty"])
    state["w_m4_beta"] = float(m4["beta"])
    state["w_m4_critical_threshold"] = float(m4["critical_threshold"])
    state["w_m4_critical_priority"] = float(m4["critical_priority"])
    state["w_m4_time_limit"] = int(m4.get("time_limit", 20))
    state["w_m4_max_hops"] = int(m4.get("max_hops") or 0)


def build_params(state, base: dict, periods: list) -> dict:
    """Paramètres courants (valeurs des widgets) au format de pipeline.run."""
    g = state.get
    params = loader.merge_params(base, {
        "m1": {"rho": g("w_m1_rho"), "radius_km": g("w_m1_radius_km"), "min_cov": g("w_m1_min_cov"),
               "time_limit": g("w_m1_time_limit")},
        "m2": {"delta": [g(f"w_m2_delta_{i}") for i in range(len(periods))], "penalty": g("w_m2_penalty"),
               "eta_edge": g("w_m2_eta_edge"), "max_unserved_share": g("w_m2_max_unserved_share"),
               "fairness_weight": g("w_m2_fairness_weight")},
        "m3": {"core": (g("w_m3_core") or "CORE").strip(), "penalty": g("w_m3_penalty"),
               "critical_threshold": g("w_m3_critical_threshold")},
        "m4": {"penalty": g("w_m4_penalty"), "beta": g("w_m4_beta"),
               "critical_threshold": g("w_m4_critical_threshold"),
               "critical_priority": g("w_m4_critical_priority"), "time_limit": g("w_m4_time_limit"),
               **m4_tab.failure_params(state)},
    })
    params["network"]["core"] = params["m3"]["core"]
    return params


def render(state) -> dict:
    base = state["base_params"]
    periods = periods_of(state)
    init_widgets(state, base, periods)

    with st.sidebar:
        st.header("Paramètres")
        with st.expander("M1 – Localisation des sites", expanded=True):
            st.number_input("ρ : revenu annuel par habitant couvert (TND)", min_value=0.0, step=10.0,
                            key="w_m1_rho")
            st.number_input("Rayon de couverture R (km)", min_value=0.1, step=0.5, key="w_m1_radius_km")
            st.slider("Couverture minimale à la dernière période", 0.0, 1.0, step=0.01, key="w_m1_min_cov")
            st.number_input("Limite de temps Gurobi (s)", min_value=1, step=5, key="w_m1_time_limit")
        with st.expander("M2 – Spectre"):
            if state.get("delta_resized"):
                st.warning(f"δ du fichier de paramètres ajusté à {len(periods)} valeur(s), une par période "
                           "du budget (dernière valeur répétée ou liste tronquée).")
            for i, t in enumerate(periods):
                st.number_input(f"δ période {t} (Mbps par habitant)", min_value=0.0, step=0.001,
                                format="%.4f", key=f"w_m2_delta_{i}")
            st.number_input("Pénalité par Mbps non servi (TND)", min_value=0.0, step=1000.0,
                            key="w_m2_penalty")
            st.slider("Efficacité au bord de la portée η_edge", 0.0, 1.0, step=0.05, key="w_m2_eta_edge")
            st.slider("Part maximale non servie par zone γ", 0.0, 1.0, step=0.05,
                      key="w_m2_max_unserved_share", help="1 = pas de service minimum garanti")
            st.number_input("Poids d'équité entre zones F", min_value=0.0, step=1e6, format="%.0f",
                            key="w_m2_fairness_weight", help="0 = désactivé")
        with st.expander("M3 – Backhaul"):
            st.text_input("Nœud cœur (identifiant dans links.csv)", key="w_m3_core")
            st.number_input("Pénalité par Mbps perdu (TND)", min_value=0.0, step=1e5, format="%.0f",
                            key="w_m3_penalty")
            st.slider("Seuil d'utilisation critique", 0.0, 1.0, step=0.05, key="w_m3_critical_threshold")
        with st.expander("M4 – Reroutage après panne"):
            st.number_input("Pénalité de délestage (TND/Mbps)", min_value=0.0, step=1e5, format="%.0f",
                            key="w_m4_penalty")
            st.number_input("β : sensibilité du coût à la charge M3", min_value=0.0, step=0.1,
                            key="w_m4_beta")
            st.slider("Seuil critique (priorité des sites)", 0.0, 1.0, step=0.05,
                      key="w_m4_critical_threshold")
            st.number_input("Priorité des sites passant par un lien critique", min_value=1.0, step=0.5,
                            key="w_m4_critical_priority")
            st.number_input("Limite de temps Gurobi (s)", min_value=1, step=5, key="w_m4_time_limit")
            st.caption("La panne simulée se choisit dans l'onglet « M4 – Panne ».")

        params = build_params(state, base, periods)
        state["params"] = params

        st.divider()
        data = state.get("data")
        if st.button("Lancer toute la chaîne", key="btn_chain", type="primary", disabled=data is None,
                     width="stretch"):
            bar = st.progress(0.0, text="Démarrage…")
            names = {"m1": "M1 – localisation", "m2": "M2 – spectre", "m3": "M3 – backhaul",
                     "m4": "M4 – reroutage", "fin": "Terminé"}

            def progress(i, n, stage):
                bar.progress(i / n, text=names.get(stage, stage))

            res = pipeline.run(params, data, progress=progress, period=m4_tab.current_period(state))
            state["res"] = res
            failed = [s for s in pipeline.STAGES if res[s] is not None and not pipeline.is_ok(res[s])]
            if failed:
                st.error(common.explain(failed[0], res[failed[0]]))
            else:
                st.success("Chaîne M1 → M2 → M3 → M4 résolue.")

        res = state["res"]
        if data is not None and any(pipeline.is_ok(r) for r in res.values()):
            st.download_button("Exporter tous les résultats (Excel)",
                               data=export.export_all(res, data, state.get("scen_results")).getvalue(),
                               file_name="resultats_telecom.xlsx", key="dl_all", on_click="ignore",
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                               width="stretch")
    return params
