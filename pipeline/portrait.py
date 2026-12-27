"""Écrans en portrait (240 × 320) pour la station v3 tenue à la verticale.

Mêmes calculs que les écrans paysage ; seule la mise en page change.
Fichiers écrits dans public/portrait/ avec leur propre manifest.json :
la station paysage actuelle continue de lire public/ sans rien changer.
"""
import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import to_rgba
from matplotlib.patches import PathPatch
from PIL import Image, ImageDraw

from .communes import LAT_MAX, LAT_MIN, LON_MAX, LON_MIN, communes, ile, vers_km
from .modele import niveau
from .rendu import (BLANC, COULEURS, CRENEAUX, FOND, GRIS, INHABITE, MOTS, NIVEAUX, PALIERS,
                    TRAIT, _bandeau_demo, _chemin, _mini_ile, _teinte, _virgule, date_fr, pct, police)

W, H = 240, 320
CARTE_HAUT, CARTE_BAS = 36, 254   # bande de la carte (titre au-dessus, légende dessous)
ROSE = "#e8336d"


def _enregistrer(img, dest, cfg):
    img.save(dest, "JPEG", quality=cfg["rendu"]["qualite_jpeg"], progressive=False, optimize=False)


def _fond_carte(dessiner, dest_png):
    """Dessine l'île entre le titre et la légende ; `dessiner(ax)` ajoute les couleurs."""
    fig = plt.figure(figsize=(W / 100, H / 100), dpi=100, facecolor=FOND)
    ax = fig.add_axes([0, 1 - CARTE_BAS / H, 1, (CARTE_BAS - CARTE_HAUT) / H], facecolor=FOND)
    patch = PathPatch(_chemin(ile()), transform=ax.transData, facecolor="none", edgecolor="none")
    ax.add_patch(patch)
    for art in dessiner(ax):
        art.set_clip_path(patch)
    ax.add_patch(PathPatch(_chemin(ile()), facecolor="none", edgecolor=TRAIT, lw=0.7))
    ax.set_xlim(LON_MIN, LON_MAX)
    ax.set_ylim(LAT_MIN, LAT_MAX)
    ax.set_aspect(1 / 0.9757)
    ax.axis("off")
    fig.savefig(dest_png, dpi=100, facecolor=FOND)
    plt.close(fig)
    img = Image.open(dest_png).convert("RGB")
    Path(dest_png).unlink()
    return img


# ── Écran 1 : la commune ──
def ecran_commune(c, res, dest, cfg, demo):
    mot, coul = niveau(c["p_point"])
    img = Image.new("RGB", (W, H), FOND)
    d = ImageDraw.Draw(img)
    d.text((12, 10), c["nom"].upper(), font=police(11, True), fill=BLANC)
    d.text((12, 26), date_fr(res["date"]), font=police(9), fill=GRIS)
    y_leg = 144
    if len(mot) > 12:            # « Rapport minoritaire » sur deux lignes
        l1, l2 = mot.split(" ", 1)
        d.text((12, 42), l1, font=police(26, True), fill=coul)
        d.text((12, 70), l2, font=police(26, True), fill=coul)
        d.text((10, 102), pct(c["p_point"]), font=police(38, True), fill=BLANC)
        img.paste(_mini_ile(c["centre"], (52, 62)), (178, 104))
        y_leg = 152
    else:
        d.text((12, 44), mot, font=police(28 if len(mot) > 8 else 32, True), fill=coul)
        d.text((10, 84), pct(c["p_point"]), font=police(44, True), fill=BLANC)
        img.paste(_mini_ile(c["centre"], (52, 62)), (178, 90))
    r = str(res["rayon_km"]).replace(".", ",")
    for i, l in enumerate(["probabilité qu'une agression", "soit relatée dans les "
                           f"{res['horizon_h']} h", f"à moins de {r} km du centre"]):
        d.text((12, y_leg + i * 12), l, font=police(10), fill=GRIS)
    d.line([12, 192, 228, 192], fill="#26323d")
    fleche = {1: "↗ hausse", -1: "↘ baisse", 0: "→ stable"}[c["tendance"]]
    lignes = [("Toute la commune", pct(c["p_commune"]), fleche),
              ("Abords des écoles", pct(c["p_ecoles"]), "")]
    if c["creneau"]:
        lignes.append(("Le plus souvent", CRENEAUX[c["creneau"]], ""))
    if res["axes"]:
        a, p = res["axes"][0]
        lignes.append(("Route la plus citée", a, pct(p)))
    y = 202
    for lab, val, extra in lignes:
        d.text((12, y), lab, font=police(10), fill=GRIS)
        d.text((128, y - 1), val, font=police(11, True), fill=BLANC)
        if extra:
            d.text((180, y + 1), extra, font=police(9), fill=GRIS)
        y += 19
    d.text((12, 290), "Ceci mesure ce que la presse raconte,", font=police(9), fill="#56636e")
    d.text((12, 302), "pas le danger réel.", font=police(9), fill="#56636e")
    if demo:
        _bandeau_demo(d, (W - 106, 12))
    _enregistrer(img, dest, cfg)


