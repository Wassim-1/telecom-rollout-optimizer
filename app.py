import streamlit as st
from streamlit_folium import st_folium
from loader import load_data
from modules.m1_placement import solve
from ui_maps import build_map

st.title("Telecom OR Suite")

# --- sidebar params ---
with st.sidebar:
    rho       = st.number_input("ρ (revenue/personne/période) (TND)", value=600.0, min_value=0.0)
    radius_km = st.number_input("rayon de couverture (km)",     value=5.0,   min_value=0.1)
    min_cov   = st.slider("Min coverage share (final period)", 0.0, 1.0, 0.9, 0.01)

# --- data source ---
use_sample = st.checkbox("Use sample data (data/ folder)", value=False)
sites_file  = st.file_uploader("Sites",  type=["csv", "xlsx"])
zones_file  = st.file_uploader("Zones",  type=["csv", "xlsx"])
budget_file = st.file_uploader("Budget", type=["csv", "xlsx"])
ready = use_sample or all([sites_file, zones_file, budget_file])

data = None
if ready:
    try:
        data = load_data() if use_sample else load_data(sites_file, zones_file, budget_file)
    except ValueError as e:
        st.error(str(e))

# --- solve ---
if st.button("Solve", disabled=data is None):
    sites, zones, budget = data
    with st.spinner("Solving..."):
        res = solve(sites, zones, budget, {"rho": rho, "radius_km": radius_km, "min_cov": min_cov})
    st.session_state.update(result=res, data=(sites, zones), radius=radius_km)

# --- display ---
r = st.session_state.get("result")
if r and r["status"] != "ok":
    st.error(f"No solution (Gurobi status {r['gurobi_status']})")

if r and r["status"] == "ok":
    solved_sites, solved_zones = st.session_state["data"]
    c1, c2, c3 = st.columns(3)
    c1.metric("Profit (TND)", f"{r['profit']:,.0f}")
    c2.metric("Final coverage", f"{r['coverage_ratio']:.1%}")
    c3.metric("MIP gap", f"{r['gap']:.2%}")
    st_folium(build_map(solved_sites, solved_zones, st.session_state["radius"], r),
              width=700, height=500, returned_objects=[])
elif data is not None:
    sites, zones, _ = data
    st.caption("Preview: candidate sites in gray, demand zones in blue. Press Solve to optimize.")
    st_folium(build_map(sites, zones, radius_km), width=700, height=500, returned_objects=[])