"""Cartes Folium de l'application (aucun appel Streamlit ici)."""
import folium
import math

from branca.element import MacroElement
from jinja2 import Template


class HidePrefix(MacroElement):
    _template = Template("""
        {% macro script(this, kwargs) %}
            {{ this._parent.get_name() }}.attributionControl.setPrefix(false);
        {% endmacro %}
    """)


PALETTE = ["#2a9d8f", "#e9c46a", "#e76f51", "#8e44ad", "#3498db", "#264653", "#f4a261"]
GRAY = "#8d99ae"


def _dot(color, label, dashed=False, line=False):
    if line:
        style = f"border-top:3px {'dashed' if dashed else 'solid'} {color};width:18px;height:0;"
        return (f'<div style="display:flex;align-items:center;margin:2px 0;"><span style="display:inline-block;'
                f'{style}margin-right:6px;"></span>{label}</div>')
    return (f'<div><span style="display:inline-block;width:12px;height:12px;'
            f'border-radius:50%;background:{color};margin-right:6px;"></span>{label}</div>')


def _legend(m, rows, title=None):
    head = f'<div style="font-weight:600;margin-bottom:4px;">{title}</div>' if title else ""
    html = ('<div style="position:fixed; bottom:20px; left:20px; z-index:9999; '
            'background:white; color:#222; padding:8px 12px; border-radius:6px; '
            'box-shadow:0 1px 4px rgba(0,0,0,.4); font-size:13px;">'
            + head + "".join(rows) + "</div>")
    m.get_root().html.add_child(folium.Element(html))


def add_legend(m, periods=None):
    if periods:   # solved map
        rows = [_dot(PALETTE[i % len(PALETTE)], f"Construit en période {p} (cercle = couverture)")
                for i, p in enumerate(periods)]
        rows += [_dot("gray", "Site non construit"),
                 _dot("green", "Zone couverte (dernière période)"),
                 _dot("red", "Zone non couverte")]
    else:         # preview map
        rows = [_dot("gray", "Site candidat"), _dot("#3388ff", "Zone de demande")]
    _legend(m, rows)


def _fmt(x, dec=0):
    return f"{x:,.{dec}f}".replace(",", " ")


def view_of(points, width_px=900, height_px=480):
    """Centre et zoom qui englobent les points.

    On n'utilise pas fit_bounds : dans un onglet Streamlit masqué, la carte est créée avec une taille
    nulle et Leaflet calcule alors un zoom monde entier.
    """
    lats = [float(p[0]) for p in points]
    lons = [float(p[1]) for p in points]
    center = [(min(lats) + max(lats)) / 2, (min(lons) + max(lons)) / 2]
    lon_span = max(max(lons) - min(lons), 1e-3)
    y = [math.log(math.tan(math.pi / 4 + math.radians(v) / 2)) for v in lats]     # Mercator
    lat_span = max(max(y) - min(y), 1e-5)
    z_lon = math.log2(0.7 * width_px * 360 / (256 * lon_span))
    z_lat = math.log2(0.7 * height_px * 2 * math.pi / (256 * lat_span))
    return center, int(max(2, min(16, math.floor(min(z_lon, z_lat)))))


def _base_map(points):
    center, zoom = view_of(points)
    m = folium.Map(location=center, zoom_start=zoom, tiles="OpenStreetMap")
    m.add_child(HidePrefix())
    return m


def build_map(sites, zones, radius_km, result=None):
    built_in, final = {}, None
    if result:
        periods = sorted({p for (_, p) in result["is_built"]})
        final = periods[-1]
        built_in = {s: p for (s, p), v in result["is_built"].items() if v > 0.5}

    center, zoom = view_of(list(zip(sites.lat, sites.lon)) + list(zip(zones.lat, zones.lon)))
    m = folium.Map(location=center, zoom_start=zoom, tiles="OpenStreetMap")

    for zone, row in zones.iterrows():
        if result:
            covered = result["is_covered"][zone, final] > 0.5
            color = "green" if covered else "red"
            tip = f"{zone} : {_fmt(row.population)} hab., {'couverte' if covered else 'non couverte'}"
        else:
            color, tip = "#3388ff", f"{zone} : {_fmt(row.population)} hab."
        folium.CircleMarker([row.lat, row.lon], radius=4 + row.population / 4000,
                            color=color, fill=True, fill_opacity=0.6, tooltip=tip).add_to(m)

    for site, row in sites.iterrows():
        if site in built_in:
            color = PALETTE[periods.index(built_in[site]) % len(PALETTE)]
            tip = f"{site} : construit en période {built_in[site]}"
            folium.Circle([row.lat, row.lon], radius=radius_km * 1000,
                          color=color, fill=True, fill_opacity=0.08,
                          interactive=False).add_to(m)
        else:
            tip = f"{site} : non construit" if result else f"{site} : site candidat"
            if not result:
                folium.Circle([row.lat, row.lon], radius=radius_km * 1000,
                              color="gray", weight=1, fill=True, fill_opacity=0.04,
                              interactive=False).add_to(m)
        folium.Marker([row.lat, row.lon], tooltip=tip,
                      icon=folium.Icon(color="blue" if site in built_in else "gray")).add_to(m)

    m.add_child(HidePrefix())
    add_legend(m, periods if result else None)
    return m


