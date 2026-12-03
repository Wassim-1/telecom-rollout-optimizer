"""Graphiques Plotly de l'application : fonctions pures (DataFrame/résultats -> Figure)."""
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from ui_maps import PALETTE

BASE_COLOR = "#e76f51"
OTHER_COLOR = "#2a9d8f"


def _layout(fig, title, y=None, x=None, height=380):
    fig.update_layout(title=title, colorway=PALETTE, height=height, margin=dict(l=10, r=10, t=50, b=10),
                      legend=dict(orientation="h", yanchor="bottom", y=1.0, xanchor="right", x=1),
                      separators=", ")
    if y:
        fig.update_yaxes(title_text=y)
    if x:
        fig.update_xaxes(title_text=x)
    return fig


def _period_axis(fig):
    fig.update_xaxes(type="category")
    return fig


# --------------------------------------------------------------------------------------
# M1
# --------------------------------------------------------------------------------------
def m1_coverage(r1, total_pop, min_cov):
    T = r1["periods"]
    df = pd.DataFrame({"Période": [str(t) for t in T],
                       "Population couverte": [r1["covered_pop"][t] for t in T],
                       "Taux": [r1["coverage_rate"][t] for t in T]})
    fig = px.bar(df, x="Période", y="Population couverte", text=df["Taux"].map(lambda v: f"{v:.1%}"),
                 color_discrete_sequence=[OTHER_COLOR])
    target = min_cov * total_pop
    fig.add_hline(y=target, line_dash="dash", line_color=BASE_COLOR,
                  annotation_text=f"Objectif final {min_cov:.0%}", annotation_position="top left")
    return _period_axis(_layout(fig, "Population couverte par période", "habitants"))


def m1_profit_breakdown(r1):
    fig = go.Figure(go.Waterfall(
        x=["Revenus", "Construction", "Exploitation", "Profit"],
        measure=["relative", "relative", "relative", "total"],
        y=[r1["revenue"], -r1["build_cost_total"], -r1["operating_cost_total"], 0],
        text=[f"{v:,.0f}".replace(",", " ") for v in
              (r1["revenue"], -r1["build_cost_total"], -r1["operating_cost_total"], r1["profit"])],
        increasing=dict(marker=dict(color=OTHER_COLOR)), decreasing=dict(marker=dict(color=BASE_COLOR)),
        totals=dict(marker=dict(color="#264653"))))
    return _layout(fig, "Décomposition du profit (sur tout l'horizon)", "TND")


# --------------------------------------------------------------------------------------
# M2
# --------------------------------------------------------------------------------------
def m2_spectrum_used(frames):
    sp = frames["spectrum"].copy()
    sp["Période"] = sp["period"].astype(str)
    long = sp.melt(id_vars=["bande", "Période"], value_vars=["used_mhz", "available_mhz"],
                   var_name="Mesure", value_name="MHz")
    long["Mesure"] = long["Mesure"].map({"used_mhz": "Utilisé", "available_mhz": "Disponible"})
    fig = px.bar(long, x="Période", y="MHz", color="Mesure", barmode="group", facet_col="bande",
                 color_discrete_map={"Utilisé": OTHER_COLOR, "Disponible": "#adb5bd"})
    fig.for_each_annotation(lambda a: a.update(text=a.text.replace("bande=", "Bande ")))
    fig = _layout(fig, "Spectre utilisé et disponible par bande", None, height=400)
    fig.update_layout(legend=dict(y=1.13), margin=dict(t=90), legend_title_text="")
    fig.update_yaxes(title_text="MHz", col=1)
    return fig


def m2_shadow_price(frames):
    sp = frames["spectrum"].copy()
    sp["Période"] = sp["period"].astype(str)
    fig = px.bar(sp, x="Période", y="shadow_price", color="bande", barmode="group",
                 labels={"shadow_price": "TND / MHz", "bande": "Bande"}, color_discrete_sequence=PALETTE)
    return _period_axis(_layout(fig, "Prix fantôme de 1 MHz supplémentaire", "TND / MHz"))


def m2_service(frames):
    k = frames["kpi"]
    x = k["period"].astype(str)
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_bar(x=x, y=k["unserved_mbps"], name="Non servi (Mbps)", marker_color=BASE_COLOR)
    fig.add_scatter(x=x, y=k["served_share"], name="Part servie", mode="lines+markers",
                    line=dict(color=OTHER_COLOR, width=3), secondary_y=True)
    fig.update_yaxes(title_text="Mbps non servis", secondary_y=False)
    fig.update_yaxes(title_text="Part servie", tickformat=".0%", range=[0, 1.05], secondary_y=True)
    fig.update_xaxes(title_text="Période", type="category")
    return _layout(fig, "Service de la demande par période")


