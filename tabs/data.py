"""Onglet « Données » : données d'exemple ou fichiers importés, validation, aperçu."""
import streamlit as st

import loader
import pipeline
from tabs import common
from ui_maps import build_map

UPLOADS = [
    # clé, libellé, extensions, obligatoire
    ("sites", "Sites candidats", ["csv", "xlsx"], True),
    ("zones", "Zones de demande", ["csv", "xlsx"], True),
    ("budget", "Budget par période", ["csv", "xlsx"], True),
    ("bands", "Bandes de fréquences (M2)", ["csv", "xlsx"], False),
    ("spectrum", "Spectre par période (optionnel)", ["csv", "xlsx"], False),
    ("links", "Liens de backhaul (M3/M4, optionnel)", ["csv", "xlsx"], False),
    ("params", "Paramètres JSON (optionnel)", ["json"], False),
    ("scenarios", "Scénarios JSON (optionnel)", ["json"], False),
    ("m4_scenarios", "Scénarios de panne JSON (optionnel)", ["json"], False),
]
TABLES = ("sites", "zones", "budget", "bands", "spectrum", "links")
EFFECT = {"bands": "onglet M2 désactivé", "links": "onglets M3 et M4 désactivés",
          "spectrum": "largeurs constantes de bands.csv utilisées"}


def _load_json(kind, src, report):
    """Charge un JSON (paramètres / scénarios) ; erreur notée dans le rapport."""
    readers = {"params": loader.load_params, "scenarios": loader.load_scenarios,
               "m4_scenarios": loader.load_m4_scenarios}
    sample = loader.SAMPLE_FILES[kind]
    try:
        if src is not None:
            report[kind] = "ok"
            return readers[kind](src)
        if sample.exists():
            report[kind] = "exemple"
            return readers[kind](sample)
    except ValueError as e:
        report[kind] = str(e)
    else:
        report[kind] = "absent"
    return loader.merge_params() if kind == "params" else {}


def load(state, use_sample: bool, uploads: dict):
    report = {}
    json_src = {k: (None if use_sample else uploads.get(k)) for k in ("params", "scenarios", "m4_scenarios")}
    base = _load_json("params", json_src["params"], report)
    state["scen_defs"] = _load_json("scenarios", json_src["scenarios"], report)
    state["m4_scen_defs"] = _load_json("m4_scenarios", json_src["m4_scenarios"], report)

    sources = {} if use_sample else {t: uploads.get(t) for t in TABLES}
    data, rep = loader.load_all(sources, sample=use_sample, network=base.get("network"), strict=False)
    report.update(rep)
    ok = all(data.get(t) is not None for t in loader.REQUIRED_TABLES)
    state["base_params"] = base
    state["data_report"] = report
    state["data"] = data if ok else None

    fp = pipeline.data_fingerprint(data) if ok else None
    if fp != state.get("data_fp"):
        if state.get("data_fp") is not None and any(r is not None for r in state["res"].values()):
            st.toast("Données modifiées : les résultats précédents ont été effacés.")
        state["data_fp"] = fp
        state["res"] = {s: None for s in pipeline.STAGES}
        state["scen_results"] = None


def _summary(report, use_sample):
    for key, label, _, required in UPLOADS:
        status = report.get(key, "absent")
        if status in ("ok", "exemple"):
            src = "fichier d'exemple" if use_sample or status == "exemple" else "fichier importé"
            st.markdown(f":green[✔] **{label}** : chargé ({src})")
        elif status == "absent":
            if required:
                st.markdown(f":orange[…] **{label}** : en attente du fichier")
            else:
                extra = f" ({EFFECT[key]})" if key in EFFECT else ""
                st.markdown(f":gray[–] **{label}** : non fourni{extra}")
        else:
            st.markdown(f":red[✖] **{label}** : {status}")


def render(state):
    st.subheader("Données d'entrée")
    use_sample = st.checkbox("Utiliser les données d'exemple (dossier data/)", value=True, key="use_sample")
    cols = st.columns(3)
    uploads = {}
    for i, (key, label, types, _) in enumerate(UPLOADS):
        with cols[i % 3]:
            uploads[key] = st.file_uploader(label, type=types, key=f"up_{key}", disabled=use_sample)

    load(state, use_sample, uploads)

    st.markdown("#### Validation")
    _summary(state["data_report"], use_sample)

    data = state.get("data")
    if data is None:
        st.info("Fournissez au minimum les sites, les zones et le budget (CSV ou Excel) pour continuer.")
        return

    st.markdown("#### Aperçu des tables")
    sizes = {t: len(data[t]) for t in TABLES if data.get(t) is not None}
    st.caption(" · ".join(f"{loader.LABELS[t]} : {n} ligne(s)" for t, n in sizes.items()))
    for t in TABLES:
        if data.get(t) is not None:
            with st.expander(f"Table {loader.LABELS[t]}"):
                st.dataframe(data[t], width="stretch")

    st.markdown("#### Carte des sites candidats et des zones")
    st.caption("Sites candidats en gris (cercle = rayon de couverture), zones de demande en bleu "
               "(taille = population).")
    radius = state.get("w_m1_radius_km") or state["base_params"]["m1"]["radius_km"]
    common.map_view(build_map(data["sites"], data["zones"], radius), key="map_preview")
