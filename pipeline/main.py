"""Chef d'orchestre : collecte → extraction → géocodage → modèle → écrans.

    python -m pipeline.main            # tourne chaque jour (GitHub Actions)
    python -m pipeline.main --demo     # données fictives, sans clé ni réseau
"""
import argparse
import json
import random
import time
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


def traiter(nouveaux, cfg, pause=0.0):
    """Lecture par Claude, géocodage et archivage d'une liste d'articles."""
    from .extraction import extraire
    from .geocodage import placer_tous

    evts_bruts, lignes_articles = [], []
    for a in nouveaux:
        try:
            r = extraire(a, cfg["claude"]["modele"])
        except Exception as e:
            print(f"[extraction] {a['titre'][:60]} : erreur {e}")
            continue  # réessayé au prochain passage
        evs = r.get("evenements", []) if r.get("pertinent") else []
        evs = [e for e in evs if isinstance(e, dict)]
        for e in evs:
            # Claude rend parfois une date incomplète ou impossible (« 2026-04 »,
            # « 31 février ») : on prend alors la date de publication.
            try:
                date.fromisoformat(str(e.get("date")))
            except ValueError:
                e["date"] = a["date_publication"]
            if not isinstance(e.get("lieu"), str):
                e["lieu"] = None
            try:
                e["gravite"] = min(max(int(e.get("gravite", 1)), 1), 3)
            except (TypeError, ValueError):
                e["gravite"] = 1
            e["sources"] = [a["source"]]
            e["article"] = a["id"]
        evts_bruts += evs
        # on garde titre + lien + date, jamais le texte de l'article
        lignes_articles.append({k: a.get(k) for k in ("id", "source", "origine", "titre", "url", "date_publication")}
                               | {"pertinent": bool(r.get("pertinent")), "n_faits": len(evs)})
        print(f"[extraction] {'✓' if evs else '·'} {a['date_publication']} {a['titre'][:70]}")
        if pause:
            time.sleep(pause)  # reste sous la limite de requêtes par minute
    places = placer_tous(evts_bruts)
    ajouter_jsonl(DATA / "evenements.jsonl", places)
    ajouter_jsonl(DATA / "articles.jsonl", lignes_articles)
    return len(places)


def collecter(cfg):
    from .collecte import recolter

    articles = lire_jsonl(DATA / "articles.jsonl")
    nouveaux, etat_flux = recolter(cfg["flux"], cfg["mots_cles"], {a["id"] for a in articles},
                                   cfg.get("lieux_mayotte", []))
    (DATA / "flux.json").write_text(json.dumps({"date": date.today().isoformat(), "flux": etat_flux},
                                               ensure_ascii=False, indent=1), encoding="utf-8")
    nouveaux = nouveaux[: cfg["claude"]["max_articles_par_jour"]]
    n = traiter(nouveaux, cfg)
    print(f"[bilan] {len(nouveaux)} articles lus, {n} faits ajoutés")


def rattraper(cfg, etat, aujourdhui):
    """Remonte les archives du corpus, une tranche de dates par passage."""
    from .rattrapage import recolter_archives

    r = cfg.get("rattrapage") or {}
    limite = date.fromisoformat(str(r.get("limite", "2024-01-01")))
    deja = etat.get("rattrapage_jusqua")          # plus ancienne date déjà couverte
    if deja:
        fin, mois = date.fromisoformat(deja), r.get("mois_par_passage", 1)
    else:
        fin, mois = aujourdhui, r.get("premier_lot_mois", 6)
    if not mois or fin <= limite:
        print(f"[rattrapage] rien à faire (couvert jusqu'au {deja or '—'}, limite {limite})")
        return
    debut = max(limite, fin - timedelta(days=round(30.44 * mois)))
    ids = {a["id"] for a in lire_jsonl(DATA / "articles.jsonl")}
    lus, etat_journaux = recolter_archives(cfg["flux"], cfg["mots_cles"], ids,
                                           cfg.get("lieux_mayotte", []), debut, fin)
    budget = r.get("max_articles_par_passage", 2000)
    a_traiter = lus[:budget]
    n = traiter(a_traiter, cfg, pause=r.get("pause_secondes", 1.2))
    # Budget épuisé : on reprendra au jour du dernier article lu.
    jusqua = date.fromisoformat(a_traiter[-1]["date_publication"]) if len(lus) > budget else debut
    etat["rattrapage_jusqua"] = jusqua.isoformat()
    etat["debut_collecte"] = min(etat["debut_collecte"], jusqua.isoformat())
    journal = lire_jsonl(DATA / "rattrapage.jsonl")
    ajouter_jsonl(DATA / "rattrapage.jsonl", [{
        "passage": aujourdhui.isoformat(), "du": debut.isoformat(), "au": fin.isoformat(),
        "articles_retenus": len(lus), "articles_lus_par_claude": len(a_traiter), "faits": n,
        "couvert_jusqua": jusqua.isoformat(), "journaux": etat_journaux}])
    print(f"[rattrapage] passage n° {len(journal) + 1} : du {debut} au {fin}, "
          f"{len(a_traiter)} articles lus par Claude, {n} faits ajoutés")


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
        if cfg.get("rattrapage"):
            rattraper(cfg, etat, aujourdhui)

    if cfg["publication"] == "mensuelle" and aujourdhui.day != 1 and (PUBLIC / "manifest.json").exists():
        print("[publication] mensuelle : carte inchangée aujourd'hui")
    else:
        evts = lire_jsonl(DATA / "evenements.jsonl")
        if not args.sans_collecte:
            from .geocodage import replacer
            evts, n = replacer(evts)
            if n:
                (DATA / "evenements.jsonl").write_text(
                    "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in evts), encoding="utf-8")
                print(f"[géocodage] {n} faits replacés au niveau du village")
        # Sources écartées par la charte : leurs faits restent archivés,
        # mais ne comptent pas dans la carte.
        exclues = tuple(cfg.get("sources_exclues_du_calcul", []))
        if exclues:
            avant = len(evts)
            evts = [e for e in evts if not all(s.startswith(exclues) for s in e.get("sources", []))]
            print(f"[charte] {avant - len(evts)} faits de sources écartées, non comptés")
        res = calculer(evts, cfg, aujourdhui, date.fromisoformat(etat["debut_collecte"]))
        tout_rendre(res, PUBLIC, cfg)
        etat["derniere_publication"] = aujourdhui.isoformat()
        print(f"[publication] {res['n_faits_90j']} faits sur 90 j, île : {res['p_ile']:.0%}")
    etat_p.write_text(json.dumps(etat, indent=1))


if __name__ == "__main__":
    main()