# ── Écran 2 : probabilité à 24 h ──
def carte(res, dest, cfg, demo):
    g = res["grille"]

    def couleurs(ax):
        cs = ax.contourf(g["lons"], g["lats"], g["P"], levels=NIVEAUX, colors=COULEURS, antialiased=True)
        li = ax.contour(g["lons"], g["lats"], g["P"], levels=[0.10, 0.25, 0.50], colors=FOND, linewidths=0.5)
        return [cs, li]
    img = _fond_carte(couleurs, dest.with_suffix(".tmp.png"))
    d = ImageDraw.Draw(img)
    d.text((8, 8), "PROBABILITÉ", font=police(11, True), fill=BLANC)
    d.text((8, 22), f"d'un fait relaté · {res['horizon_h']} h", font=police(9), fill=GRIS)
    y = 256
    for mot, coul in reversed(list(zip(MOTS, COULEURS))):
        d.rectangle([132, y, 142, y + 9], fill=coul)
        d.text((148, y - 2), mot, font=police(9), fill=BLANC)
        y += 13
    d.text((8, 256), "Île entière", font=police(9), fill=GRIS)
    d.text((8, 268), pct(res["p_ile"]), font=police(18, True), fill=niveau(res["p_ile"])[1])
    d.text((8, 294), date_fr(res["date"]), font=police(9), fill=GRIS)
    d.text((8, 306), f"{res['n_faits_90j']} faits / 90 j", font=police(9), fill=GRIS)
    if demo:
        _bandeau_demo(d, (W - 106, 8))
    _enregistrer(img, dest, cfg)


# ── Écran 3 : taux sur six mois ──
def chaleur(res, dest, cfg, demo, seuil=None):
    """`seuil` (facultatif, pour l'animation) : seuls les lieux dont le taux est
    sous ce seuil sont colorés, les autres restent gris. En faisant monter le
    seuil image après image, les couleurs se révèlent du vert au bourgogne."""
    g, ch = res["grille"], res["chaleur"]
    rgba = _teinte(ch["V"])
    if seuil is not None:
        gris = np.array(to_rgba(INHABITE))
        # fondu doux : un lieu passe du gris à sa couleur sur un demi-palier
        idx = np.interp(ch["V"], PALIERS, np.arange(len(PALIERS)))
        a = np.clip((seuil - idx) / 0.5, 0, 1)[..., None]
        rgba = rgba * a + gris * (1 - a)
    rgba[~ch["habite"]] = to_rgba(INHABITE)
    rgba[~ch["terre"]] = (0, 0, 0, 0)
    pas = g["lons"][1] - g["lons"][0]

    def couleurs(ax):
        return [ax.imshow(rgba, origin="lower", interpolation="bilinear",
                          extent=(g["lons"][0] - pas / 2, g["lons"][-1] + pas / 2,
                                  g["lats"][0] - pas / 2, g["lats"][-1] + pas / 2))]
    img = _fond_carte(couleurs, dest.with_suffix(".tmp.png"))
    d = ImageDraw.Draw(img)
    d.text((8, 8), "SIX MOIS", font=police(11, True), fill=BLANC)
    d.text((8, 22), "faits relatés pour 10 000 habitants", font=police(9), fill=GRIS)
    x_g, x_d, y0 = 10, 230, 258
    for x in range(x_g, x_d + 1):
        f = (x - x_g) / (x_d - x_g)
        v = np.interp(f, np.linspace(0, 1, len(PALIERS)), PALIERS)
        r, gg, b, _ = _teinte(v)
        if seuil is not None and f * (len(PALIERS) - 1) > seuil:
            r, gg, b, _ = to_rgba(INHABITE)
        d.line([(x, y0), (x, y0 + 9)], fill=(int(r * 255), int(gg * 255), int(b * 255)))
    for i, txt in enumerate(["0", "2", "5", "10", "20", "40+"]):
        x = x_g + i * (x_d - x_g) / (len(PALIERS) - 1)
        w = d.textlength(txt, font=police(8))
        d.text((min(max(x - w / 2, x_g), x_d - w), y0 + 12), txt, font=police(8), fill=BLANC)
    d.rectangle([10, 287, 20, 296], fill=INHABITE)
    d.text((26, 285), "inhabité", font=police(9), fill=GRIS)
    if ch.get("taux_ile") is not None:
        d.text((118, 285), "Île :", font=police(9), fill=GRIS)
        d.text((146, 282), _virgule(ch["taux_ile"]), font=police(13, True),
               fill=tuple(int(255 * c) for c in _teinte(ch["taux_ile"])[:3]))
    d.text((10, 306), f"{ch['n']} faits · {ch['jours']} j · {date_fr(res['date'])}", font=police(9), fill=GRIS)
    if demo:
        _bandeau_demo(d, (W - 106, 8))
    _enregistrer(img, dest, cfg)


