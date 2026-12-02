import pandas as pd

REQUIRED = {
    "sites":  ["lat", "lon", "prix_construction", "prix_operation"],
    "zones":  ["lat", "lon", "population"],
    "budget": ["budget"],
}

def _check(df, name, index_name):
    if df.index.name != index_name:
        raise ValueError(f"{name}: missing index column '{index_name}'")
    missing = set(REQUIRED[name]) - set(df.columns)
    if missing:
        raise ValueError(f"{name}: missing columns {sorted(missing)}")

def load_data(sites_src="data/sites.csv", zones_src="data/zones.csv", budget_src="data/budget.xlsx"):
    sites  = pd.read_csv(sites_src).set_index("id")
    zones  = pd.read_csv(zones_src).set_index("id")
    budget = pd.read_excel(budget_src).set_index("period")["budget"]

    _check(sites, "sites", "id")
    _check(zones, "zones", "id")
    _check(budget, "budget", "period")
    if budget.index.name != "period":
        raise ValueError("budget: missing index column 'period'")

    return sites, zones, budget

sites, zones, budget = load_data()
print(sites)
print(zones)
print(budget)

