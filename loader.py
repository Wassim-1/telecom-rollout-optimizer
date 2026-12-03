import pandas as pd

REQUIRED = {
    "sites":  ["lat", "lon", "prix_construction", "prix_operation"],
    "zones":  ["lat", "lon", "population"],
    "budget": ["budget"],
}

def _read_table(src):
    filename = getattr(src, "name", str(src))
    return pd.read_excel(src) if filename.endswith(".xlsx") else pd.read_csv(src)

def _index_and_check(df, label, index_col):
    missing = [c for c in [index_col, *REQUIRED[label]] if c not in df.columns]
    if missing:
        raise ValueError(f"{label}: missing columns {missing}")
    return df.set_index(index_col)

def load_data(sites_src="data/sites.csv", zones_src="data/zones.csv", budget_src="data/budget.xlsx"):
    sites  = _index_and_check(_read_table(sites_src),  "sites",  "id")
    zones  = _index_and_check(_read_table(zones_src),  "zones",  "id")
    budget = _index_and_check(_read_table(budget_src), "budget", "period")["budget"]
    return sites, zones, budget