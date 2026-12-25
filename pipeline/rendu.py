"""Étape 5 — Composer les écrans.

Toute la typographie se fait ici, côté serveur, en JPEG 320 × 240 :
accents, polices et mise en page sont libres, et l'ESP32 n'a plus qu'à
« projeter » des images. Pour changer l'esthétique de la station, c'est
ce fichier qu'on modifie, sans retoucher le boîtier.
"""
import json
from datetime import date
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402
from matplotlib.patches import PathPatch  # noqa: E402
from matplotlib.path import Path as MPath  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from .communes import LAT_MAX, LAT_MIN, LON_MAX, LON_MIN, ile  # noqa: E402
from .modele import niveau  # noqa: E402

W, H = 320, 240
FOND = "#0b1219"
MER = "#0b1622"
TERRE = "#16212b"
TRAIT = "#8aa0b2"
GRIS = "#7d8b97"
BLANC = "#e9eef2"
NIVEAUX = [0, 0.03, 0.10, 0.25, 0.50, 1.0001]
COULEURS = [niveau(p)[1] for p in (0.01, 0.05, 0.15, 0.3, 0.7)]
MOTS = [niveau(p)[0] for p in (0.01, 0.05, 0.15, 0.3, 0.7)]
MOIS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]
CRENEAUX = {"matin": "le matin", "midi": "à midi", "apres_midi": "l'après-midi", "soir": "le soir", "nuit": "la nuit"}


def police(taille, gras=False):
    f = font_manager.findfont(font_manager.FontProperties(family="DejaVu Sans", weight="bold" if gras else "normal"))
    return ImageFont.truetype(f, taille)


def date_fr(iso):
    d = date.fromisoformat(iso)
    return f"{d.day} {MOIS[d.month - 1]} {d.year}"


def pct(p):
    v = round(p * 100)
    return "< 1 %" if v < 1 else ("> 99 %" if v > 99 else f"{v} %")


def _chemin(geom):
    polys = getattr(geom, "geoms", [geom])
    verts, codes = [], []
    for p in polys:
        for anneau in [p.exterior, *p.interiors]:
            xy = list(anneau.coords)
            verts += xy
            codes += [MPath.MOVETO] + [MPath.LINETO] * (len(xy) - 2) + [MPath.CLOSEPOLY]
    return MPath(verts, codes)


def carte(res: dict, dest: Path, cfg: dict, demo: bool):
    fig = plt.figure(figsize=(W / 100, H / 100), dpi=100, facecolor=FOND)
    ax = fig.add_axes([0, 0, 202 / W, 1], facecolor=MER)
    g = res["grille"]
    cs = ax.contourf(g["lons"], g["lats"], g["P"], levels=NIVEAUX, colors=COULEURS, antialiased=True)
    patch = PathPatch(_chemin(ile()), transform=ax.transData, facecolor="none", edgecolor="none")
    ax.add_patch(patch)
    cs.set_clip_path(patch)
    lignes = ax.contour(g["lons"], g["lats"], g["P"], levels=[0.10, 0.25, 0.50], colors=FOND, linewidths=0.5)
    lignes.set_clip_path(patch)
    ax.add_patch(PathPatch(_chemin(ile()), facecolor="none", edgecolor=TRAIT, lw=0.7))
    ax.set_xlim(LON_MIN, LON_MAX)
    ax.set_ylim(LAT_MIN, LAT_MAX)
    ax.set_aspect(1 / 0.9757)  # cos(12,8°)
    ax.axis("off")
    fig.savefig(dest.with_suffix(".tmp.png"), dpi=100, facecolor=FOND)
    plt.close(fig)

    img = Image.open(dest.with_suffix(".tmp.png")).convert("RGB")
    dest.with_suffix(".tmp.png").unlink()
    d = ImageDraw.Draw(img)
    x0 = 208
    d.text((x0, 8), "PROBABILITÉ", font=police(11, True), fill=BLANC)
    d.text((x0, 22), f"d'un fait relaté · {res['horizon_h']} h", font=police(9), fill=GRIS)
    y = 44
    for mot, coul in reversed(list(zip(MOTS, COULEURS))):
        d.rectangle([x0, y, x0 + 12, y + 12], fill=coul)
        d.text((x0 + 18, y + (1 if len(mot) > 12 else 0)), mot, font=police(9 if len(mot) > 12 else 10), fill=BLANC)
        y += 18
    d.text((x0, y + 6), "Île entière", font=police(9), fill=GRIS)
    d.text((x0, y + 18), pct(res["p_ile"]), font=police(16, True), fill=niveau(res["p_ile"])[1])
    d.text((x0, 196), date_fr(res["date"]), font=police(9), fill=GRIS)
    d.text((x0, 209), f"{res['n_faits_90j']} faits relatés / 90 j", font=police(9), fill=GRIS)
    if res["amplification"]:
        d.text((x0, 222), "mode : écho médiatique", font=police(9), fill="#e8336d")
    if demo:
        _bandeau_demo(d, (6, 224))
    img.save(dest, "JPEG", quality=cfg["rendu"]["qualite_jpeg"], progressive=False, optimize=False)


