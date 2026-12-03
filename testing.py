import pandas as pd
from loader import load_data
from modules.m1_placement import solve as m1_solve
from modules.m2_spectrum import solve as m2_solve, to_frames
import utils

sites, zones, budget = load_data()
m1 = m1_solve(sites, zones, budget, {"rho": 120.0, "radius_km": 5.0, "min_cov": 0.9})
assert m1["status"] == "ok"

bands = pd.read_csv("data/bands.csv").set_index("id")
dist = pd.DataFrame(
    [[utils.dist_km(sites.lat[s], sites.lon[s], zones.lat[z], zones.lon[z]) for z in zones.index]
     for s in sites.index],
    index=sites.index, columns=zones.index)

data = {"sites": sites, "zones": zones, "bands": bands, "dist": dist}
m2 = m2_solve({}, data, m1)
print(m2["status"], m2.get("cost"))
assert m2["status"] == "OPTIMAL", m2

# --- sanity checks ---
frames = to_frames(m2, data)

ba = frames["band_alloc"]
assert (ba["mhz"] <= ba["mhz_max"] + 1e-6).all(), "site band cap violated"

sp = frames["spectrum"]
assert (sp["used_mhz"] <= sp["available_mhz"] + 1e-6).all(), "total spectrum violated"

zs = frames["zone_service"]
assert ((zs["served_mbps"] + zs["unserved_mbps"] - zs["demand_mbps"]).abs() < 1e-4).all(), "demand balance broken"

for (k, z, b, t), v in m2["flows"].items():
    assert k in m1["open_sites"][t] and z in m1["covered_zones"][t], "flow on closed site/uncovered zone"
    assert m1["coverage"][k, z], "flow outside coverage"

for (k, t), L in m2["load"].items():
    flow_sum = sum(v for (kk, _, _, tt), v in m2["flows"].items() if kk == k and tt == t)
    assert abs(flow_sum - L) < 1e-4, "load mismatch"

print("All sanity checks passed")
print(frames["kpi"])