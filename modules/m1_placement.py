import gurobipy as gp
from gurobipy import GRB
import utils




def solve(sites, zones, budget, params):          #parametre input: prix par habitant, rayon de couverture, couverture minimale
    rho, radius_km, min_cov = params["rho"], params["radius_km"], params["min_cov"]

    site_ids, zone_ids, period_ids = list(sites.index), list(zones.index), list(budget.index)
    build_cost, operation_cost, population = sites["prix_construction"], sites["prix_operation"], zones["population"]

    # --- create coverage matrix ---
    covers = {(site, zone): utils.dist_km(sites.lat[site], sites.lon[site], zones.lat[zone], zones.lon[zone]) <= radius_km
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
            # Compute the previous period's open status
            prev = is_open[site, period_ids[i-1]] if i > 0 else 0           # is_open_{site,0} = 0
            m.addConstr(is_open[site, period] == prev + is_built[site, period])

    m.addConstrs(is_covered[zone, period] <= gp.quicksum(is_open[site, period] for site in site_ids if covers[site, zone]) for zone in zone_ids for period in period_ids)
    m.addConstrs(gp.quicksum(build_cost[site] * is_built[site, period] for site in site_ids) <= budget[period] for period in period_ids)
    m.addConstr(gp.quicksum(population[zone] * is_covered[zone, period_ids[-1]] for zone in zone_ids) >= min_cov * population.sum())

    m.Params.TimeLimit = 20
    m.optimize()
    final=period_ids[-1]
    covered_pop=gp.quicksum(population[zone] * is_covered[zone, final] for zone in zone_ids)
    total_pop=gp.quicksum(population[zone] for zone in zone_ids)
    if not m.SolCount:
        return {"status": "no_solution", "gurobi_status": int(m.Status)}

    covered_pop = {period: sum(population[zone] for zone in zone_ids
                               if is_covered[zone, period].X > 0.5)
                   for period in period_ids}
    periods = sorted(period_ids)
    # Get the list of open sites and covered zones for each period
    open_sites = {t: [s for s in site_ids if is_open[s, t].X > 0.5] for t in periods}
    covered_zones = {t: [z for z in zone_ids if is_covered[z, t].X > 0.5] for t in periods}
    return {
        "status": "ok",
        "gurobi_status": int(m.Status),
        "profit": m.ObjVal,
        "gap": m.MIPGap,
        "is_open":    {(s, p): is_open[s, p].X    for s in site_ids for p in period_ids},
        "is_built":   {(s, p): is_built[s, p].X   for s in site_ids for p in period_ids},
        "is_covered": {(z, p): is_covered[z, p].X for z in zone_ids for p in period_ids},
        "coverage": covers,
        "covered_pop": covered_pop,
        "coverage_ratio": covered_pop[period_ids[-1]] / population.sum(),
        "periods": periods,
        "open_sites": open_sites,
        "covered_zones": covered_zones,
        "params": params
    }
    