def _mini_ile(point, taille=(70, 80)):
    """Silhouette de l'île avec un point sur la commune (dessin 4× puis réduit)."""
    k = 4
    w, h = taille[0] * k, taille[1] * k
    im = Image.new("RGB", (w, h), FOND)
    d = ImageDraw.Draw(im)

    def px(lon, lat):
        return ((lon - LON_MIN) / (LON_MAX - LON_MIN) * w, (LAT_MAX - lat) / (LAT_MAX - LAT_MIN) * h)
    for p in getattr(ile(), "geoms", [ile()]):
        d.polygon([px(*xy) for xy in p.exterior.coords], fill="#26323d", outline=TRAIT)
    x, y = px(*point)
    d.ellipse([x - 4 * k, y - 4 * k, x + 4 * k, y + 4 * k], fill=BLANC)
    return im.resize(taille, Image.LANCZOS)


def ecran_commune(c: dict, res: dict, dest: Path, cfg: dict, demo: bool):
    mot, coul = niveau(c["p_point"])
    img = Image.new("RGB", (W, H), FOND)
    d = ImageDraw.Draw(img)
    d.text((12, 8), f"{c['nom'].upper()}  ·  {date_fr(res['date'])}", font=police(10), fill=GRIS)
    if len(mot) > 12:            # « Rapport minoritaire » sur deux lignes
        l1, l2 = mot.split(" ", 1)
        d.text((12, 20), l1, font=police(24, True), fill=coul)
        d.text((12, 46), l2, font=police(24, True), fill=coul)
        d.text((12, 78), pct(c["p_point"]), font=police(40, True), fill=BLANC)
    else:
        d.text((12, 24), mot, font=police(30, True), fill=coul)
        d.text((12, 62), pct(c["p_point"]), font=police(46, True), fill=BLANC)
    r = res["rayon_km"]
    legende = ["probabilité qu'une", "agression soit relatée", f"dans les {res['horizon_h']} h à moins", f"de {str(r).replace('.', ',')} km du centre"]
    for i, l in enumerate(legende):
        d.text((168, 70 + i * 13), l, font=police(10), fill=GRIS)
    d.line([12, 128, 236, 128], fill="#26323d")
    fleche = {1: "↗ en hausse", -1: "↘ en baisse", 0: "→ stable"}[c["tendance"]]
    lignes = [
        ("Toute la commune", pct(c["p_commune"]), fleche),
        ("Abords des écoles", pct(c["p_ecoles"]), ""),
    ]
    if c["creneau"]:
        lignes.append(("Le plus souvent", CRENEAUX[c["creneau"]], ""))
    if res["axes"]:
        a, p = res["axes"][0]
        lignes.append((f"Route la plus citée", f"{a}", pct(p)))
    y = 136
    for lab, val, extra in lignes:
        d.text((12, y), lab, font=police(10), fill=GRIS)
        d.text((128, y - 1), val, font=police(11, True), fill=BLANC)
        if extra:
            d.text((182, y), extra, font=police(10), fill=GRIS)
        y += 18
    img.paste(_mini_ile(c["centre"]), (244, 132))
    d.text((12, 220), "Ceci mesure ce que la presse raconte, pas le danger réel.", font=police(9), fill="#56636e")
    if demo:
        _bandeau_demo(d)
    img.save(dest, "JPEG", quality=cfg["rendu"]["qualite_jpeg"], progressive=False, optimize=False)


