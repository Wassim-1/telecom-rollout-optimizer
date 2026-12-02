# Calcule de distance entre deux points geographiques (lat, lon) en km
# On utilise la formule de Haversine pour calculer la distance entre deux points sur la surface de la Terre.
# Haversine: h = sin²(Δlat/2) + cos(lat1)·cos(lat2)·sin²(Δlon/2)
#            d = 2·r·arcsin(√h), with r = 6371 km (Earth's radius)
import numpy as np
def dist_km(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    h = np.sin((lat2-lat1)/2)**2 + np.cos(lat1)*np.cos(lat2)*np.sin((lon2-lon1)/2)**2
    return 6371 * 2 * np.arcsin(np.sqrt(h))