# --------------------------------------------------------------------------------------
# Échelle de couleur vert -> jaune -> rouge
# --------------------------------------------------------------------------------------
def ramp(x: float) -> str:
    """0 -> vert, 0.5 -> jaune, 1 -> rouge (x borné à [0, 1])."""
    x = max(0.0, min(1.0, float(x)))
    g, y, r = (42, 157, 143), (233, 196, 106), (230, 57, 70)
    a, b, f = (g, y, x * 2) if x < 0.5 else (y, r, (x - 0.5) * 2)
    return "#%02x%02x%02x" % tuple(int(a[i] + (b[i] - a[i]) * f) for i in range(3))


def _ramp_legend(title, low, high):
    return [f'<div style="font-weight:600">{title}</div>',
            '<div style="width:140px;height:10px;background:linear-gradient(90deg,'
            f'{ramp(0)},{ramp(.5)},{ramp(1)});border-radius:3px;"></div>',
            f'<div style="display:flex;justify-content:space-between;width:140px;font-size:11px;">'
            f'<span>{low}</span><span>{high}</span></div>']


# --------------------------------------------------------------------------------------
# M2 : service des zones et charge des sites
# --------------------------------------------------------------------------------------
def build_m2_map(sites, zones, frames, period):
    zs = frames["zone_service"]
    zs = zs[zs["period"] == period].set_index("zone")
    sl = frames["site_load"]
    sl = sl[sl["period"] == period].set_index("site")
    ba = frames["band_alloc"]
    ba = ba[(ba["period"] == period) & (ba["mhz"] > 1e-6)]
    m = _base_map(list(zip(sites.lat, sites.lon)) + list(zip(zones.lat, zones.lon)))

    for zone, row in zones.iterrows():
        if zone in zs.index:
            r = zs.loc[zone]
            share = float(r["unserved_share"])
            tip = (f"{zone} : demande {_fmt(r['demand_mbps'], 1)} Mbps, servie {_fmt(r['served_mbps'], 1)} Mbps, "
                   f"non servie {share:.0%}")
            color = ramp(share)
        else:
            tip, color = f"{zone} : non couverte en période {period}", GRAY
        folium.CircleMarker([row.lat, row.lon], radius=5 + row.population / 3000, color=color,
                            fill=True, fill_color=color, fill_opacity=0.75, tooltip=tip).add_to(m)

    max_load = max(float(sl["load_mbps"].max()) if not sl.empty else 0.0, 1e-9)
    for site, row in sites.iterrows():
        if site in sl.index:
            load = float(sl.loc[site, "load_mbps"])
            bands = ba[ba["site"] == site]
            detail = "<br>".join(f"{b} : {_fmt(v, 1)} MHz" for b, v in zip(bands["bande"], bands["mhz"]))
            tip = f"<b>{site}</b><br>Charge : {_fmt(load, 1)} Mbps<br>{detail or 'aucun MHz'}"
            folium.CircleMarker([row.lat, row.lon], radius=6 + 16 * load / max_load, color="#1d3557",
                                weight=2, fill=True, fill_color="#457b9d", fill_opacity=0.85,
                                tooltip=tip).add_to(m)
        else:
            folium.CircleMarker([row.lat, row.lon], radius=5, color=GRAY, fill=True, fill_opacity=0.4,
                                tooltip=f"{site} : fermé en période {period}").add_to(m)

    rows = _ramp_legend("Part non servie des zones", "0 %", "100 %")
    rows += [_dot("#457b9d", "Site ouvert (taille = charge)"), _dot(GRAY, "Site fermé / zone non couverte")]
    _legend(m, rows)
    return m


# --------------------------------------------------------------------------------------
# M3 / M4 : réseau de backhaul
# --------------------------------------------------------------------------------------
def _positions(sites, network):
    pos = {str(k): (float(r.lat), float(r.lon)) for k, r in sites.iterrows()}
    pos[str(network["core"])] = (float(network["core_lat"]), float(network["core_lon"]))
    return pos


def _node_markers(m, pos, core, active=None, shed=(), failed=()):
    for n, (lat, lon) in pos.items():
        if n == core:
            folium.Marker([lat, lon], tooltip=f"<b>{n}</b> (nœud cœur)",
                          icon=folium.Icon(color="black", icon="cloud")).add_to(m)
            continue
        if n in failed:
            color, tip = "red", f"{n} : site en panne"
        elif n in shed:
            color, tip = "orange", f"{n} : trafic délesté"
        elif active is None or n in active:
            color, tip = "blue", f"{n} : site ouvert"
        else:
            color, tip = "lightgray", f"{n} : non construit"
        folium.Marker([lat, lon], tooltip=tip, icon=folium.Icon(color=color)).add_to(m)