def ecran_sources(res: dict, dest: Path, cfg: dict, demo: bool):
    img = Image.new("RGB", (W, H), FOND)
    d = ImageDraw.Draw(img)
    d.text((12, 10), "D'OÙ VIENNENT CES CHIFFRES", font=police(11, True), fill=BLANC)
    d.text((12, 28), f"{res['n_faits_90j']} faits relatés depuis 90 jours, collecte", font=police(9), fill=GRIS)
    d.text((12, 40), f"ouverte le {date_fr(res['debut_collecte'])}.", font=police(9), fill=GRIS)
    y = 60
    tot = sum(res["echos"].values()) or 1
    for src, n in res["echos"].most_common(5):
        nom = src.replace("Google Actualités · ", "Agrégateur · ")
        d.text((12, y), nom[:30], font=police(10), fill=BLANC)
        larg = int(110 * n / tot)
        d.rectangle([200, y + 2, 200 + larg, y + 11], fill="#f2c14e")
        d.text((204 + larg, y), str(n), font=police(9), fill=GRIS)
        y += 16
    texte = ["Une agression non relatée n'existe pas pour cette",
             "station ; un fait repris par quatre journaux n'y",
             "compte qu'une fois — sauf en mode « écho ».",
             "Les chiffres officiels de l'État (SSMSI) disent",
             "autre chose. L'écart entre les deux est l'œuvre."]
    y = max(y + 8, 150)
    for l in texte:
        d.text((12, y), l, font=police(9), fill=GRIS)
        y += 13
    if demo:
        _bandeau_demo(d, (W - 106, 224))
    img.save(dest, "JPEG", quality=cfg["rendu"]["qualite_jpeg"], progressive=False, optimize=False)


# ── 3e écran : taux sur six mois, sans limites administratives ──
# Vert = des habitants, aucun fait relaté ; puis jaune, orange, rouge,
# bourgogne. Gris = personne n'y vit. Échelle fixe (faits relatés pour
# 10 000 habitants en six mois) : une couleur garde son sens d'un mois à l'autre.
PALIERS = [0, 2, 5, 10, 20, 40]
TEINTES = ["#2f8f4e", "#e8d23a", "#f08a24", "#d7261e", "#8c1236", "#5a0a22"]
INHABITE = "#3b434c"


def _teinte(v):
    import numpy as np
    from matplotlib.colors import LinearSegmentedColormap
    cm = LinearSegmentedColormap.from_list("chaleur", list(zip(np.linspace(0, 1, len(TEINTES)), TEINTES)))
    return cm(np.interp(v, PALIERS, np.linspace(0, 1, len(PALIERS))))


def _virgule(x, d=1):
    return f"{x:.{d}f}".replace(".", ",")


