"""Géographie de Mayotte : contours, communes, conversions en kilomètres.

Contours : france-geojson (Grégoire David), dérivés des données IGN/OSM,
copiés dans geo/ pour que la chaîne fonctionne hors ligne.
"""
import json
import math
import unicodedata
from functools import lru_cache
from pathlib import Path

from shapely.geometry import Point, shape
from shapely.ops import unary_union

RACINE = Path(__file__).resolve().parent.parent
GEO = RACINE / "geo"

# Noms officiels par code INSEE (Institut national de la statistique
# et des études économiques) — le fichier source a des accents incohérents.
NOMS = {
    "97601": "Acoua", "97602": "Bandraboua", "97603": "Bandrélé",
    "97604": "Bouéni", "97605": "Chiconi", "97606": "Chirongui",
    "97607": "Dembéni", "97608": "Dzaoudzi", "97609": "Kani-Kéli",
    "97610": "Koungou", "97611": "Mamoudzou", "97612": "M'Tsamboro",
    "97613": "M'Tsangamouji", "97614": "Ouangani", "97615": "Pamandzi",
    "97616": "Sada", "97617": "Tsingoni",
}

# Emprise de la carte (longitude/latitude, degrés)
LON_MIN, LON_MAX = 44.98, 45.32
LAT_MIN, LAT_MAX = -13.02, -12.62
LAT0 = -12.82
KM_PAR_DEG_LON = 111.32 * math.cos(math.radians(LAT0))
KM_PAR_DEG_LAT = 110.57


def slug(nom: str) -> str:
    s = unicodedata.normalize("NFKD", nom).encode("ascii", "ignore").decode()
    return "".join(c if c.isalnum() else "-" for c in s.lower()).strip("-").replace("--", "-")


@lru_cache
def communes():
    """Liste de dicts : code, nom, slug, geom (shapely), centre (lon, lat)."""
    d = json.loads((GEO / "com.geojson").read_text(encoding="utf-8"))
    out = []
    for f in d["features"]:
        code = f["properties"]["code"]
        g = shape(f["geometry"])
        p = g.representative_point()  # toujours à l'intérieur du polygone
        out.append({"code": code, "nom": NOMS[code], "slug": slug(NOMS[code]),
                    "geom": g, "centre": (p.x, p.y)})
    return sorted(out, key=lambda c: c["nom"])


@lru_cache
def ile():
    return unary_union([c["geom"] for c in communes()])


def commune_par_nom(nom: str | None):
    if not nom:
        return None
    s = slug(nom)
    for c in communes():
        if c["slug"] == s or s.startswith(c["slug"]):
            return c
    return None


def commune_du_point(lon: float, lat: float):
    p = Point(lon, lat)
    for c in communes():
        if c["geom"].buffer(0.003).contains(p):
            return c
    return None


def vers_km(lon, lat):
    return (lon - LON_MIN) * KM_PAR_DEG_LON, (lat - LAT_MIN) * KM_PAR_DEG_LAT
