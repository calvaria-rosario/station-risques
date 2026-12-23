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
    """Vocabulaire météorologique et couleur (RVB hexadécimal)."""
    if p < 0.03:
        return "Ciel dégagé", "#7fb7d9"
    if p < 0.10:
        return "Voilé", "#c9d66b"
    if p < 0.25:
        return "Nuageux", "#f2c14e"
    if p < 0.50:
        return "Orageux", "#f07b3f"
    return "Tempête", "#e8336d"


def fusionner(evts: list[dict]) -> list[dict]:
    """Un même fait relaté par plusieurs médias ne compte qu'une fois
    (même commune, même type, à un jour près). On garde le nombre d'échos."""
    evts = sorted(evts, key=lambda e: (e["commune"], e["type"], e["date"]))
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

    # Carte des six mois (3e écran) : chaque fait relaté depuis 180 jours
    # rayonne autour de son lieu (ou du centre de sa commune) ; la valeur
    # d'un point ≈ nombre de faits relatés tout près. Pas d'oubli progressif.
    ch = m.get("chaleur", {})
    jours = ch.get("jours", 180)
    chaleur = np.zeros((len(lats), len(lons)))
    n_chaleur = 0
    for e in faits:
        if e["_age"] < jours:
            n_chaleur += 1
            s = ch.get("sigma_lieu_km", 1.0) if e["precision"] == "lieu" else ch.get("sigma_commune_km", 1.8)
            chaleur += np.exp(-((X - e["_x"]) ** 2 + (Y - e["_y"]) ** 2) / (2 * s * s))

    return {
        "chaleur": {"V": chaleur, "jours": jours, "n": n_chaleur},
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
