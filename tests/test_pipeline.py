"""Chaîne M1 -> M2 -> M3 -> M4 sur les données d'exemple."""
import pandas as pd
import pytest

import loader
import pipeline
from modules import m1_placement, m2_spectrum


@pytest.fixture(scope="module")
def chain():
    data, params = pipeline.load_data()
    return data, params, pipeline.run(params, data)


def is_original_sample(data):
    return (list(data["sites"].index) == ["S1", "S2", "S3", "S4"] and len(data["zones"]) == 9
            and list(data["budget"].index) == [1, 2, 3])


def test_all_stages_ok(chain):
    _, _, res = chain
    for stage in pipeline.STAGES:
        assert pipeline.is_ok(res[stage]), (stage, res[stage].get("status"), res[stage].get("message"))


def test_handoffs_consistent(chain):
    data, params, res = chain
    r1, r2, r3, r4 = (res[s] for s in pipeline.STAGES)
    T = r1["periods"]
    # M1 -> M2 : M2 ne charge que des sites ouverts
    assert set(r2["periods"]) == set(T)
    for (k, t) in r2["load"]:
        assert k in r1["open_sites"][t]
    # M2 -> M3 : mêmes périodes, flot conservé (trafic écoulé + perdu = charge)
    liens = r3["liens"]
    assert set(liens["periode"]) == set(T)
    core = params["m3"]["core"]
    for t in T:
        into_core = liens[(liens["periode"] == t) & (liens["destination"] == core)]["flot"].sum()
        lost = sum(v for (k, tt), v in r3["perte"].items() if tt == t)
        load = sum(L for (k, tt), L in r2["load"].items() if tt == t)
        assert into_core + lost == pytest.approx(load, rel=1e-6, abs=1e-6)
    # M3 -> M4 : charges de la dernière période, clés de liens non orientées
    inputs = pipeline.m4_inputs(data, r1, r2, r3)
    assert set(inputs["loads"]) == set(r1["open_sites"][T[-1]])
    assert all(k == tuple(sorted(k)) for k in inputs["utilization"])
    assert r4["period"] == T[-1]
    assert set(r4["apres"]["sites"]["site"]) == set(inputs["loads"])
    assert {"avant", "apres", "comparaison"} <= set(r4)


def test_m1_new_keys(chain):
    _, _, res = chain
    r1 = res["m1"]
    T = r1["periods"]
    assert r1["revenue"] - r1["build_cost_total"] - r1["operating_cost_total"] == pytest.approx(r1["profit"])
    assert sorted(s for t in T for s in r1["built"][t]) == sorted(r1["open_sites"][T[-1]])
    assert r1["coverage_rate"][T[-1]] == pytest.approx(r1["coverage_ratio"])


def test_m1_regression_original_sample():
    data, params = pipeline.load_data()
    if not is_original_sample(data):
        pytest.skip("data/ ne contient plus l'échantillon d'origine (4 sites / 9 zones)")
    r1 = m1_placement.solve(data["sites"], data["zones"], data["budget"],
                            {"rho": 120.0, "radius_km": 5.0, "min_cov": 0.9})
    assert r1["profit"] == pytest.approx(13_630_000)
    assert r1["built"] == {1: ["S4"], 2: ["S2"], 3: ["S1"]}
    assert r1["coverage_rate"][3] == pytest.approx(0.9166, abs=1e-3)


def test_m2_sanity(chain):
    """Anciennes vérifications de testing.py."""
    data, _, res = chain
    r1, r2 = res["m1"], res["m2"]
    frames = m2_spectrum.to_frames(r2, data)
    ba = frames["band_alloc"]
    assert (ba["mhz"] <= ba["mhz_max"] + 1e-6).all()
    sp = frames["spectrum"]
    assert (sp["used_mhz"] <= sp["available_mhz"] + 1e-6).all()
    zs = frames["zone_service"]
    assert ((zs["served_mbps"] + zs["unserved_mbps"] - zs["demand_mbps"]).abs() < 1e-4).all()
    for (k, z, b, t) in r2["flows"]:
        assert k in r1["open_sites"][t] and z in r1["covered_zones"][t] and r1["coverage"][k, z]


def test_failure_scenario_reroutes(chain):
    data, params, res = chain
    p = loader.merge_params(params, {"m4": {"failed_links": [["S4", "CORE"]]}})
    r4 = pipeline.run_m4(data, p, res["m1"], res["m2"], res["m3"])
    assert pipeline.is_ok(r4)
    assert r4["comparaison"]["impacte"].any()
    down = r4["apres"]["links"].set_index("lien")
    assert down.loc["CORE-S4", "en_panne"]


def test_is_ok_vocabularies():
    assert pipeline.is_ok({"status": "ok"}) and pipeline.is_ok({"status": "OPTIMAL"})
    assert pipeline.is_ok({"status": "optimal"})
    assert pipeline.is_ok({"status": "time_limit", "objective": 3.0})
    assert not pipeline.is_ok({"status": "time_limit", "objective": None})
    for bad in ("no_solution", "INFEASIBLE", "NO_INPUT", "infaisable", "infeasible", "erreur"):
        assert not pipeline.is_ok({"status": bad})
    assert not pipeline.is_ok(None)
    assert pipeline.is_ok({"avant": {"status": "optimal"}, "apres": {"status": "optimal"}})
    assert not pipeline.is_ok({"avant": {"status": "optimal"}, "apres": None})


def test_run_stops_at_failing_stage():
    data, params = pipeline.load_data()
    p = loader.merge_params(params, {"m1": {"min_cov": 1.0, "radius_km": 0.5}})
    res = pipeline.run(p, data)
    assert not pipeline.is_ok(res["m1"]) and res["m2"] is None and res["m4"] is None


def test_run_records_validation_errors():
    data, params = pipeline.load_data()
    p = loader.merge_params(params, {"m2": {"delta": [0.1]}})          # mauvaise longueur
    res = pipeline.run(p, data)
    assert pipeline.is_ok(res["m1"])
    assert res["m2"]["status"] == "erreur" and "delta" in res["m2"]["message"]
    assert res["m3"] is None


def test_stale_fingerprint(chain):
    data, params, res = chain
    assert not pipeline.is_stale(res["m2"], data, params, "m2")
    p = loader.merge_params(params, {"m1": {"rho": 1.0}})
    assert pipeline.is_stale(res["m2"], data, p, "m2")                 # amont modifié
    p = loader.merge_params(params, {"m4": {"beta": 3.0}})
    assert not pipeline.is_stale(res["m2"], data, p, "m2")             # aval sans effet
    d2 = {**data, "budget": data["budget"] * 2}
    assert pipeline.is_stale(res["m1"], d2, params, "m1")


def test_max_coverage_helper():
    data, _ = pipeline.load_data()
    r = m1_placement.max_coverage(data["sites"], data["zones"], data["budget"], {"radius_km": 5.0})
    assert r["status"] == "ok" and 0.9 <= r["coverage_rate"] <= 1.0
