"""Étape 4 — Des faits relatés à une probabilité.

Le modèle, volontairement simple et lisible :

1. Chaque fait relaté devient une petite « tache » gaussienne posée sur la
   carte (floue de 0,8 km si le village est connu, 2,5 km sinon).
2. Chaque tache s'efface avec le temps : poids = exp(-âge / τ), avec τ la
   « mémoire médiatique » (90 jours par défaut).
3. On en déduit un taux λ : nombre attendu de faits relatés par jour dans un
   disque de 1,5 km autour de chaque point.
4. On suppose que les faits arrivent au hasard à ce rythme (loi de Poisson) :
   probabilité d'au moins un fait relaté dans les 24 h = 1 − e^(−λ).

Ce que ce chiffre mesure, honnêtement : la probabilité qu'une agression
soit RELATÉE PAR LA PRESSE près d'un point. Pas le danger réel.
C'est précisément l'écart entre les deux que l'œuvre donne à voir.
"""
import math
from collections import Counter, defaultdict
from datetime import date

import numpy as np

from .communes import (KM_PAR_DEG_LAT, KM_PAR_DEG_LON, LAT_MAX, LAT_MIN, LON_MAX,
                       LON_MIN, communes, vers_km)

PAS_DEG = 0.0018  # ≈ 200 m


def niveau(p: float) -> tuple[str, str]:
    """Échelle de l'œuvre (mots de l'auteur, 25/12) et couleur (RVB hexadécimal).
    Hors du paradigme météo : de la voix discordante à la fureur du nombre."""
    if p < 0.03:
        # Titre de l'œuvre : quand presque rien n'est prédit ici, la station
        # rend son « rapport minoritaire ».
        return "Rapport minoritaire", "#7fb7d9"
    if p < 0.10:
        return "Mauvais présage", "#c9d66b"
    if p < 0.25:
        return "Turbulences", "#f2c14e"
    if p < 0.50:
        return "Précrime", "#f07b3f"
    return "Fureur majoritaire", "#e8336d"


def _valide(e: dict) -> bool:
    """Un fait mal formé (date impossible, champ manquant) est ignoré au lieu
    d'arrêter tout le calcul de la nuit."""
    try:
        date.fromisoformat(e["date"])
        return all(k in e for k in ("commune", "type", "lon", "lat", "precision", "sources", "gravite"))
    except (KeyError, TypeError, ValueError):
        return False


def fusionner(evts: list[dict]) -> list[dict]:
    """Un même fait relaté par plusieurs médias ne compte qu'une fois
    (même commune, même type, à un jour près). On garde le nombre d'échos."""
    evts = sorted((e for e in evts if _valide(e)), key=lambda e: (e["commune"], e["type"], e["date"]))
    out: list[dict] = []
    for e in evts:
        d = date.fromisoformat(e["date"])
        for f in reversed(out[-6:]):
            if (f["commune"] == e["commune"] and f["type"] == e["type"]
                    and abs((date.fromisoformat(f["date"]) - d).days) <= 1
                    and (not e.get("lieu") or not f.get("lieu")
                         or e["lieu"].lower() == f["lieu"].lower())):
                f["sources"] = sorted(set(f["sources"]) | set(e["sources"]))
                if f["precision"] == "commune" and e["precision"] == "lieu":
                    f.update(lon=e["lon"], lat=e["lat"], precision="lieu", lieu=e["lieu"])
                break
        else:
            out.append({**e, "sources": list(e["sources"])})
    return out


