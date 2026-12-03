"""Interface Streamlit testée sans navigateur (streamlit.testing.v1.AppTest)."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parent.parent / "app.py")


def new_app():
    at = AppTest.from_file(APP, default_timeout=180)
    at.run()
    return at


def no_exception(at):
    assert not at.exception, [e.value for e in at.exception]


def texts(elements):
    return " ".join(str(e.value) for e in elements)


@pytest.fixture(scope="module")
def solved():
    at = new_app()
    no_exception(at)
    for key in ("btn_m1", "btn_m2", "btn_m3", "btn_m4"):
        at.button(key=key).click().run()
        no_exception(at)
        assert not at.error, texts(at.error)
    return at


def test_initial_render_uses_sample_data():
    at = new_app()
    no_exception(at)
    assert at.checkbox(key="use_sample").value is True
    assert "Résolvez d'abord M1" in texts(at.info)
    # un δ par période du budget
    assert [w.key for w in at.number_input if w.key.startswith("w_m2_delta_")] == \
        ["w_m2_delta_0", "w_m2_delta_1", "w_m2_delta_2"]


def test_stage_by_stage_chain(solved):
    labels = {m.label: m.value for m in solved.metric}
    assert labels["Profit"] == "93 310 000 TND"
    assert labels["Profit M1"] == "93,3 M TND"
    assert labels["Taux de service M4"].endswith("%")
    assert not solved.warning


def test_widget_change_marks_results_stale(solved):
    solved.number_input(key="w_m1_rho").set_value(500.0).run()
    no_exception(solved)
    assert "Résultats obsolètes" in texts(solved.warning)
    solved.number_input(key="w_m2_delta_2").set_value(0.006).run()
    no_exception(solved)
    solved.button(key="btn_chain").click().run()
    no_exception(solved)
    assert not solved.warning
    assert {m.label: m.value for m in solved.metric}["Profit"] != "93 310 000 TND"


def test_m4_custom_failure_and_periods(solved):
    solved.radio(key="w_m4_mode").set_value("Panne personnalisée").run()
    solved.multiselect(key="w_m4_links").set_value(["CORE – S2"]).run()
    solved.multiselect(key="w_m4_nodes").set_value(["S1"]).run()
    solved.selectbox(key="w_m4_period").set_value(2).run()
    assert "Résultats obsolètes" in texts(solved.warning)
    solved.button(key="btn_m4").click().run()
    no_exception(solved)
    assert not solved.warning
    solved.selectbox(key="w_m3_period").set_value(1).run()
    solved.selectbox(key="w_m2_period").set_value(1).run()
    no_exception(solved)


def test_scenarios_and_sensitivity():
    at = new_app()
    at.multiselect(key="w_scen_pick").set_value(["base", "demande_+30%", "budget_-20%",
                                                 "panne_lien_S4_CORE"]).run()
    at.button(key="btn_scen").click().run()
    no_exception(at)
    at.selectbox(key="w_scen_kpi").set_value("taux_service_M4").run()
    at.selectbox(key="w_scen_detail").set_value("budget_-20%").run()
    no_exception(at)
    assert "infaisable" in texts(at.error)              # le scénario infaisable est expliqué
    at.button(key="btn_sens").click().run()
    no_exception(at)
    assert any(c.key == "ch_sens_unserved" for c in at.get("plotly_chart")) or len(at.get("plotly_chart")) > 0


def test_infeasible_m1_is_explained_in_french():
    at = new_app()
    at.slider(key="w_m1_min_cov").set_value(1.0).run()
    at.number_input(key="w_m1_radius_km").set_value(1.0).run()
    at.button(key="btn_m1").click().run()
    no_exception(at)
    assert "M1 infaisable" in texts(at.error)
    assert "Couverture maximale atteignable" in texts(at.info)
    at.button(key="btn_chain").click().run()
    no_exception(at)


def test_infeasible_m2_is_explained():
    at = new_app()
    at.slider(key="w_m2_max_unserved_share").set_value(0.0).run()
    at.number_input(key="w_m2_delta_2").set_value(0.05).run()
    at.button(key="btn_chain").click().run()
    no_exception(at)
    assert "M2 infaisable" in texts(at.error)


def test_bad_core_node_is_reported():
    at = new_app()
    at.text_input(key="w_m3_core").set_value("HUB").run()
    at.button(key="btn_chain").click().run()
    no_exception(at)
    assert "nœud cœur « HUB »" in texts(at.error)


def test_without_sample_waits_for_uploads():
    at = new_app()
    at.button(key="btn_chain").click().run()
    at.checkbox(key="use_sample").uncheck().run()
    no_exception(at)
    assert "Fournissez au minimum" in texts(at.info)
    assert all(r is None for r in at.session_state["res"].values())
    at.checkbox(key="use_sample").check().run()
    no_exception(at)