def m2_site_load(frames):
    sl = frames["site_load"].copy()
    sl["Période"] = sl["period"].astype(str)
    fig = px.bar(sl, x="Période", y="load_mbps", color="site", labels={"load_mbps": "Mbps", "site": "Site"},
                 color_discrete_sequence=PALETTE)
    return _period_axis(_layout(fig, "Charge des sites (transmise à M3)", "Mbps"))


def m2_heatmap(frames, period):
    ba = frames["band_alloc"]
    ba = ba[ba["period"] == period]
    pv = ba.pivot_table(index="site", columns="bande", values="mhz", aggfunc="sum").fillna(0.0)
    fig = px.imshow(pv, text_auto=".1f", color_continuous_scale="Teal", aspect="auto",
                    labels=dict(x="Bande", y="Site", color="MHz"))
    return _layout(fig, f"MHz alloués par site et par bande (période {period})", height=320)


# --------------------------------------------------------------------------------------
# M3 / M4
# --------------------------------------------------------------------------------------
def m3_utilization(liens, threshold):
    df = liens.copy()
    df["Lien"] = df["origine"] + " → " + df["destination"]
    df["Période"] = df["periode"].astype(str)
    fig = px.bar(df, x="Lien", y="utilisation", color="Période", barmode="group",
                 labels={"utilisation": "Utilisation"}, color_discrete_sequence=PALETTE)
    fig.add_hline(y=threshold, line_dash="dash", line_color=BASE_COLOR,
                  annotation_text=f"Seuil critique {threshold:.0%}", annotation_position="top left")
    fig.update_yaxes(tickformat=".0%")
    return _layout(fig, "Utilisation des liens par période", "Utilisation")


def m4_link_utilization(links_after):
    df = links_after.copy()
    df["État"] = df["en_panne"].map({True: "En panne", False: "En service"})
    fig = go.Figure()
    fig.add_bar(x=df["lien"], y=df["utilisation_m3"], name="Avant panne (M3)", marker_color="#adb5bd")
    fig.add_bar(x=df["lien"], y=df["utilisation"], name="Après panne",
                marker_color=[BASE_COLOR if d else OTHER_COLOR for d in df["en_panne"]],
                text=df["État"].where(df["en_panne"], ""), textposition="outside")
    fig.update_layout(barmode="group")
    fig.update_yaxes(tickformat=".0%")
    return _layout(fig, "Utilisation des liens après panne", "Utilisation", "Lien")


# --------------------------------------------------------------------------------------
# Scénarios
# --------------------------------------------------------------------------------------
def scenario_bar(table, kpi, label=None, base="base"):
    df = table.reset_index()
    df = df[pd.to_numeric(df[kpi], errors="coerce").notna()] if kpi in df else df.iloc[0:0]
    colors = [BASE_COLOR if s == base else OTHER_COLOR for s in df["scenario"]]
    fig = go.Figure(go.Bar(x=df["scenario"], y=df[kpi] if kpi in df else [], marker_color=colors))
    if kpi in ("couverture_finale", "part_servie", "pire_zone_non_servie", "taux_service_M4"):
        fig.update_yaxes(tickformat=".0%")
    return _layout(fig, f"{label or kpi} par scénario (base en orange)", label or kpi)


def sensitivity_unserved(sens, sens_surge):
    fig = go.Figure()
    for df, name, color in ((sens, "Demande de base", OTHER_COLOR), (sens_surge, "Demande +30 %", BASE_COLOR)):
        ok = df[df["statut"] == "OPTIMAL"] if "statut" in df else df
        if "non_servi_mbps" in ok:
            fig.add_scatter(x=ok["facteur_spectre"], y=ok["non_servi_mbps"], name=name,
                            mode="lines+markers", line=dict(color=color, width=3))
    fig.update_xaxes(tickformat=".0%")
    return _layout(fig, "Trafic non servi (dernière période) selon la largeur de spectre",
                   "Mbps non servis", "Facteur de spectre")


def sensitivity_shadow(sens, title="Prix fantôme du MHz selon la largeur de spectre"):
    ok = sens[sens["statut"] == "OPTIMAL"] if "statut" in sens else sens
    cols = [c for c in ok.columns if c.startswith("prix_fantome_")]
    fig = go.Figure()
    for i, c in enumerate(cols):
        fig.add_scatter(x=ok["facteur_spectre"], y=ok[c], name=c.replace("prix_fantome_", ""),
                        mode="lines+markers", line=dict(color=PALETTE[i % len(PALETTE)], width=3))
    fig.update_xaxes(tickformat=".0%")
    return _layout(fig, title, "TND / MHz", "Facteur de spectre")
