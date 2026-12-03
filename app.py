import streamlit as st
from streamlit_folium import st_folium
from loader import load_data
from modules.m1_placement import solve
from ui_maps import build_map
from modules.m2_spectrum import solve as m2_solve, to_frames
import utils
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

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
    st.caption("Aperçu: site candidats en gris, zones de demande en bleu. Appuyez sur 'Solve' pour optimiser.")
    st_folium(build_map(sites, zones, radius_km), width=700, height=500, returned_objects=[])
if r and r["status"] == "ok":
    st.divider()
    st.subheader("M2 — Spectrum Allocation")

    # M2 sidebar params (only show when M1 is solved)
    with st.sidebar:
        st.markdown("---")
        st.markdown("**M2 Parameters**")
        delta_p1 = st.number_input("δ period 1 (Mbps/person)", value=0.003, min_value=0.0, key="d1")
        delta_p2 = st.number_input("δ period 2 (Mbps/person)", value=0.004, min_value=0.0, key="d2")
        delta_p3 = st.number_input("δ period 3 (Mbps/person)", value=0.005, min_value=0.0, key="d3")
        penalty = st.number_input("Unserved penalty (TND/Mbps)", value=1e5, min_value=0.0, key="pen")

    if st.button("Allocate Spectrum", key="solve_m2"):
        sites, zones = st.session_state["data"]

        # Load bands (same logic as loader — handles csv/xlsx)
        bands_path = "data/bands.csv"  # or make it uploadable later
        bands = pd.read_csv(bands_path).set_index("id")

        # Build distance matrix
        dist = pd.DataFrame(
            [[utils.dist_km(sites.lat[s], sites.lon[s], zones.lat[z], zones.lon[z])
              for z in zones.index] for s in sites.index],
            index=sites.index, columns=zones.index)

        data = {"sites": sites, "zones": zones, "bands": bands, "dist": dist}
        m2_params = {
            "delta": [delta_p1, delta_p2, delta_p3],
            "penalty": penalty,
        }

        with st.spinner("Allocating spectrum..."):
            m2_res = m2_solve(m2_params, data, r)
        st.session_state["m2_result"] = m2_res

    # Display M2 results
    m2r = st.session_state.get("m2_result")
    if m2r:
        if m2r["status"] != "OPTIMAL":
            st.error(f"M2 status: {m2r['status']}")
        else:
            frames = to_frames(m2r, {"sites": sites, "zones": zones, "bands": bands})
            c1, c2, c3 = st.columns(3)
            c1.metric("Spectrum cost (TND)", f"{frames['kpi']['spectrum_cost'].sum():,.0f}")
            c2.metric("Total unserved (Mbps)", f"{frames['kpi']['unserved_mbps'].sum():.1f}")
            c3.metric("Worst unserved share", f"{frames['kpi']['worst_unserved_share'].max():.1%}")

            st.dataframe(frames["kpi"], use_container_width=True)


            # Create a bar chart of the spectrum cost by zone
            fig = px.bar(frames['kpi'], x='zone_id', y='spectrum_cost', title='Spectrum Cost by Zone')
            st.plotly_chart(fig)
