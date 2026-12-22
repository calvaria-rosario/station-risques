"""Étape 3 — Placer chaque fait sur la carte.

Nominatim (le géocodeur d'OpenStreetMap) transforme « Majicavo, Koungou »
en coordonnées. Règles d'usage : 1 requête par seconde maximum, un
identifiant clair, et un cache pour ne jamais redemander deux fois.
Si le lieu est introuvable ou hors de la commune annoncée, on retombe
sur le centre de la commune, avec un flou plus large.
"""
import json
import time
from pathlib import Path

import requests
from shapely.geometry import Point

from .communes import commune_par_nom, ile

CACHE = Path(__file__).resolve().parent.parent / "data" / "geocache.json"
UA = {"User-Agent": "station-risque-mayotte/1.0 (projet artistique)"}


def _cache():
    return json.loads(CACHE.read_text()) if CACHE.exists() else {}


def placer(evt: dict, cache: dict, en_ligne: bool = True) -> dict:
    """Ajoute lon, lat et precision ('lieu' ou 'commune') à l'événement."""
    c = commune_par_nom(evt.get("commune"))
    lieu = (evt.get("lieu") or "").strip()
    if lieu and c:
        cle = f"{lieu}|{c['nom']}".lower()
        if cle not in cache and en_ligne:
            try:
                r = requests.get("https://nominatim.openstreetmap.org/search",
                                 params={"q": f"{lieu}, {c['nom']}, Mayotte", "format": "json",
                                         "limit": 1, "countrycodes": "yt"},
                                 headers=UA, timeout=20)
                r.raise_for_status()
                res = r.json()
                cache[cle] = [float(res[0]["lon"]), float(res[0]["lat"])] if res else None
            except Exception as e:  # panne réseau : on ne mémorise rien, on réessaiera
                print(f"[géocodage] {lieu} : {e.__class__.__name__}")
            time.sleep(1.1)
        pt = cache.get(cle)
        if pt and c["geom"].buffer(0.01).contains(Point(pt)):
            return {**evt, "lon": pt[0], "lat": pt[1], "precision": "lieu"}
    if c:
        lon, lat = c["centre"]
        return {**evt, "lon": lon, "lat": lat, "precision": "commune"}
    return {**evt, "lon": None, "lat": None, "precision": "aucune"}


def placer_tous(evts: list[dict], en_ligne: bool = True) -> list[dict]:
    cache = _cache()
    out = [placer(e, cache, en_ligne) for e in evts]
    CACHE.parent.mkdir(exist_ok=True)
    CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1))
    return [e for e in out if e["lon"] is not None and ile().buffer(0.02).contains(Point(e["lon"], e["lat"]))]
