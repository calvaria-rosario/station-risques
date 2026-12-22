"""Rattrapage des archives : remonter le temps journal par journal.

Un flux RSS ne montre que les derniers articles. Pour donner une mémoire
à la carte, on relit les archives de chaque journal du corpus, par tranches
de dates, en remontant progressivement :
  - premier passage : les `premier_lot_mois` derniers mois ;
  - passages suivants (chaque nuit) : `mois_par_passage` de plus en arrière,
    jusqu'à la date `limite`.

Deux façons de lire les archives, essayées dans cet ordre :
  1. l'interface des sites WordPress (/wp-json/wp/v2/posts), qui sait
     filtrer par dates et ne renvoie que titre, chapô, date et lien ;
  2. les pages successives du flux RSS (?paged=2, 3…).
Un journal qui n'offre ni l'un ni l'autre est noté « pas d'archives lisibles »
dans data/rattrapage.json. Comme pour la collecte du jour, on ne garde jamais
le texte des articles.
"""
import html
import time
from datetime import date, datetime, timezone
from urllib.parse import urlsplit

import feedparser

from .collecte import UA, _lire_flux, _propre, identifiant, reperes_mayotte, retenu


def _racine(f: dict) -> str | None:
    site = f.get("site")
    if not site:
        return None
    p = urlsplit(site)
    return f"{p.scheme}://{p.netloc}/"


def _par_wordpress(f: dict, debut: date, fin: date):
    """Articles publiés entre debut et fin, via l'interface WordPress.
    Renvoie None si le site ne l'offre pas."""
    import requests
    racine = _racine(f)
    if not racine:
        return None
    out = []
    for page in range(1, 400):
        try:
            r = requests.get(racine + "wp-json/wp/v2/posts", headers={"User-Agent": UA}, timeout=30, params={
                "after": f"{debut.isoformat()}T00:00:00", "before": f"{fin.isoformat()}T23:59:59",
                "per_page": 100, "page": page, "orderby": "date", "order": "desc",
                "_fields": "date,link,title,excerpt"})
        except Exception:
            return out or None
        if r.status_code == 400 and page > 1:
            break          # au-delà de la dernière page
        if r.status_code != 200:
            return out or None
        try:
            lot = r.json()
        except ValueError:
            return out or None
        if not isinstance(lot, list) or not lot:
            break
        for p in lot:
            out.append({"titre": _propre(html.unescape((p.get("title") or {}).get("rendered", ""))),
                        "resume": _propre((p.get("excerpt") or {}).get("rendered", ""))[:1500],
                        "url": p.get("link", ""),
                        "date": (p.get("date") or "")[:10]})
        time.sleep(1)      # politesse envers le site
    return out


def _par_pages_rss(f: dict, debut: date, fin: date):
    """Pages successives du flux (?paged=N), tant qu'on n'est pas avant `debut`.
    Renvoie None si le flux ne se feuillette pas."""
    d, adresse = _lire_flux(f)
    if d is None or "?" in adresse:
        return None
    premier = d.entries[0].get("link")
    out, feuillette = [], False
    for page in range(1, 300):
        dd = d if page == 1 else feedparser.parse(f"{adresse}?paged={page}", agent=UA)
        if not dd.entries:
            break
        if page > 1:
            if dd.entries[0].get("link") == premier:
                break          # le site renvoie toujours la même page
            feuillette = True
        plus_ancien = None
        for e in dd.entries:
            t = e.get("published_parsed") or e.get("updated_parsed")
            if not t:
                continue
            jour = datetime.fromtimestamp(time.mktime(t), tz=timezone.utc).date()
            plus_ancien = jour if plus_ancien is None else min(plus_ancien, jour)
            if debut <= jour <= fin:
                out.append({"titre": _propre(e.get("title", "")),
                            "resume": _propre(e.get("summary", ""))[:1500],
                            "url": e.get("link", ""), "date": jour.isoformat()})
        if plus_ancien is None or plus_ancien < debut:
            break
        time.sleep(1)
    if not feuillette and not out:
        return None
    return out


def recolter_archives(flux: list[dict], mots_cles: list[str], deja_vus: set[str], lieux,
                      debut: date, fin: date) -> tuple[list[dict], dict]:
    reperes = reperes_mayotte(lieux)
    retenus, etat, vus = [], {}, set()
    for f in flux:
        origine = f.get("origine", "Mayotte" if f.get("local") else "ailleurs")
        methode, lus = "wordpress", _par_wordpress(f, debut, fin)
        if lus is None:
            methode, lus = "pages_rss", _par_pages_rss(f, debut, fin)
        if lus is None:
            print(f"[rattrapage] {f['nom']} : pas d'archives lisibles")
            etat[f["nom"]] = {"methode": None, "lus": 0, "retenus": 0}
            continue
        n = 0
        for a in lus:
            aid = identifiant(a["url"], a["titre"])
            if aid in deja_vus or aid in vus or not a["date"]:
                continue
            vus.add(aid)
            if not retenu(origine, a["titre"], a["resume"], mots_cles, reperes):
                continue
            retenus.append({"id": aid, "source": f["nom"], "origine": origine, "titre": a["titre"],
                            "url": a["url"], "date_publication": a["date"], "resume": a["resume"]})
            n += 1
        print(f"[rattrapage] {f['nom']} ({methode}) : {len(lus)} articles du {debut} au {fin}, {n} retenus")
        etat[f["nom"]] = {"methode": methode, "lus": len(lus), "retenus": n}
    # Du plus récent au plus ancien : si le budget s'épuise, on reprend
    # la prochaine fois là où l'on s'est arrêté.
    retenus.sort(key=lambda a: a["date_publication"], reverse=True)
    return retenus, etat