def ecran_chaleur(res: dict, dest: Path, cfg: dict, demo: bool):
    import numpy as np
    from matplotlib.colors import to_rgba
    fig = plt.figure(figsize=(W / 100, H / 100), dpi=100, facecolor=FOND)
    ax = fig.add_axes([0, 0, 202 / W, 1], facecolor=MER)
    g, ch = res["grille"], res["chaleur"]
    rgba = _teinte(ch["V"])
    rgba[~ch["habite"]] = to_rgba(INHABITE)
    rgba[~ch["terre"]] = (0, 0, 0, 0)
    pas = g["lons"][1] - g["lons"][0]
    im = ax.imshow(rgba, origin="lower", interpolation="bilinear",
                   extent=(g["lons"][0] - pas / 2, g["lons"][-1] + pas / 2,
                           g["lats"][0] - pas / 2, g["lats"][-1] + pas / 2))
    patch = PathPatch(_chemin(ile()), transform=ax.transData, facecolor="none", edgecolor="none")
    ax.add_patch(patch)
    im.set_clip_path(patch)
    ax.add_patch(PathPatch(_chemin(ile()), facecolor="none", edgecolor=TRAIT, lw=0.7))
    ax.set_xlim(LON_MIN, LON_MAX)
    ax.set_ylim(LAT_MIN, LAT_MAX)
    ax.set_aspect(1 / 0.9757)
    ax.axis("off")
    fig.savefig(dest.with_suffix(".tmp.png"), dpi=100, facecolor=FOND)
    plt.close(fig)

    img = Image.open(dest.with_suffix(".tmp.png")).convert("RGB")
    dest.with_suffix(".tmp.png").unlink()
    d = ImageDraw.Draw(img)
    x0 = 208
    d.text((x0, 8), "SIX MOIS", font=police(11, True), fill=BLANC)
    d.text((x0, 22), "faits relatés", font=police(9), fill=GRIS)
    d.text((x0, 33), "pour 10 000 hab.", font=police(9), fill=GRIS)
    y_haut, y_bas = 54, 144
    for y in range(y_haut, y_bas + 1):
        f = (y_bas - y) / (y_bas - y_haut)
        v = np.interp(f, np.linspace(0, 1, len(PALIERS)), PALIERS)
        r, gg, b, _ = _teinte(v)
        d.line([(x0, y), (x0 + 12, y)], fill=(int(r * 255), int(gg * 255), int(b * 255)))
    for i, txt in enumerate(["aucun", "2", "5", "10", "20", "40 +"]):
        y = y_bas - i * (y_bas - y_haut) / (len(PALIERS) - 1)
        d.text((x0 + 18, y - 6), txt, font=police(9), fill=BLANC if i else "#7fd39a")
    d.rectangle([x0, 152, x0 + 12, 162], fill=INHABITE)
    d.text((x0 + 18, 151), "inhabité", font=police(9), fill=GRIS)
    if ch.get("taux_ile") is not None:
        d.text((x0, 174), "Île entière", font=police(9), fill=GRIS)
        d.text((x0, 186), _virgule(ch["taux_ile"]), font=police(13, True), fill=tuple(int(255 * c) for c in _teinte(ch["taux_ile"])[:3]))
    d.text((x0, 207), f"{ch['n']} faits · {ch['jours']} j", font=police(9), fill=GRIS)
    d.text((x0, 220), date_fr(res["date"]), font=police(9), fill=GRIS)
    if demo:
        _bandeau_demo(d, (6, 224))
    img.save(dest, "JPEG", quality=cfg["rendu"]["qualite_jpeg"], progressive=False, optimize=False)


def _bandeau_demo(d, xy=(W - 106, 8)):
    d.rectangle([0, 0, W, 3], fill="#e8336d")
    d.text(xy, "DONNÉES FICTIVES", font=police(9, True), fill="#e8336d")


def tout_rendre(res: dict, public: Path, cfg: dict, demo=False):
    (public / "communes").mkdir(parents=True, exist_ok=True)
    carte(res, public / "carte.jpg", cfg, demo)
    ecran_chaleur(res, public / "chaleur.jpg", cfg, demo)
    for c in res["communes"]:
        ecran_commune(c, res, public / "communes" / f"{c['slug']}.jpg", cfg, demo)
    manifeste = {
        # Date + heure : la station retélécharge même après un second calcul le même jour.
        "version": res["date"] + __import__("time").strftime("T%H%M%S") + ("-demo" if demo else ""),
        "date": res["date"],
        "fichiers": {"carte": "carte.jpg", "sources": "chaleur.jpg"},
        "communes": {c["slug"]: f"communes/{c['slug']}.jpg" for c in res["communes"]},
        "resume": {c["slug"]: round(c["p_point"], 3) for c in res["communes"]},
    }
    (public / "manifest.json").write_text(json.dumps(manifeste, ensure_ascii=False, indent=1))
    # Version portrait (240 × 320), servie dans public/portrait/ pour la station v3
    from .portrait import tout_rendre_portrait
    tout_rendre_portrait(res, public / "portrait", cfg, demo, manifeste["version"])