# ── Écrans 4, 5, 6 (essai) : cartes en calques, trois calques au plus par écran ──
# Trois calques par écran : l'île se déploie, la lecture prend son temps.
# Liste provisoire, à remplacer par celle de l'auteur. « Meurtres » attend une
# catégorie « homicide » dans l'extraction. Un même fait peut figurer sur
# plusieurs calques du troisième écran (une agression sur la route, par ex.).
ECRANS_CALQUES = [
    ("LES PERSONNES", [
        ("MEURTRES", lambda e: e["type"] == "homicide"),
        ("VIOLENCES SEXUELLES", lambda e: e["type"] == "violence_sexuelle"),
        ("AGRESSIONS", lambda e: e["type"] in ("agression_physique", "vol_avec_violence")),
    ]),
    ("LA ROUTE", [
        ("RIXES", lambda e: e["type"] == "rixe_affrontement"),
        ("CAILLASSAGES", lambda e: e["type"] == "caillassage"),
        ("COUPEURS DE ROUTE", lambda e: e["type"] == "barrage_coupeurs_de_route"),
    ]),
    ("LES LIEUX", [
        ("INTRUSIONS", lambda e: e["type"] == "intrusion_etablissement"),
        ("ABORDS DES ÉCOLES", lambda e: e["abords_ecole"]),
        ("SUR LA ROUTE", lambda e: e["sur_route"]),
    ]),
]


