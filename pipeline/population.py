"""Où vivent les gens : grille de population de Mayotte.

Source : WorldPop 2020, version « contrainte » (habitants répartis
seulement sur les bâtiments repérés par satellite), carrés de 100 m.
https://www.worldpop.org — licence CC BY 4.0 (Creative Commons, attribution).

Le fichier (environ 44 Ko) est téléchargé une fois puis gardé dans
data/population/. Sans lui, la carte retombe sur une répartition
uniforme sur la terre (et plus de gris pour les zones inhabitées).
"""
from pathlib import Path

import numpy as np
import requests

from .communes import LAT_MIN, LON_MIN

RACINE = Path(__file__).resolve().parent.parent
DOSSIER = RACINE / "data" / "population"
URL = ("https://data.worldpop.org/GIS/Population/Global_2000_2020_Constrained/"
       "2020/BSGM/MYT/myt_ppp_2020_constrained.tif")
FICHIER = DOSSIER / "myt_ppp_2020_constrained.tif"


def _telecharger() -> bool:
    if FICHIER.exists() and FICHIER.stat().st_size > 1000:
        return True
    try:
        r = requests.get(URL, timeout=60, headers={"User-Agent": "station-risque (projet artistique)"})
        r.raise_for_status()
        DOSSIER.mkdir(parents=True, exist_ok=True)
        FICHIER.write_bytes(r.content)
        print(f"[population] WorldPop téléchargé ({len(r.content) // 1024} Ko)")
        return True
    except Exception as e:
        print(f"[population] téléchargement impossible : {e.__class__.__name__}")
        return False


def grille(lons: np.ndarray, lats: np.ndarray, pas: float):
    """Habitants par case de la grille de calcul (≈ 200 m), ou None."""
    if not _telecharger():
        return None
    try:
        import rasterio
        with rasterio.open(FICHIER) as src:
            a = src.read(1).astype("float64")
            nod = src.nodata
            t = src.transform
    except Exception as e:
        print(f"[population] lecture impossible : {e.__class__.__name__}")
        return None
    if nod is not None:
        a[a == nod] = 0
    a[~np.isfinite(a) | (a < 0)] = 0
    lig, col = np.nonzero(a)
    lon = t.c + (col + 0.5) * t.a + (lig + 0.5) * t.b
    lat = t.f + (col + 0.5) * t.d + (lig + 0.5) * t.e
    j = np.rint((lon - LON_MIN) / pas).astype(int)
    i = np.rint((lat - LAT_MIN) / pas).astype(int)
    ok = (i >= 0) & (i < len(lats)) & (j >= 0) & (j < len(lons))
    P = np.zeros((len(lats), len(lons)))
    np.add.at(P, (i[ok], j[ok]), a[lig[ok], col[ok]])
    print(f"[population] {P.sum():,.0f} habitants sur la grille".replace(",", " "))
    return P
