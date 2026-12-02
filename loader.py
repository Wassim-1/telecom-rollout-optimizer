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

def _read(src, name, index_name):
    name = getattr(src, "name", str(src))
    if name.endswith(".xlsx"):
        df = pd.read_excel(src)
    else:
        df = pd.read_csv(src)
    return df.set_index(index_name)

def load_data(sites_src="data/sites.csv", zones_src="data/zones.csv", budget_src="data/budget.xlsx"):
    sites  = _read(sites_src, "sites", "id")
    zones  = _read(zones_src, "zones", "id")

    name = getattr(budget_src, "name", str(budget_src))
    if name.endswith(".xlsx"):
        budget = pd.read_excel(budget_src).set_index("period")["budget"]
    else:
        budget = pd.read_csv(budget_src).set_index("period")["budget"]

    if budget.index.name != "period":
        raise ValueError("budget: missing index column 'period'")

    return sites, zones, budget

sites, zones, budget = load_data()
print(sites)
print(zones)
print(budget)

