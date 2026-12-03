"""Tests de M2 sur des instances minuscules dont la solution se calcule à la main.

Lancer depuis la racine du projet :  python -m pytest   (ou python -m unittest discover -s tests -v)

Toutes les instances : un seul site S, une seule période, rayon R = 5 km,
eta_edge = 0.3, prix de base du site pi = 100 par MHz, pénalité M = 1e5.
L'efficacité vaut eta_max * (1 - 0.7 * d / portée).
"""
import unittest

import pandas as pd

from modules import m2_spectrum

R = 5.0
PI = 100.0
M = 1e5


def instance(zones, bands, W=None, w_max=None):
    """zones : {nom: (distance_km, population)} ; bands : {nom: (eta_max, portee_rel, coef_prix)}.

    Construit data et un faux résultat de M1 (le site S est ouvert, toutes les zones couvertes).
    """
    sites = pd.DataFrame({"lat": [0.0], "lon": [0.0], "prix_mhz": [PI]}, index=pd.Index(["S"], name="id"))
    zdf = pd.DataFrame({"lat": 0.0, "lon": 0.0, "population": [p for _, p in zones.values()]},
                       index=pd.Index(list(zones), name="id"))
    bdf = pd.DataFrame(
        {"eta_max": [v[0] for v in bands.values()],
         "portee_rel": [v[1] for v in bands.values()],
         "coef_prix": [v[2] for v in bands.values()],
         "largeur_totale": [W if W is not None else 1000.0] * len(bands),
         "largeur_max_site": [w_max if w_max is not None else 1000.0] * len(bands)},
        index=pd.Index(list(bands), name="id"))
    dist = pd.DataFrame([[d for d, _ in zones.values()]], index=["S"], columns=list(zones))
    data = {"sites": sites, "zones": zdf, "bands": bdf, "dist": dist, "spectrum": None}
    m1 = {"periods": [1], "params": {"radius_km": R},
          "coverage": {("S", z): True for z in zones},
          "open_sites": {1: ["S"]}, "covered_zones": {1: list(zones)}}
    return data, m1


def solve(data, m1, **params):
    return m2_spectrum.solve({"delta": [0.01], "penalty": M, **params}, data, m1)


class SingleBand(unittest.TestCase):
    # Zone A au pied du site (d = 0) : eta = 5 Mbps/MHz. Demande = 1000 hab x 0.01 = 10 Mbps.
    BANDS = {"B": (5.0, 1.0, 1.0)}

    def test_enough_spectrum(self):
        # Besoin : 10 / 5 = 2 MHz ; coût = 2 x 100 = 200 ; rien de perdu ; prix fantôme nul.
        r = solve(*instance({"A": (0.0, 1000)}, self.BANDS))
        self.assertEqual(r["status"], "OPTIMAL")
        self.assertAlmostEqual(r["band"]["S", "B", 1], 2.0, places=6)
        self.assertAlmostEqual(r["cost"], 200.0, places=4)
        self.assertAlmostEqual(r["total_unserved"][1], 0.0, places=6)
        self.assertAlmostEqual(r["mhz_shadow_price"]["B", 1], 0.0, places=6)
        self.assertAlmostEqual(r["load"]["S", 1], 10.0, places=6)

    def test_total_spectrum_binding(self):
        # W = 1 MHz : on sert 1 x 5 = 5 Mbps, 5 Mbps perdus.
        # Coût = 1 x 100 + 1e5 x 5 = 500 100.
        # Prix fantôme de W : 1 MHz de plus sert 5 Mbps (gain 5 x 1e5) et coûte 100 -> 499 900.
        r = solve(*instance({"A": (0.0, 1000)}, self.BANDS, W=1.0))
        self.assertAlmostEqual(r["total_unserved"][1], 5.0, places=6)
        self.assertAlmostEqual(r["cost"], 500_100.0, places=2)
        self.assertAlmostEqual(r["mhz_shadow_price"]["B", 1], 499_900.0, places=2)

    def test_site_cap_binding(self):
        # Même perte avec w_max = 1 MHz par site, mais c'est la limite du site qui bloque :
        # la largeur totale W n'est pas saturée, donc son prix fantôme est nul.
        r = solve(*instance({"A": (0.0, 1000)}, self.BANDS, w_max=1.0))
        self.assertAlmostEqual(r["total_unserved"][1], 5.0, places=6)
        self.assertAlmostEqual(r["mhz_shadow_price"]["B", 1], 0.0, places=6)

    def test_efficiency_decreases_with_distance(self):
        # Zone au bord de la cellule (d = R) : eta = 5 x 0.3 = 1.5 -> 10 / 1.5 = 6.667 MHz.
        r = solve(*instance({"A": (R, 1000)}, self.BANDS))
        self.assertAlmostEqual(r["band"]["S", "B", 1], 10 / 1.5, places=6)


class TwoBands(unittest.TestCase):
    # HIGH : eta_max 10, portée 0.5 R = 2.5 km, coef 0.5 (prix 50/MHz)
    # LOW  : eta_max 2,  portée R = 5 km,     coef 1.0 (prix 100/MHz)
    BANDS = {"HIGH": (10.0, 0.5, 0.5), "LOW": (2.0, 1.0, 1.0)}

    def test_band_choice_and_reach(self):
        # Zone A (d = 0)   : HIGH, eta 10 -> 1 MHz x 50 = 50 (LOW coûterait 10/2 x 100 = 500).
        # Zone B (d = 4 km) : hors de portée de HIGH ; LOW, eta = 2(1 - 0.7 x 4/5) = 0.88
        #                     -> 10 / 0.88 = 11.3636 MHz x 100 = 1136.36.
        r = solve(*instance({"A": (0.0, 1000), "B": (4.0, 1000)}, self.BANDS))
        self.assertAlmostEqual(r["band"]["S", "HIGH", 1], 1.0, places=6)
        self.assertAlmostEqual(r["band"]["S", "LOW", 1], 10 / 0.88, places=4)
        self.assertAlmostEqual(r["cost"], 50 + 1000 / 0.88, places=2)
        self.assertNotIn(("S", "B", "HIGH", 1), r["flows"])     # arc hors portée inexistant


