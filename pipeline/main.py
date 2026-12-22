"""Chef d'orchestre : collecte → extraction → géocodage → modèle → écrans.

    python -m pipeline.main            # tourne chaque jour (GitHub Actions)
    python -m pipeline.main --demo     # données fictives, sans clé ni réseau
"""
import argparse
import json
import random
from datetime import date, timedelta
from pathlib import Path

import yaml

from .communes import communes
from .modele import calculer
from .rendu import tout_rendre

RACINE = Path(__file__).resolve().parent.parent
DATA, PUBLIC = RACINE / "data", RACINE / "public"


def lire_jsonl(p: Path):
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()] if p.exists() else []


def ajouter_jsonl(p: Path, lignes):
    with p.open("a", encoding="utf-8") as f:
        for l in lignes:
            f.write(json.dumps(l, ensure_ascii=False) + "\n")


def collecter(cfg):
    from .collecte import recolter
    from .extraction import extraire
    from .geocodage import placer_tous

    articles = lire_jsonl(DATA / "articles.jsonl")
    nouveaux = recolter(cfg["flux"], cfg["mots_cles"], {a["id"] for a in articles})
    nouveaux = nouveaux[: cfg["claude"]["max_articles_par_jour"]]
    evts_bruts, lignes_articles = [], []
    for a in nouveaux:
        try:
            r = extraire(a, cfg["claude"]["modele"])
        except Exception as e:
            print(f"[extraction] {a['titre'][:60]} : erreur {e}")
            continue  # réessayé demain
        evs = r.get("evenements", []) if r.get("pertinent") else []
        for e in evs:
            e["date"] = e.get("date") or a["date_publication"]
            e["sources"] = [a["source"]]
            e["article"] = a["id"]
        evts_bruts += evs
        # on garde titre + lien + date, jamais le texte de l'article
        lignes_articles.append({k: a[k] for k in ("id", "source", "titre", "url", "date_publication")}
                               | {"pertinent": bool(r.get("pertinent")), "n_faits": len(evs)})
        print(f"[extraction] {'✓' if evs else '·'} {a['titre'][:70]}")
    places = placer_tous(evts_bruts)
    ajouter_jsonl(DATA / "evenements.jsonl", places)
    ajouter_jsonl(DATA / "articles.jsonl", lignes_articles)
    print(f"[bilan] {len(nouveaux)} articles lus, {len(places)} faits ajoutés")


def faits_fictifs(aujourdhui: date, n=900, graine=7):
    """Faits inventés, répartis uniformément entre communes, pour tester le rendu."""
    rnd = random.Random(graine)
    cs = communes()
    types = ["agression_physique", "vol_avec_violence", "caillassage", "barrage_coupeurs_de_route", "rixe_affrontement"]
    out = []
    for _ in range(n):
        c = rnd.choice(cs)
        g = c["geom"]
        minx, miny, maxx, maxy = g.bounds
        from shapely.geometry import Point
        while True:
            p = Point(rnd.uniform(minx, maxx), rnd.uniform(miny, maxy))
            if g.contains(p):
                break
        out.append({"date": (aujourdhui - timedelta(days=rnd.randint(0, 200))).isoformat(),
                    "commune": c["nom"], "lieu": "fictif", "axe": rnd.choice([None, None, "RN1", "RN2", "RN3"]),
                    "type": rnd.choice(types), "sur_route": rnd.random() < 0.4, "abords_ecole": rnd.random() < 0.25,
                    "creneau": rnd.choice(["matin", "apres_midi", "soir", "nuit", "inconnu"]),
                    "gravite": rnd.choice([1, 2, 2, 3]), "bilan": False,
                    "sources": [rnd.choice(["Le Journal de Mayotte", "Mayotte Hebdo", "Google Actualités · caillassage"])],
                    "lon": p.x, "lat": p.y, "precision": "lieu"})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true", help="données fictives, aucun appel réseau")
    ap.add_argument("--sans-collecte", action="store_true", help="recalcule la carte sans lire les flux")
    args = ap.parse_args()
    cfg = yaml.safe_load((RACINE / "config.yaml").read_text(encoding="utf-8"))
    DATA.mkdir(exist_ok=True)
    aujourdhui = date.today()

    if args.demo:
        res = calculer(faits_fictifs(aujourdhui), cfg, aujourdhui, aujourdhui - timedelta(days=210))
        tout_rendre(res, PUBLIC, cfg, demo=True)
        print("[démo] écrans écrits dans public/")
        return

    etat_p = DATA / "etat.json"
    etat = json.loads(etat_p.read_text()) if etat_p.exists() else {"debut_collecte": aujourdhui.isoformat()}
    if not args.sans_collecte:
        collecter(cfg)

    if cfg["publication"] == "mensuelle" and aujourdhui.day != 1 and (PUBLIC / "manifest.json").exists():
        print("[publication] mensuelle : carte inchangée aujourd'hui")
    else:
        evts = lire_jsonl(DATA / "evenements.jsonl")
        res = calculer(evts, cfg, aujourdhui, date.fromisoformat(etat["debut_collecte"]))
        tout_rendre(res, PUBLIC, cfg)
        etat["derniere_publication"] = aujourdhui.isoformat()
        print(f"[publication] {res['n_faits_90j']} faits sur 90 j, île : {res['p_ile']:.0%}")
    etat_p.write_text(json.dumps(etat, indent=1))


if __name__ == "__main__":
    main()