def calculer(evts: list[dict], cfg: dict, aujourdhui: date, debut_collecte: date) -> dict:
    m = cfg["modele"]
    tau, R, H = m["memoire_jours"], m["rayon_km"], m["horizon_heures"] / 24
    # Amorçage : avec 3 jours de collecte, un seul fait donnerait un taux
    # absurde (1 fait / 3 jours). On fait comme si l'on observait depuis
    # au moins `amorcage_jours`.
    t_obs = max((aujourdhui - debut_collecte).days + 1, m.get("amorcage_jours", 30))
    tau_eff = tau * (1 - math.exp(-t_obs / tau))  # corrige le démarrage

    faits = [e for e in fusionner(evts) if not e.get("bilan")]
    for e in faits:
        age = max((aujourdhui - date.fromisoformat(e["date"])).days, 0)
        w = math.exp(-age / tau)
        if m.get("ponderer_gravite"):
            w *= m["poids_gravite"][int(e["gravite"])]
        if m.get("amplification_mediatique"):
            w *= len(e["sources"])
        e["_w"], e["_age"] = w, age
        e["_x"], e["_y"] = vers_km(e["lon"], e["lat"])
        sig = m["sigma_lieu_km"] if e["precision"] == "lieu" else m["sigma_commune_km"]
        e["_s2"] = sig ** 2 + R ** 2 / 2  # flou + disque de 1,5 km (approximation gaussienne)

    # Grille
    lons = np.arange(LON_MIN, LON_MAX + 1e-9, PAS_DEG)
    lats = np.arange(LAT_MIN, LAT_MAX + 1e-9, PAS_DEG)
    X = (lons - LON_MIN)[None, :] * KM_PAR_DEG_LON
    Y = (lats - LAT_MIN)[:, None] * KM_PAR_DEG_LAT

    def lam_point(x, y, filtre=lambda e: True):
        s = 0.0
        for e in faits:
            if filtre(e):
                d2 = (x - e["_x"]) ** 2 + (y - e["_y"]) ** 2
                s += e["_w"] * math.pi * R ** 2 / (2 * math.pi * e["_s2"]) * math.exp(-d2 / (2 * e["_s2"]))
        return s / tau_eff

    lam = np.zeros((len(lats), len(lons)))
    for e in faits:
        d2 = (X - e["_x"]) ** 2 + (Y - e["_y"]) ** 2
        lam += e["_w"] * R ** 2 / (2 * e["_s2"]) * np.exp(-d2 / (2 * e["_s2"]))
    lam /= tau_eff
    P = 1 - np.exp(-lam * H)

    def proba(l):
        return 1 - math.exp(-l * H)

    # Tendance : 30 derniers jours contre moyenne mensuelle des 90 précédents
    def tendance(filtre):
        r = sum(1 for e in faits if filtre(e) and e["_age"] < 30)
        a = sum(1 for e in faits if filtre(e) and 30 <= e["_age"] < 120) / 3
        if t_obs < 60 or (r + a) < 2:
            return 0
        return 1 if r > 1.25 * a else (-1 if r < 0.8 * a else 0)

    sortie_communes = []
    for c in communes():
        x, y = vers_km(*c["centre"])
        dans = lambda e, n=c["nom"]: e["commune"] == n
        lam_c = sum(e["_w"] for e in faits if dans(e)) / tau_eff
        lam_ec = sum(e["_w"] for e in faits if dans(e) and e["abords_ecole"]) / tau_eff
        cren = Counter()
        for e in faits:
            if dans(e) and e["creneau"] != "inconnu":
                cren[e["creneau"]] += e["_w"]
        p_pt = proba(lam_point(x, y))
        sortie_communes.append({
            "nom": c["nom"], "slug": c["slug"], "centre": c["centre"],
            "p_point": p_pt, "p_commune": proba(lam_c), "p_ecoles": proba(lam_ec),
            "niveau": niveau(p_pt)[0], "tendance": tendance(dans),
            "creneau": cren.most_common(1)[0][0] if cren else None,
            "n_faits_90j": sum(1 for e in faits if dans(e) and e["_age"] < 90),
        })

    axes = defaultdict(float)
    for e in faits:
        if e.get("axe"):
            axes[e["axe"].upper().replace(" ", "")] += e["_w"]
    lam_ile = sum(e["_w"] for e in faits) / tau_eff

    chaleur = carte_six_mois(faits, lons, lats, m.get("chaleur", {}))

    return {
        "chaleur": chaleur,
        "date": aujourdhui.isoformat(),
        "debut_collecte": debut_collecte.isoformat(),
        "tau": tau, "rayon_km": R, "horizon_h": m["horizon_heures"],
        "amplification": bool(m.get("amplification_mediatique")),
        "grille": {"lons": lons, "lats": lats, "P": P},
        "p_ile": proba(lam_ile),
        "p_ecoles_ile": proba(sum(e["_w"] for e in faits if e["abords_ecole"]) / tau_eff),
        "communes": sorted(sortie_communes, key=lambda c: -c["p_point"]),
        "axes": sorted(((k, proba(v / tau_eff)) for k, v in axes.items()), key=lambda kv: -kv[1])[:4],
        "n_faits": len(faits),
        "n_faits_90j": sum(1 for e in faits if e["_age"] < 90),
        "echos": Counter(s for e in faits for s in e["sources"]),
    }