def calques(res, dest, cfg, demo, titre, couches, rang, total, commune_reperee="M'Tsangamouji"):
    """Vue axonométrique éclatée, nord en haut, calques semi-transparents qui
    se chevauchent un peu (comme une planche d'architecte). Les faits restent
    toujours au premier plan."""
    k = 4
    base = Image.new("RGBA", (W * k, H * k), FOND)
    S, PROF, CISAIL = 5.0, 0.50, 0.26           # nord en haut, plateau incliné
    X0, Y0, DZ = -8, 44, 81

    def proj(x, y, n):
        return (X0 + x * S + y * S * CISAIL) * k, (Y0 + (44 - y) * S * PROF + n * DZ) * k
    geoms = getattr(ile().simplify(0.0008), "geoms", [ile().simplify(0.0008)])
    contours = [[vers_km(lo, la) for lo, la in g.exterior.coords] for g in geoms if g.area > 1e-6]
    cadre = [(3, 1), (38, 1), (38, 44), (3, 44)]        # au plus près de l'île
    pts = res["chaleur"]["points"]
    centre = {c["nom"]: vers_km(*c["centre"]) for c in communes()}
    n = len(couches)
    retenus = []
    for i in reversed(range(n)):                 # du bas vers le haut : le dessus voile
        nom, f = couches[i]
        cal = Image.new("RGBA", base.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(cal)
        d.polygon([proj(x, y, i) for x, y in cadre], fill=(8, 10, 14, 130), outline=(62, 70, 80, 255), width=k)
        for c in contours:
            d.line([proj(x, y, i) for x, y in c], fill=(138, 160, 178, 255), width=k, joint="curve")
        base = Image.alpha_composite(base, cal)
        retenus.append((i, nom, [e for e in pts if f(e)]))
    d = ImageDraw.Draw(base)
    if commune_reperee in centre:
        a, b = proj(*centre[commune_reperee], 0), proj(*centre[commune_reperee], n - 1)
        d.line([(a[0], a[1] - 8 * k), b], fill=(150, 160, 172, 150), width=k)
        w = d.textlength(commune_reperee.upper(), font=police(6 * k))
        d.text((a[0] - w / 2, a[1] - 17 * k), commune_reperee.upper(), font=police(6 * k), fill=GRIS,
               stroke_width=k, stroke_fill=FOND)
    for i, nom, sel in retenus:                  # faits par-dessus tous les calques
        for e in sel:
            px, py = proj(*vers_km(e["lon"], e["lat"]), i)
            r = (2.8 if e["precision"] == "lieu" else 2.1) * k
            d.ellipse([px - r, py - r, px + r, py + r], fill=ROSE if e["gravite"] == 3 else BLANC,
                      outline=FOND, width=k // 2)
    for i, nom, sel in retenus:                  # noms par-dessus tout
        lx, ly = proj(3, 44, i)
        nb = len(sel)
        d.text((10 * k, ly - 12 * k), f"{nom}  {nb if nb else '—'}", font=police(8 * k, True),
               fill=BLANC if nb else GRIS, stroke_width=k, stroke_fill=FOND)
    d.text((8 * k, 6 * k), titre, font=police(11 * k, True), fill=BLANC)
    d.text((W * k - 30 * k, 8 * k), f"{rang}/{total}", font=police(8 * k), fill=GRIS)
    d.text((8 * k, 21 * k), f"six mois · {len(pts)} faits", font=police(8 * k), fill=GRIS)
    d.ellipse([110 * k, 24 * k, 115 * k, 29 * k], fill=ROSE)
    d.text((119 * k, 21 * k), "arme, blessé grave, mort", font=police(8 * k), fill=GRIS)
    img = base.convert("RGB").resize((W, H), Image.LANCZOS)
    if demo:
        _bandeau_demo(ImageDraw.Draw(img), (W - 106, 8))
    _enregistrer(img, dest, cfg)


def animation_chaleur(res, dossier, cfg, demo, images=12):
    """Images de l'écran 3 qui révèlent les couleurs du vert au bourgogne.
    La station les joue à la suite, puis garde l'image complète (chaleur.jpg)."""
    noms = []
    for f in range(images):
        seuil = (f + 1) / images * (len(PALIERS) - 1) + 0.5
        nom = f"chaleur-{f + 1:02d}.jpg"
        chaleur(res, dossier / nom, cfg, demo, seuil=seuil if f < images - 1 else None)
        noms.append(nom)
    return noms


def tout_rendre_portrait(res, public, cfg, demo, version):
    (public / "communes").mkdir(parents=True, exist_ok=True)
    carte(res, public / "carte.jpg", cfg, demo)
    # Carte plate « Six mois » : gardée en réserve (chaleur.jpg), plus affichée.
    chaleur(res, public / "chaleur.jpg", cfg, demo)
    # 3e écran affiché : l'île en relief sur fond papier (choix de l'auteur, 27/12)
    from .relief import tout_relief
    ecran3, anim_ecran3 = tout_relief(res, public, cfg, demo, cfg["rendu"].get("animation_images", 12))
    for vieux in public.glob("chaleur-[0-9]*.jpg"):     # anciennes images du fondu à plat
        vieux.unlink()
    fichiers_calques = []
    for r, (titre, couches) in enumerate(ECRANS_CALQUES, 1):
        nom = f"calques-{r}.jpg"
        calques(res, public / nom, cfg, demo, titre, couches, r, len(ECRANS_CALQUES))
        fichiers_calques.append(nom)
    for c in res["communes"]:
        ecran_commune(c, res, public / "communes" / f"{c['slug']}.jpg", cfg, demo)
    manifeste = {
        # Suffixe : une station qui passe du paysage au portrait voit une version
        # différente et retélécharge ses images au lieu de garder les anciennes.
        "version": version + "-portrait", "date": res["date"], "orientation": "portrait",
        "fichiers": {"carte": "carte.jpg", "sources": ecran3, "six_mois_plat": "chaleur.jpg",
                     "calques": fichiers_calques},
        # Images à jouer avant l'écran fixe (≈ 2 images/s avec le SPI à 4 MHz)
        "animations": {"sources": anim_ecran3},
        "communes": {c["slug"]: f"communes/{c['slug']}.jpg" for c in res["communes"]},
        "resume": {c["slug"]: round(c["p_point"], 3) for c in res["communes"]},
    }
    (public / "manifest.json").write_text(json.dumps(manifeste, ensure_ascii=False, indent=1))
