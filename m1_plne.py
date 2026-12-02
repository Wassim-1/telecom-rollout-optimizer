import numpy as np
import pandas as pd
import gurobipy as gp
from gurobipy import GRB

# --- load ---
sites  = pd.read_csv("data/sites.csv").set_index("id")     # lat, lon, prix_construction, prix_operation
zones  = pd.read_csv("data/zones.csv").set_index("id")     # lat, lon, population
budget = pd.read_excel("data/budget.xlsx").set_index("period")["budget"]

rho, radius_km, min_cov = 120.0, 5.0, 0.9             #parametre input: prix par habitant, rayon de couverture, couverture minimale

K, Z, T = list(sites.index), list(zones.index), list(budget.index)
f, o, p = sites["prix_construction"], sites["prix_operation"], zones["population"]

# Calcule de distance entre deux points geographiques (lat, lon) en km
# On utilise la formule de Haversine pour calculer la distance entre deux points sur la surface de la Terre.
# d=r*teta, où r est le rayon de la Terre (environ 6371 km) et theta est l'angle entre les deux points en radians.
# d=r*arccos(sin(lat1)*sin(lat2)+cos(lat1)*cos(lat2)*cos(lon2-lon1))
def dist_km(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    h = np.sin((lat2-lat1)/2)**2 + np.cos(lat1)*np.cos(lat2)*np.sin((lon2-lon1)/2)**2
    return 6371 * 2 * np.arcsin(np.sqrt(h))

a = {(k, z): dist_km(sites.lat[k], sites.lon[k], zones.lat[z], zones.lon[z]) <= radius_km
     for k in K for z in Z}

# --- model ---
m = gp.Model("placement")
y = m.addVars(K, T, vtype=GRB.BINARY)
b = m.addVars(K, T, vtype=GRB.BINARY)
c = m.addVars(Z, T, vtype=GRB.BINARY)

m.setObjective(
    gp.quicksum(rho * p[z] * c[z, t] for z in Z for t in T)
    - gp.quicksum(f[k] * b[k, t] for k in K for t in T)
    - gp.quicksum(o[k] * y[k, t] for k in K for t in T),
    GRB.MAXIMIZE)

for k in K:
    for i, t in enumerate(T):
        prev = y[k, T[i-1]] if i > 0 else 0           # y_{k,0} = 0
        m.addConstr(y[k, t] == prev + b[k, t])

m.addConstrs(c[z, t] <= gp.quicksum(y[k, t] for k in K if a[k, z]) for z in Z for t in T)
m.addConstrs(gp.quicksum(f[k] * b[k, t] for k in K) <= budget[t] for t in T)
m.addConstr(gp.quicksum(p[z] * c[z, T[-1]] for z in Z) >= min_cov * p.sum())

m.Params.TimeLimit = 20
m.optimize()
if m.SolCount:
    print("Profit:", m.ObjVal)
    for t in T:
        print(t, "built:", [k for k in K if b[k, t].X > 0.5],
              "covered pop:", sum(p[z] for z in Z if c[z, t].X > 0.5))