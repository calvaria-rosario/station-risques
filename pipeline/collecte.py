"""Étape 1 — Récolte des flux RSS et pré-filtre par mots-clés.

Les flux RSS ne gardent que leurs 20 à 50 derniers articles : la collecte
doit donc tourner chaque jour, même si la carte n'est publiée que chaque mois.
On ne conserve jamais le texte des articles (droit d'auteur) : seulement
titre, lien, date et les faits extraits.
"""
import hashlib
import html
import re
import time
from datetime import datetime, timezone

import feedparser

UA = "station-risque-mayotte/1.0 (projet artistique; contact: voir README)"


def _propre(texte: str) -> str:
    texte = re.sub(r"<[^>]+>", " ", texte or "")
    return re.sub(r"\s+", " ", html.unescape(texte)).strip()


def identifiant(url: str, titre: str) -> str:
    # Google Actualités réécrit les liens : on dédoublonne aussi par titre
    cle = re.sub(r"\W+", "", titre.lower())[:80] or url
    return hashlib.sha1(cle.encode()).hexdigest()[:16]


def recolter(flux: list[dict], mots_cles: list[str], deja_vus: set[str]) -> list[dict]:
    nouveaux, vus_ce_tour = [], set()
    for f in flux:
        try:
            d = feedparser.parse(f["url"], agent=UA)
        except Exception as e:  # un flux en panne ne bloque pas les autres
            print(f"[collecte] {f['nom']} : échec ({e})")
            continue
        n = 0
        for e in d.entries:
            titre = _propre(e.get("title", ""))
            resume = _propre(e.get("summary", ""))[:1500]
            url = e.get("link", "")
            aid = identifiant(url, titre)
            if aid in deja_vus or aid in vus_ce_tour:
                continue
            vus_ce_tour.add(aid)
            texte = f"{titre} {resume}".lower()
            if not f.get("local") and "mayotte" not in texte:
                continue  # titre national : on exige le mot Mayotte
            if not any(m in texte for m in mots_cles):
                continue
            t = e.get("published_parsed") or e.get("updated_parsed")
            date = datetime.fromtimestamp(time.mktime(t), tz=timezone.utc) if t else datetime.now(timezone.utc)
            nouveaux.append({"id": aid, "source": f["nom"], "titre": titre, "url": url,
                             "date_publication": date.date().isoformat(), "resume": resume})
            n += 1
        print(f"[collecte] {f['nom']} : {len(d.entries)} entrées, {n} retenues")
    return nouveaux
