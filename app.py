import streamlit as st
from loader import load_data
from modules.m1_placement import solve

st.title("Telecom OR Suite")

# --- uploads ---
sites_file  = st.file_uploader("Sites CSV", type=["csv","xlsx"])
zones_file  = st.file_uploader("Zones CSV", type=["csv","xlsx"])
budget_file = st.file_uploader("Budget Excel", type=["csv","xlsx"])

# --- sidebar params ---
with st.sidebar:
    rho       = st.number_input("ρ (revenue/person/period)", value=120.0, min_value=0.0)
    radius_km = st.number_input("Coverage radius (km)",     value=5.0,   min_value=0.1)
    min_cov   = st.slider("Min coverage share (final period)", 0.0, 1.0, 0.9, 0.01)

# --- solve ---
if st.button("Solve", disabled=not (sites_file and zones_file and budget_file)):
    sites, zones, budget = load_data(sites_file, zones_file, budget_file)
    params = {"rho": rho, "radius_km": radius_km, "min_cov": min_cov}
    res = solve(sites, zones, budget, params)
    st.session_state["result"] = res

# --- display (just profit for now) ---
if "result" in st.session_state:
    r = st.session_state["result"]
    if r["status"] == "ok":
        st.success(f"Profit: {r['profit']:,.0f} TND | Gap: {r['gap']:.2%} coverage: {r['coverage_ratio']:.2%}")
    else:
        st.error(f"No solution (Gurobi status {r['gurobi_status']})")
