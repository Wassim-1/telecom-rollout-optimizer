import folium
from branca.element import MacroElement
from jinja2 import Template

class HidePrefix(MacroElement):
    _template = Template("""
        {% macro script(this, kwargs) %}
            {{ this._parent.get_name() }}.attributionControl.setPrefix(false);
        {% endmacro %}
    """)
PALETTE = ["#2a9d8f", "#e9c46a", "#e76f51", "#8e44ad", "#3498db"]
def _dot(color, label):
    return (f'<div><span style="display:inline-block;width:12px;height:12px;'
            f'border-radius:50%;background:{color};margin-right:6px;"></span>{label}</div>')

def add_legend(m, periods=None):
    if periods:   # solved map
        rows = [_dot(PALETTE[i % len(PALETTE)], f"Built in period {p} (circle = coverage)")
                for i, p in enumerate(periods)]
        rows += [_dot("gray", "Site not built"),
                 _dot("green", "Zone covered (final period)"),
                 _dot("red", "Zone not covered")]
    else:         # preview map
        rows = [_dot("gray", "Candidate site"), _dot("#3388ff", "Demand zone")]

    html = ('<div style="position:fixed; bottom:20px; left:20px; z-index:9999; '
            'background:white; color:#222; padding:8px 12px; border-radius:6px; '
            'box-shadow:0 1px 4px rgba(0,0,0,.4); font-size:13px;">'
            + "".join(rows) + "</div>")
    m.get_root().html.add_child(folium.Element(html))
def build_map(sites, zones, radius_km, result=None):
    built_in, final = {}, None
    if result:
        periods = sorted({p for (_, p) in result["is_built"]})
        final = periods[-1]
        built_in = {s: p for (s, p), v in result["is_built"].items() if v > 0.5}

    m = folium.Map(tiles="OpenStreetMap")
    lats = list(sites.lat) + list(zones.lat)
    lons = list(sites.lon) + list(zones.lon)
    m.fit_bounds([[min(lats), min(lons)], [max(lats), max(lons)]])

    for zone, row in zones.iterrows():
        if result:
            covered = result["is_covered"][zone, final] > 0.5
            color = "green" if covered else "red"
            tip = f"{zone}: {row.population:,} people, {'covered' if covered else 'not covered'}"
        else:
            color, tip = "#3388ff", f"{zone}: {row.population:,} people"
        folium.CircleMarker([row.lat, row.lon], radius=4 + row.population / 4000,
                            color=color, fill=True, fill_opacity=0.6, tooltip=tip).add_to(m)

    for site, row in sites.iterrows():
        if site in built_in:
            color = PALETTE[periods.index(built_in[site]) % len(PALETTE)]
            tip = f"{site}: built in period {built_in[site]}"
            folium.Circle([row.lat, row.lon], radius=radius_km * 1000,
                          color=color, fill=True, fill_opacity=0.08,
                          interactive=False).add_to(m)
        else:
            tip = f"{site}: not built" if result else f"{site}: candidate"
            if not result:
                folium.Circle([row.lat, row.lon], radius=radius_km * 1000,
                              color="gray", weight=1, fill=True, fill_opacity=0.04,
                              interactive=False).add_to(m)
        folium.Marker([row.lat, row.lon], tooltip=tip,
                      icon=folium.Icon(color="blue" if site in built_in else "gray")).add_to(m)

    m.add_child(HidePrefix())
    add_legend(m, periods if result else None)
    return m