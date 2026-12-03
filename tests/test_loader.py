"""Validation des fichiers chargés (chemins et objets fichier façon Streamlit UploadedFile)."""
import io
import json

import pandas as pd
import pytest

import loader

SITES = "id,name,lat,lon,prix_construction,prix_operation,prix_mhz\nS1,a,36.8,10.1,100,10,5\nS2,b,36.9,10.2,200,20,6\n"
ZONES = "id,name,lat,lon,population\nZ1,a,36.8,10.1,1000\nZ2,b,36.9,10.2,2000\n"
BUDGET = "period,budget\n2,500\n1,300\n"
BANDS = ("id,frequence_mhz,largeur_totale,largeur_max_site,eta_max,portee_rel,coef_prix\n"
         "B700,700,30,10,1.5,1.0,1.5\nB3500,3500,120,60,6.0,0.3,0.4\n")
SPECTRUM = "bande,period,largeur_totale\nB700,1,30\nB700,2,20\n"
LINKS = ("origine,destination,capacite,capacite_amelioration,cout_unitaire,cout_amelioration\n"
         "S1,CORE,300,200,2.0,400000\nS2,S1,200,100,1.0,100000\n")


def upload(text, name):
    """Imite un UploadedFile : flux binaire + attribut .name."""
    f = io.BytesIO(text.encode("utf-8") if isinstance(text, str) else text)
    f.name = name
    return f


def xlsx_upload(df, name):
    buf = io.BytesIO()
    df.to_excel(buf, index=False)
    buf.seek(0)
    buf.name = name
    return buf


# --- lecteurs individuels -------------------------------------------------------------
def test_csv_uploads_all_tables():
    sites = loader.load_sites(upload(SITES, "sites.csv"))
    assert list(sites.index) == ["S1", "S2"] and sites.loc["S2", "prix_mhz"] == 6
    assert loader.load_zones(upload(ZONES, "zones.csv"))["population"].sum() == 3000
    budget = loader.load_budget(upload(BUDGET, "budget.csv"))
    assert list(budget.index) == [1, 2]                  # trié par période
    assert list(loader.load_bands(upload(BANDS, "bands.csv")).index) == ["B700", "B3500"]
    assert len(loader.load_spectrum(upload(SPECTRUM, "spectrum.csv"))) == 2
    links = loader.load_links(upload(LINKS, "links.csv"))
    assert set(links["origine"]) == {"S1", "S2"}


def test_xlsx_upload_detected_by_name():
    df = pd.DataFrame({"period": [1, 2, 3], "budget": [1e6, 2e6, 3e6]})
    budget = loader.load_budget(xlsx_upload(df, "budget.xlsx"))
    assert budget.loc[3] == 3e6


def test_upload_can_be_read_twice():
    f = upload(SITES, "sites.csv")       # Streamlit relit le même objet à chaque rerun
    loader.load_sites(f)
    assert len(loader.load_sites(f)) == 2


@pytest.mark.parametrize("text, fragment", [
    ("id,lat,lon,prix_construction\nS1,1,2,3\n", "manquante"),
    ("id,lat,lon,prix_construction,prix_operation\n", "vide"),
    ("id,lat,lon,prix_construction,prix_operation\nS1,abc,2,3,4\n", "« lat » non numérique"),
    ("id,lat,lon,prix_construction,prix_operation\nS1,1,2,-3,4\n", "négatives"),
    ("id,lat,lon,prix_construction,prix_operation\nS1,1,2,3,4\nS1,1,2,3,4\n", "en double"),
    ("id,lat,lon,prix_construction,prix_operation,prix_mhz\nS1,1,2,3,4,x\n", "« prix_mhz » non numérique"),
])
def test_sites_errors(text, fragment):
    with pytest.raises(ValueError, match=fragment) as e:
        loader.load_sites(upload(text, "mes_sites.csv"))
    assert "mes_sites.csv" in str(e.value)               # le message nomme le fichier


def test_empty_file():
    with pytest.raises(ValueError, match="vide"):
        loader.load_zones(upload("", "zones.csv"))


def test_negative_population_and_capacity():
    with pytest.raises(ValueError, match="population"):
        loader.load_zones(upload("id,lat,lon,population\nZ1,1,2,-5\n", "zones.csv"))
    with pytest.raises(ValueError, match="capacite"):
        loader.load_links(upload(LINKS.replace("300,200", "-300,200"), "links.csv"))


def test_budget_period_not_sortable():
    with pytest.raises(ValueError, match="périodes"):
        loader.load_budget(upload("period,budget\n1,10\nA,20\n", "budget.csv"))


def test_bands_invalid_reach():
    with pytest.raises(ValueError, match="portee_rel"):
        loader.load_bands(upload(BANDS.replace("1.5,1.0,1.5", "1.5,0,1.5"), "bands.csv"))


