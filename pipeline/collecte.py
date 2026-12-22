"""Étape 1 — Récolte des flux RSS et pré-filtre par mots-clés.

Les flux RSS ne gardent que leurs 20 à 50 derniers articles : la collecte
doit donc tourner chaque jour, même si la carte n'est publiée que chaque mois.
On ne conserve jamais le texte des articles (droit d'auteur) : seulement
titre, lien, date et les faits extraits.

Corpus (charte éditoriale) : chaque journal est décrit dans config.yaml
par son nom, son origine (Mayotte ou La Réunion), une ou plusieurs adresses
de flux à essayer, et l'adresse du site. Si aucune adresse ne répond, le robot
cherche le flux annoncé dans la page d'accueil du site (balise « alternate »).
Ce qu'il a trouvé est noté chaque jour dans data/flux.json.
"""
import hashlib
import html
import re
import time
import unicodedata
from datetime import datetime, timezone
from urllib.parse import urljoin

import feedparser

UA = "station-risque-mayotte/1.0 (projet artistique; contact: voir README)"


def _propre(texte: str) -> str:
    texte = re.sub(r"<[^>]+>", " ", texte or "")
    return re.sub(r"\s+", " ", html.unescape(texte)).strip()


def _sans_accents(texte: str) -> str:
    t = unicodedata.normalize("NFKD", texte.lower()).encode("ascii", "ignore").decode()
    return re.sub(r"[’'`-]", " ", t)


def identifiant(url: str, titre: str) -> str:
    # Certains sites réécrivent les liens : on dédoublonne aussi par titre
    cle = re.sub(r"\W+", "", titre.lower())[:80] or url
    return hashlib.sha1(cle.encode()).hexdigest()[:16]


def _decouvrir(site: str) -> list[str]:
    """Adresses de flux annoncées dans la page d'accueil d'un site."""
    import requests
    try:
        r = requests.get(site, headers={"User-Agent": UA}, timeout=20)
    except Exception:
        return []
    liens = re.findall(r"<link[^>]+>", r.text, flags=re.I)
    out = []
    for l in liens:
        if re.search(r'rel=["\']?alternate', l, re.I) and re.search(r"(rss|atom)\+xml", l, re.I):
            m = re.search(r'href=["\']([^"\']+)', l, re.I)
            if m:
                out.append(urljoin(site, html.unescape(m.group(1))))
    return out


def _lire_flux(f: dict):
    """Essaie les adresses connues, puis celles annoncées par le site.
    Renvoie (flux lu, adresse qui a marché) ou (None, None)."""
    essais = list(f.get("urls") or ([f["url"]] if f.get("url") else []))
    for tour in (0, 1):
        for u in essais:
            try:
                d = feedparser.parse(u, agent=UA)
            except Exception:
                continue
            if d.entries:
                return d, u
        if tour == 0 and f.get("site"):
            essais = [u for u in _decouvrir(f["site"]) if u not in essais]
        else:
            break
    return None, None


def reperes_mayotte(lieux) -> list[str]:
    return [_sans_accents(x) for x in ["mayotte", *lieux]]


def retenu(origine: str, titre: str, resume: str, mots_cles: list[str], reperes: list[str]) -> bool:
    """Le tri commun à la collecte du jour et au rattrapage des archives."""
    if origine != "Mayotte":
        # Journal d'ailleurs (La Réunion) : seulement les articles qui nomment
        # Mayotte, une de ses communes, un de ses villages ou ses habitants.
        t = " " + _sans_accents(f"{titre} {resume}") + " "
        if not any(f" {r} " in t or f" {r}," in t or f" {r}." in t for r in reperes):
            return False
    texte = f"{titre} {resume}".lower()
    return any(m in texte for m in mots_cles)


def recolter(flux: list[dict], mots_cles: list[str], deja_vus: set[str],
             lieux: list[str] = ()) -> tuple[list[dict], dict]:
    """Renvoie les articles retenus et l'état de chaque flux (pour data/flux.json)."""
    nouveaux, vus_ce_tour, etat = [], set(), {}
    reperes = reperes_mayotte(lieux)
    for f in flux:
        origine = f.get("origine", "Mayotte" if f.get("local") else "ailleurs")
        d, adresse = _lire_flux(f)
        if d is None:
            print(f"[collecte] {f['nom']} : aucun flux trouvé")
            etat[f["nom"]] = {"origine": origine, "adresse": None, "entrees": 0, "retenues": 0}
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
            if not retenu(origine, titre, resume, mots_cles, reperes):
                continue
            t = e.get("published_parsed") or e.get("updated_parsed")
            date = datetime.fromtimestamp(time.mktime(t), tz=timezone.utc) if t else datetime.now(timezone.utc)
            nouveaux.append({"id": aid, "source": f["nom"], "origine": origine, "titre": titre,
                             "url": url, "date_publication": date.date().isoformat(), "resume": resume})
            n += 1
        print(f"[collecte] {f['nom']} : {len(d.entries)} entrées, {n} retenues ({adresse})")
        etat[f["nom"]] = {"origine": origine, "adresse": adresse, "entrees": len(d.entries), "retenues": n}
    return nouveaux, etat
