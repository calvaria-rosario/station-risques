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
        # v2 : la version 1 filtrait par code pays « yt » et ne trouvait rien ;
        # on cherche désormais dans le rectangle de Mayotte, sans code pays.
        cle = f"v2|{lieu}|{c['nom']}".lower()
        if cle not in cache and en_ligne:
            try:
                res = []
                for q in (f"{lieu}, {c['nom']}", lieu):
                    r = requests.get("https://nominatim.openstreetmap.org/search",
                                     params={"q": q, "format": "json", "limit": 1,
                                             "viewbox": "44.95,-12.60,45.35,-13.05", "bounded": 1},
                                     headers=UA, timeout=20)
                    r.raise_for_status()
                    res = r.json()
                    time.sleep(1.1)
                    if res:
                        break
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


def replacer(evts: list[dict], en_ligne: bool = True) -> tuple[list[dict], int]:
    """Retente de placer au village les faits restés au centre de leur commune.
    Le cache évite de redemander un lieu déjà cherché."""
    cache = _cache()
    out, n = [], 0
    for e in evts:
        if e.get("precision") == "commune" and e.get("lieu"):
            ne = placer({k: v for k, v in e.items() if k not in ("lon", "lat", "precision")}, cache, en_ligne)
            if ne["precision"] == "lieu":
                e, n = ne, n + 1
        out.append(e)
    CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1))
    return out, n
