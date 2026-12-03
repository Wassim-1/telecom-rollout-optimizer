"""Prétraitement géographique : distances site-zone et matrice de couverture."""
import numpy as np
import pandas as pd

EARTH_RADIUS_KM = 6371.0


def dist_km(lat1, lon1, lat2, lon2):
    """Distance de haversine (km) entre deux points (lat, lon) en degrés."""
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    h = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return EARTH_RADIUS_KM * 2 * np.arcsin(np.sqrt(h))


def distance_matrix(sites: pd.DataFrame, zones: pd.DataFrame) -> pd.DataFrame:
    """Matrice d_kz (lignes = sites, colonnes = zones), en km."""
    d = dist_km(sites.lat.values[:, None], sites.lon.values[:, None],
                zones.lat.values[None, :], zones.lon.values[None, :])
    return pd.DataFrame(d, index=sites.index, columns=zones.index)


def coverage(dist: pd.DataFrame, radius_km: float) -> dict:
    """a_kz = 1 si d_kz <= R. Renvoie {(k, z): bool}."""
    return {(k, z): bool(dist.at[k, z] <= radius_km) for k in dist.index for z in dist.columns}
