"""Moteur de scénarios : surcharges, KPI, continuation après échec."""
import pytest

import pipeline
import scenarios


@pytest.fixture(scope="module")
def base():
    return pipeline.load_data()


def test_run_three_scenarios_end_to_end(base):
    data, params = base
    sc = scenarios.load_scenarios()
    pick = {k: sc[k] for k in ("base", "demande_+30%", "panne_lien_S4_CORE", "budget_-20%")}
    seen = []
    table, details = scenarios.run_scenarios(pick, data, params, progress=lambda i, n, name: seen.append(name))
    assert list(table.index) == list(pick)
    assert seen[-1] == "fin"
    assert table.loc["base", "statut_M4"] == "ok"
    assert table.loc["base", "couverture_finale"] >= 0.9
    assert table.loc["demande_+30%", "non_servi_mbps"] > table.loc["base", "non_servi_mbps"]
    assert table.loc["panne_lien_S4_CORE", "sites_impactes_M4"] >= 1
    # un scénario infaisable ne bloque pas les autres
    assert table.loc["budget_-20%", "statut_M1"] != "ok"
    assert table.loc["budget_-20%", "statut_M2"] == "non lancé"
    assert details["base"]["params"]["m1"]["time_limit"] <= scenarios.M1_TIME_CAP


def test_scale_is_relative_to_base(base):
    data, params = base
    _, p = scenarios.apply_scenario(data, {"scale": {"m1.rho": 0.5, "m2.delta": 2}}, params)
    assert p["m1"]["rho"] == pytest.approx(params["m1"]["rho"] * 0.5)
    assert p["m2"]["delta"] == pytest.approx([2 * v for v in params["m2"]["delta"]])
    assert params["m1"]["rho"] == 600.0                                # base intacte


def test_delta_factor_and_overrides(base):
    data, params = base
    _, p = scenarios.apply_scenario(data, {"delta_factor": 1.5, "m4": {"failed_nodes": ["S3"]}}, params)
    assert p["m2"]["delta"] == pytest.approx([1.5 * v for v in params["m2"]["delta"]])
    assert p["m4"]["failed_nodes"] == ["S3"]


def test_multiply_links_and_remove_sites(base):
    data, params = base
    d, _ = scenarios.apply_scenario(data, {"multiply": {"links.cout_unitaire": 2, "budget": 0.5},
                                           "remove_sites": ["S4"], "drop_bands": ["B3500"]}, params)
    assert d["links"]["cout_unitaire"].sum() == pytest.approx(2 * data["links"]
                                                              .loc[lambda x: (x.origine != "S4") & (x.destination != "S4"),
                                                                   "cout_unitaire"].sum())
    assert "S4" not in set(d["links"]["origine"]) | set(d["links"]["destination"])
    assert "S4" not in d["dist"].index and "B3500" not in d["bands"].index
    assert d["budget"].sum() == pytest.approx(data["budget"].sum() / 2)
    assert "S4" in data["sites"].index                                   # données de base intactes


def test_bad_scenario_does_not_crash(base):
    data, params = base
    table, _ = scenarios.run_scenarios({"cassé": {"multiply": {"sans_point": 2}}, "base": {}}, data, params)
    assert table.loc["cassé", "statut_M1"] == "erreur"
    assert table.loc["base", "statut_M1"] == "ok"


def test_spectrum_sensitivity(base):
    data, params = base
    df = scenarios.spectrum_sensitivity([0.8, 1.0, 1.2], data, None, params)
    assert list(df["statut"]) == ["OPTIMAL"] * 3
    assert df["non_servi_mbps"].is_monotonic_decreasing