class Fairness(unittest.TestCase):
    # Une bande, W = 2 MHz. Zone A (d = 0, eta 5) et zone B (d = R, eta 1.5), 10 Mbps chacune.
    BANDS = {"B": (5.0, 1.0, 1.0)}
    ZONES = {"A": (0.0, 1000), "B": (R, 1000)}

    def test_without_fairness_sacrifices_far_zone(self):
        # Tout le spectre va à A (meilleure efficacité) : A servie à 100 %, B perdue à 100 %.
        r = solve(*instance(self.ZONES, self.BANDS, W=2.0))
        self.assertAlmostEqual(r["unserved"].get(("A", 1), 0.0), 0.0, places=6)
        self.assertAlmostEqual(r["unserved"]["B", 1], 10.0, places=6)
        self.assertAlmostEqual(r["worst_unserved_share"][1], 1.0, places=6)

    def test_fairness_equalises_shares(self):
        # Avec F très grand, même part non servie u pour A et B :
        # (1 - u) x (10/5 + 10/1.5) = 2  ->  1 - u = 2 / 8.6667 = 0.2308  ->  u = 0.7692.
        r = solve(*instance(self.ZONES, self.BANDS, W=2.0), fairness_weight=1e9)
        u = 1 - 2 / (10 / 5 + 10 / 1.5)
        self.assertAlmostEqual(r["worst_unserved_share"][1], u, places=4)
        self.assertAlmostEqual(r["unserved"]["A", 1] / 10, u, places=4)
        self.assertAlmostEqual(r["unserved"]["B", 1] / 10, u, places=4)

    def test_min_service_infeasible(self):
        # gamma = 0.5 exige 5 Mbps par zone : 5/5 + 5/1.5 = 4.33 MHz > 2 MHz -> infaisable.
        r = solve(*instance(self.ZONES, self.BANDS, W=2.0), max_unserved_share=0.5)
        self.assertEqual(r["status"], "INFEASIBLE")

    def test_min_service_feasible(self):
        # gamma = 0.8 exige 2 Mbps par zone : 2/5 + 2/1.5 = 1.73 MHz <= 2 MHz -> faisable,
        # et aucune zone ne perd plus de 80 %.
        r = solve(*instance(self.ZONES, self.BANDS, W=2.0), max_unserved_share=0.8)
        self.assertEqual(r["status"], "OPTIMAL")
        self.assertLessEqual(r["worst_unserved_share"][1], 0.8 + 1e-6)


class Interface(unittest.TestCase):
    def test_no_input_when_m1_failed(self):
        data, _ = instance({"A": (0.0, 1000)}, {"B": (5.0, 1.0, 1.0)})
        r = m2_spectrum.solve({"delta": [0.01]}, data, {"status": "INFEASIBLE"})
        self.assertEqual(r["status"], "NO_INPUT")
        self.assertEqual(m2_spectrum.to_frames(r, data), {})

    def test_band_without_full_reach_rejected(self):
        data, m1 = instance({"A": (0.0, 1000)}, {"B": (5.0, 0.5, 1.0)})
        with self.assertRaises(ValueError):
            solve(data, m1)

    def test_to_frames_consistent(self):
        data, m1 = instance({"A": (0.0, 1000), "B": (4.0, 1000)}, TwoBands.BANDS)
        r = solve(data, m1)
        f = m2_spectrum.to_frames(r, data)
        self.assertAlmostEqual(f["kpi"]["spectrum_cost"].sum(), r["spectrum_cost"], places=4)
        self.assertAlmostEqual(f["flows"]["mbps"].sum(), f["zone_service"]["served_mbps"].sum(), places=6)
        self.assertAlmostEqual(f["site_load"]["load_mbps"].sum(), 20.0, places=6)


class Pipeline(unittest.TestCase):
    """Non-régression sur les données du dépôt (data/)."""

    @classmethod
    def setUpClass(cls):
        import loader
        import pipeline
        data, params = pipeline.load_data()
        # Valeurs de référence calculées avec rho = 120 (la base de l'interface est 600)
        cls.res = pipeline.run(loader.merge_params(params, {"m1": {"rho": 120.0}}), data,
                               stages=("m1", "m2"))

    def test_m1_profit_unchanged(self):
        self.assertAlmostEqual(self.res["m1"]["profit"], 13_630_000, places=0)

    def test_m2_base_results(self):
        r2 = self.res["m2"]
        self.assertEqual(r2["status"], "OPTIMAL")
        self.assertAlmostEqual(r2["total_unserved"][3], 6.09, places=2)
        # charge transmise à M3 = demande servie
        for t in r2["periods"]:
            served = r2["total_demand"][t] - r2["total_unserved"][t]
            load = sum(L for (k, tt), L in r2["load"].items() if tt == t)
            self.assertAlmostEqual(load, served, places=6)


if __name__ == "__main__":
    unittest.main()