def build_network_map(sites, network, links, liens=None, period=None, open_sites=None, threshold=0.8):
    """Carte M3 : liens colorés par utilisation à la période choisie."""
    core = str(network["core"])
    pos = _positions(sites, network)
    m = _base_map(list(pos.values()))
    df = None
    if liens is not None and period is not None:
        df = liens[liens["periode"] == period].set_index(["origine", "destination"])
    for r in links.itertuples(index=False):
        a, b = str(r.origine), str(r.destination)
        if a not in pos or b not in pos:
            continue
        line = [pos[a], pos[b]]
        if df is not None and (a, b) in df.index:
            row = df.loc[(a, b)]
            util, flow, cap, up = float(row["utilisation"]), float(row["flot"]), float(row["capacite"]), bool(row["ameliore"])
            tip = (f"<b>{a} → {b}</b><br>Flot : {_fmt(flow, 1)} Mbps<br>Capacité : {_fmt(cap)} Mbps"
                   f"<br>Utilisation : {util:.0%}{'<br><b>Lien amélioré</b>' if up else ''}"
                   f"{'<br><b>Critique</b>' if util >= threshold else ''}")
            if flow <= 1e-6:
                folium.PolyLine(line, color=GRAY, weight=2, dash_array="6 6", tooltip=tip).add_to(m)
            else:
                folium.PolyLine(line, color=ramp(util), weight=9 if up else 5, opacity=0.9, tooltip=tip).add_to(m)
        else:
            folium.PolyLine(line, color=GRAY, weight=2, dash_array="6 6",
                            tooltip=f"{a} → {b} : capacité {_fmt(r.capacite)} Mbps").add_to(m)
    _node_markers(m, pos, core, active=set(open_sites) if open_sites is not None else None)
    rows = _ramp_legend("Utilisation du lien", "0 %", "100 %")
    rows += [_dot("#555", "Trait épais = lien amélioré", line=True),
             _dot(GRAY, "Lien inutilisé / site non construit", dashed=True, line=True),
             _dot("black", "Nœud cœur")]
    _legend(m, rows)
    return m


def build_m4_map(sites, network, links, r4):
    """Carte M4 : chemins sains (gris), nouveaux chemins (couleur), liens en panne (rouge pointillé)."""
    core = str(network["core"])
    pos = _positions(sites, network)
    m = _base_map(list(pos.values()))
    before, after = r4["avant"], r4.get("apres") or r4["avant"]
    down = set()
    if after.get("links") is not None:
        for r in after["links"].itertuples(index=False):
            if r.en_panne:
                down.add(tuple(r.lien.split("-", 1)))
    for r in links.itertuples(index=False):
        a, b = str(r.origine), str(r.destination)
        if a not in pos or b not in pos:
            continue
        key = tuple(sorted((a, b)))
        if key in down:
            folium.PolyLine([pos[a], pos[b]], color="#e63946", weight=4, dash_array="8 8",
                            tooltip=f"{a} – {b} : en panne").add_to(m)
        else:
            folium.PolyLine([pos[a], pos[b]], color="#dee2e6", weight=2,
                            tooltip=f"{a} – {b} : capacité {_fmt(r.capacite)} Mbps").add_to(m)
    for k, arcs in (before.get("paths") or {}).items():
        for (i, j) in arcs:
            if i in pos and j in pos:
                folium.PolyLine([pos[i], pos[j]], color="#6c757d", weight=6, opacity=0.5,
                                tooltip=f"Chemin avant panne de {k}").add_to(m)
    for idx, (k, arcs) in enumerate(sorted((after.get("paths") or {}).items())):
        color = PALETTE[idx % len(PALETTE)]
        for (i, j) in arcs:
            if i in pos and j in pos:
                folium.PolyLine([pos[i], pos[j]], color=color, weight=3, opacity=0.95,
                                tooltip=f"Chemin après panne de {k}").add_to(m)
    sdf = after.get("sites")
    shed = set(sdf.loc[sdf["statut"] == "délesté", "site"]) if sdf is not None else set()
    failed = set(sdf.loc[sdf["statut"] == "site en panne", "site"]) if sdf is not None else set()
    active = set(sdf["site"]) if sdf is not None else None
    _node_markers(m, pos, core, active=active, shed=shed, failed=failed)
    rows = [_dot("#6c757d", "Chemin avant panne", line=True),
            _dot(PALETTE[0], "Chemin après panne (une couleur par site)", line=True),
            _dot("#e63946", "Lien en panne", dashed=True, line=True),
            _dot("orange", "Site délesté"), _dot("red", "Site en panne"), _dot("black", "Nœud cœur")]
    _legend(m, rows)
    return m
