import numpy as np
import pandas as pd
import gurobipy as gp
from gurobipy import GRB

# --- load ---
sites  = pd.read_csv("data/sites.csv").set_index("id")     # lat, lon, prix_construction, prix_operation
zones  = pd.read_csv("data/zones.csv").set_index("id")     # lat, lon, population
budget = pd.read_excel("data/budget.xlsx").set_index("period")["budget"]

rho, radius_km, min_cov = 120.0, 5.0, 0.9             #parametre input: prix par habitant, rayon de couverture, couverture minimale

site_ids, zone_ids, period_ids = list(sites.index), list(zones.index), list(budget.index)
build_cost, operation_cost, population = sites["prix_construction"], sites["prix_operation"], zones["population"]

# Calcule de distance entre deux points geographiques (lat, lon) en km
# On utilise la formule de Haversine pour calculer la distance entre deux points sur la surface de la Terre.
# Haversine: h = sin²(Δlat/2) + cos(lat1)·cos(lat2)·sin²(Δlon/2)
#            d = 2·r·arcsin(√h), with r = 6371 km (Earth's radius)
def dist_km(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    h = np.sin((lat2-lat1)/2)**2 + np.cos(lat1)*np.cos(lat2)*np.sin((lon2-lon1)/2)**2
    return 6371 * 2 * np.arcsin(np.sqrt(h))
#covers: dictionaire dont le clé est un tuple (k, z) et la valeur est un booléen indiquant si le site k couvre la zone z.
covers = {(site, zone): dist_km(sites.lat[site], sites.lon[site], zones.lat[zone], zones.lon[zone]) <= radius_km
     for site in site_ids for zone in zone_ids}

# --- model ---
m = gp.Model("placement")
is_open = m.addVars(site_ids, period_ids, vtype=GRB.BINARY)
is_built = m.addVars(site_ids, period_ids, vtype=GRB.BINARY)
is_covered = m.addVars(zone_ids, period_ids, vtype=GRB.BINARY)

m.setObjective(
    gp.quicksum(rho * population[zone] * is_covered[zone, period] for zone in zone_ids for period in period_ids)
    - gp.quicksum(build_cost[site] * is_built[site, period] for site in site_ids for period in period_ids)
    - gp.quicksum(operation_cost[site] * is_open[site, period] for site in site_ids for period in period_ids),
    GRB.MAXIMIZE)

for site in site_ids:
    for i, period in enumerate(period_ids):
        prev = is_open[site, period_ids[i-1]] if i > 0 else 0           # is_open_{site,0} = 0
        m.addConstr(is_open[site, period] == prev + is_built[site, period])

m.addConstrs(is_covered[zone, period] <= gp.quicksum(is_open[site, period] for site in site_ids if covers[site, zone]) for zone in zone_ids for period in period_ids)
m.addConstrs(gp.quicksum(build_cost[site] * is_built[site, period] for site in site_ids) <= budget[period] for period in period_ids)
m.addConstr(gp.quicksum(population[zone] * is_covered[zone, period_ids[-1]] for zone in zone_ids) >= min_cov * population.sum())

m.Params.TimeLimit = 20
m.optimize()
if m.SolCount:
    print("Profit:", m.ObjVal)
    for period in period_ids:
        print(period, "built:", [site for site in site_ids if is_built[site, period].X > 0.5],
              "covered pop:", sum(population[zone] for zone in zone_ids if is_covered[zone, period].X > 0.5))
else:
    print("No solution found", m.Status)
