"""Export Excel global et par module."""
import pandas as pd

import export
import pipeline
import scenarios


def test_export_all_sheets():
    data, params = pipeline.load_data()
    res = pipeline.run(params, data)
    table, _ = scenarios.run_scenarios({"base": {}}, data, params)
    buf = export.export_all(res, data, {"table": table})
    sheets = pd.read_excel(buf, sheet_name=None)
    for name in ("m1_calendrier", "m1_couverture", "m2_kpi", "m2_site_load", "m3_liens", "m4_sites_apres",
                 "m4_liens_apres", "scenarios"):
        assert name in sheets, name
    assert sheets["m1_calendrier"]["construit"].sum() == 3


def test_export_without_results():
    data, _ = pipeline.load_data()
    sheets = pd.read_excel(export.export_all({}, data), sheet_name=None)
    assert list(sheets) == ["vide"]


def test_sheet_names_are_valid_and_unique():
    long = "x" * 40
    frames = {long: pd.DataFrame({"a": [1]}), long + "y": pd.DataFrame({"a": [2]}), "a/b": pd.DataFrame()}
    sheets = pd.read_excel(export.frames_to_excel(frames), sheet_name=None)
    assert len(sheets) == 3 and all(len(n) <= 31 for n in sheets) and "a_b" in sheets
