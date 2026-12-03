import gurobipy as gp
from gurobipy import GRB
import utils


DEFAULT_PARAMS = {
    "rho": 600.0,        # revenu annuel par personne couverte (TND)
    "radius_km": 5.0,    # rayon de couverture R (km)
    "min_cov": 0.9,      # alpha : part de population couverte à la dernière période
    "time_limit": 20,    # limite de temps Gurobi (s)
}


def solve(sites, zones, budget, params):          #parametre input: prix par habitant, rayon de couverture, couverture minimale
    params = {**DEFAULT_PARAMS, **(params or {})}
    rho, radius_km, min_cov = params["rho"], params["radius_km"], params["min_cov"]

    site_ids, zone_ids, period_ids = list(sites.index), list(zones.index), list(budget.index)
    build_cost, operation_cost, population = sites["prix_construction"], sites["prix_operation"], zones["population"]

    # --- create coverage matrix ---
    covers = {(site, zone): utils.dist_km(sites.lat[site], sites.lon[site], zones.lat[zone], zones.lon[zone]) <= radius_km
              for site in site_ids for zone in zone_ids}
# --- model ---
    m = gp.Model("placement")
    m.Params.OutputFlag = 1 if params.get("verbose") else 0
    is_open = m.addVars(site_ids, period_ids, vtype=GRB.BINARY, name="is_open")
    is_built = m.addVars(site_ids, period_ids, vtype=GRB.BINARY, name="is_built")
    is_covered = m.addVars(zone_ids, period_ids, vtype=GRB.BINARY, name="is_covered")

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

    m.Params.TimeLimit = params.get("time_limit", 20)
    m.optimize()
    if not m.SolCount:
        return {"status": "no_solution", "gurobi_status": int(m.Status), "params": params}

    covered_pop = {period: sum(population[zone] for zone in zone_ids
                               if is_covered[zone, period].X > 0.5)
                   for period in period_ids}
    periods = sorted(period_ids)
    # Get the list of open sites and covered zones for each period
    open_sites = {t: [s for s in site_ids if is_open[s, t].X > 0.5] for t in periods}
    covered_zones = {t: [z for z in zone_ids if is_covered[z, t].X > 0.5] for t in periods}
    total_pop = population.sum()
    # The three terms of the objective, evaluated on the solution
    revenue = sum(rho * population[z] * is_covered[z, t].X for z in zone_ids for t in period_ids)
    build_cost_total = sum(build_cost[s] * is_built[s, t].X for s in site_ids for t in period_ids)
    operating_cost_total = sum(operation_cost[s] * is_open[s, t].X for s in site_ids for t in period_ids)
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
        "coverage_ratio": covered_pop[period_ids[-1]] / total_pop,
        "periods": periods,
        "open_sites": open_sites,
        "covered_zones": covered_zones,
        "params": params,
        "built": {t: [s for s in site_ids if is_built[s, t].X > 0.5] for t in periods},
        "coverage_rate": {t: covered_pop[t] / total_pop for t in periods},
        "revenue": float(revenue),
        "build_cost_total": float(build_cost_total),
        "operating_cost_total": float(operating_cost_total),
    }


def max_coverage(sites, zones, budget, params):
    """Diagnostic séparé (le modèle principal n'est pas modifié) : population maximale
    couverte à la dernière période avec les mêmes budgets et le même rayon, sans
    obligation de couverture ni objectif de profit. Sert à expliquer une infaisabilité de M1.
    """
    params = {**DEFAULT_PARAMS, **(params or {})}
    site_ids, zone_ids, period_ids = list(sites.index), list(zones.index), list(budget.index)
    build_cost, population = sites["prix_construction"], zones["population"]
    covers = {(s, z): utils.dist_km(sites.lat[s], sites.lon[s], zones.lat[z], zones.lon[z]) <= params["radius_km"]
              for s in site_ids for z in zone_ids}

    m = gp.Model("max_coverage")
    m.Params.OutputFlag = 0
    m.Params.TimeLimit = params.get("time_limit", 20)
    is_open = m.addVars(site_ids, period_ids, vtype=GRB.BINARY, name="is_open")
    is_built = m.addVars(site_ids, period_ids, vtype=GRB.BINARY, name="is_built")
    final = period_ids[-1]
    is_covered = m.addVars(zone_ids, vtype=GRB.BINARY, name="is_covered")
    for s in site_ids:
        for i, t in enumerate(period_ids):
            prev = is_open[s, period_ids[i-1]] if i > 0 else 0
            m.addConstr(is_open[s, t] == prev + is_built[s, t])
    m.addConstrs(is_covered[z] <= gp.quicksum(is_open[s, final] for s in site_ids if covers[s, z]) for z in zone_ids)
    m.addConstrs(gp.quicksum(build_cost[s] * is_built[s, t] for s in site_ids) <= budget[t] for t in period_ids)
    m.setObjective(gp.quicksum(population[z] * is_covered[z] for z in zone_ids), GRB.MAXIMIZE)
    m.optimize()
    if not m.SolCount:
        return {"status": "no_solution", "gurobi_status": int(m.Status)}
    covered = sum(population[z] for z in zone_ids if is_covered[z].X > 0.5)
    return {"status": "ok", "covered_pop": float(covered), "coverage_rate": float(covered / population.sum()),
            "open_sites": [s for s in site_ids if is_open[s, final].X > 0.5]}