def carte_six_mois(faits: list[dict], lons, lats, ch: dict) -> dict:
    """3e écran : taux de faits relatés pour 10 000 habitants, sur six mois.

    Sans limites administratives : la carte est calculée case par case.
    • Un fait placé à son village est réparti sur les maisons proches (1 km).
    • Un fait connu seulement par sa commune est réparti sur les zones
      habitées de la commune, au prorata des habitants (cartographie
      dasymétrique), au lieu d'être posé en son centre.
    • Les faits et les habitants sont ensuite lissés (1 km) sans franchir
      la mer : chaque île (Grande-Terre, Petite-Terre, îlots) à part.
    • Taux = faits lissés / habitants lissés × 10 000.
    • Zones sans habitants : grises (pas de taux possible).
    """
    from scipy.ndimage import gaussian_filter, label
    from shapely import contains_xy

    from .communes import communes, ile
    from .population import grille

    jours = ch.get("jours", 180)
    pas_km = PAS_DEG * KM_PAR_DEG_LAT
    LON, LAT = np.meshgrid(lons, lats)
    X = (LON - LON_MIN) * KM_PAR_DEG_LON
    Y = (LAT - LAT_MIN) * KM_PAR_DEG_LAT
    terre = contains_xy(ile(), LON, LAT)
    P = grille(lons, lats, PAS_DEG)
    avec_population = P is not None
    if not avec_population:          # repli : tout le monde partout
        P = terre * 1.0
    terre = terre | (P > 0)
    P = P * terre
    iles, n_iles = label(terre)
    id_com = np.full(terre.shape, -1)
    for k, c in enumerate(communes()):
        id_com[contains_xy(c["geom"], LON, LAT)] = k
    noms = {c["nom"]: k for k, c in enumerate(communes())}

    F = np.zeros_like(P)
    n = 0
    s_lieu = ch.get("rayon_village_km", 1.0)
    for e in faits:
        if e["_age"] >= jours:
            continue
        n += 1
        w = None
        if e["precision"] == "lieu":
            d2 = (X - e["_x"]) ** 2 + (Y - e["_y"]) ** 2
            noyau = np.exp(-d2 / (2 * s_lieu ** 2))
            a, b = np.unravel_index(np.argmin(np.where(terre, d2, np.inf)), d2.shape)
            meme_ile = iles == iles[a, b]
            w = P * noyau * meme_ile
            if w.sum() <= 0:
                w = noyau * meme_ile
        else:
            k = noms.get(e["commune"])
            if k is not None:
                w = P * (id_com == k)
                if w.sum() <= 0:
                    w = (terre & (id_com == k)) * 1.0
        if w is None or w.sum() <= 0:
            continue
        F += w / w.sum()

    sig = ch.get("lissage_km", 1.0) / pas_km
    SF = np.zeros_like(P)
    SP = np.zeros_like(P)
    for c in range(1, n_iles + 1):
        mm = iles == c
        SF += gaussian_filter(F * mm, sig, mode="constant") * mm
        SP += gaussian_filter(P * mm, sig, mode="constant") * mm
    # Plancher : un hameau compte au moins pour `plancher` habitants par
    # case lissée, pour qu'un seul fait n'y donne pas un taux absurde.
    plancher = ch.get("plancher_habitants", 25)
    taux = np.where(terre, SF / np.maximum(SP, plancher) * 10000, 0)
    if avec_population:
        habite = gaussian_filter(P, 0.25 / pas_km, mode="constant") > ch.get("seuil_habite", 1.5)
    else:
        habite = terre.copy()
    pop = P.sum()
    points = [{"lon": e["lon"], "lat": e["lat"], "type": e["type"], "gravite": e["gravite"],
               "precision": e["precision"], "sur_route": e["sur_route"], "abords_ecole": e["abords_ecole"]}
              for e in faits if e["_age"] < jours]
    return {"V": taux, "habite": habite, "terre": terre, "jours": jours, "n": n, "points": points,
            "population": round(pop) if avec_population else None,
            "taux_ile": n / pop * 10000 if avec_population and pop else None}