def test_unreadable_file():
    with pytest.raises(ValueError, match="impossible de lire"):
        loader.load_budget(upload(b"\x00\x01garbage", "budget.xlsx"))


def test_missing_path():
    with pytest.raises(ValueError, match="introuvable"):
        loader.load_sites("n_existe_pas.csv")


# --- JSON ------------------------------------------------------------------------------
def test_params_json_merge_and_errors():
    p = loader.load_params(upload(json.dumps({"m1": {"rho": 50}}), "params.json"))
    assert p["m1"]["rho"] == 50 and p["m1"]["radius_km"] == 5.0      # fusion avec les défauts
    assert p["m4"]["penalty"] == 1e6 and p["m3"]["core"] == "CORE"
    with pytest.raises(ValueError, match="JSON invalide"):
        loader.load_params(upload("{pas du json", "params.json"))
    with pytest.raises(ValueError, match="section « m2 »"):
        loader.load_params(upload(json.dumps({"m2": [1, 2]}), "params.json"))


def test_scenarios_json():
    sc = loader.load_scenarios(upload(json.dumps({"a": {"delta_factor": 2}}), "scenarios.json"))
    assert sc["a"]["delta_factor"] == 2
    with pytest.raises(ValueError, match="doit être un objet"):
        loader.load_scenarios(upload(json.dumps({"a": 3}), "scenarios.json"))
    assert "base" in loader.load_m4_scenarios(loader.SAMPLE_FILES["m4_scenarios"])


def test_fit_delta():
    assert loader.fit_delta([1, 2, 3], 3) == ([1.0, 2.0, 3.0], False)
    assert loader.fit_delta([1, 2], 4) == ([1.0, 2.0, 2.0, 2.0], True)
    assert loader.fit_delta([1, 2, 3], 2) == ([1.0, 2.0], True)


# --- jeu complet et validations par module -------------------------------------------
def full_sources(**over):
    src = {"sites": upload(SITES, "sites.csv"), "zones": upload(ZONES, "zones.csv"),
           "budget": upload(BUDGET, "budget.csv"), "bands": upload(BANDS, "bands.csv"),
           "spectrum": upload(SPECTRUM, "spectrum.csv"), "links": upload(LINKS, "links.csv")}
    src.update(over)
    return src


def test_load_all_uploads():
    data, report = loader.load_all(full_sources())
    assert all(v == "ok" for v in report.values())
    assert data["dist"].shape == (2, 2) and data["dist"].loc["S1", "Z1"] == pytest.approx(0, abs=1e-9)
    assert data["network"]["core"] == "CORE"
    assert data["network"]["core_lat"] == pytest.approx(36.85)      # centroïde des sites


def test_load_all_non_strict_reports_errors():
    data, report = loader.load_all(full_sources(links=upload("a,b\n1,2\n", "links.csv"), spectrum=None),
                                   strict=False)
    assert report["sites"] == "ok"
    assert "links.csv" in report["links"] and data["links"] is None
    assert report["spectrum"] == "absent"
    with pytest.raises(ValueError):
        loader.load_all(full_sources(links=upload("a,b\n1,2\n", "links.csv")))


def test_load_all_sample():
    data, report = loader.load_all(sample=True)
    assert report == {t: "ok" for t in report}
    assert len(data["sites"]) == 4 and len(data["zones"]) == 9


def test_module_checks():
    data, _ = loader.load_all(full_sources())
    loader.check_m1(data)
    loader.check_m2(data, 2, [0.1, 0.2])
    with pytest.raises(ValueError, match="delta doit contenir 2"):
        loader.check_m2(data, 2, [0.1, 0.2, 0.3])
    with pytest.raises(ValueError, match="prix_mhz"):
        loader.check_m2({**data, "sites": data["sites"].drop(columns="prix_mhz")})
    with pytest.raises(ValueError, match="bandes|bands"):
        loader.check_m2({**data, "bands": None})
    loader.check_links(data, "CORE")
    with pytest.raises(ValueError, match="nœud cœur"):
        loader.check_links(data, "HUB")
    with pytest.raises(ValueError, match="absent"):
        loader.check_links({**data, "sites": data["sites"].drop(index="S2")}, "CORE")
    with pytest.raises(ValueError, match="manquant"):
        loader.check_links({**data, "links": None}, "CORE")
    with pytest.raises(ValueError, match="M1"):
        loader.check_m1({**data, "budget": None})


def test_check_m2_unknown_band_in_spectrum():
    data, _ = loader.load_all(full_sources(spectrum=upload("bande,period,largeur_totale\nB999,1,3\n",
                                                           "spectrum.csv")))
    with pytest.raises(ValueError, match="B999"):
        loader.check_m2(data)
