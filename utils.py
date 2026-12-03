# Calcule de distance entre deux points geographiques (lat, lon) en km
# On utilise la formule de Haversine pour calculer la distance entre deux points sur la surface de la Terre.
# Haversine: h = sin²(Δlat/2) + cos(lat1)·cos(lat2)·sin²(Δlon/2)
#            d = 2·r·arcsin(√h), with r = 6371 km (Earth's radius)
import numpy as np
import pandas as pd

EARTH_RADIUS_KM = 6371.0


def dist_km(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    h = np.sin((lat2-lat1)/2)**2 + np.cos(lat1)*np.cos(lat2)*np.sin((lon2-lon1)/2)**2
    return EARTH_RADIUS_KM * 2 * np.arcsin(np.sqrt(h))


def dist_matrix(sites: pd.DataFrame, zones: pd.DataFrame) -> pd.DataFrame:
    """Matrice des distances d_kz en km (lignes = sites, colonnes = zones).

    Haversine vectorisée : broadcasting numpy (sites en colonne, zones en ligne).
    """
    d = dist_km(sites["lat"].to_numpy(dtype=float)[:, None], sites["lon"].to_numpy(dtype=float)[:, None],
                zones["lat"].to_numpy(dtype=float)[None, :], zones["lon"].to_numpy(dtype=float)[None, :])
    return pd.DataFrame(d, index=sites.index, columns=zones.index)
