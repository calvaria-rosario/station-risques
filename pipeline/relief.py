"""3e écran (portrait) : l'île en relief, sur fond papier.

Choix de l'auteur (27/12/2026) : le taux de faits relatés pour 10 000
habitants soulève l'île. Les reliefs montrent « une frontière qui empêche
les honnêtes gens de se rendre dans telle ou telle localité ».
Fond papier, sol vert profond (zones habitées sans faits relatés), vert-gris
pour les zones inhabitées, éclairage venu du nord-ouest.

Animation : l'île apparaît à plat, puis le relief monte de partout à la
fois, comme une marée qui s'élève ; les zones basses (vert, jaune) sont
vite complètes, les sommets bourgogne finissent de se dresser en dernier.
"""
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LightSource, to_rgba
from PIL import Image, ImageDraw
from scipy.ndimage import gaussian_filter, map_coordinates
from shapely import contains_xy

from .communes import LAT_MIN, LON_MIN, ile
from .modele import KM_PAR_DEG_LAT, KM_PAR_DEG_LON
from .rendu import PALIERS, _teinte, _bandeau_demo, date_fr, police

W, H = 240, 320
PAPIER = "#e6e2da"
ENCRE, ENCRE2 = "#1c2229", "#56606a"
SOL_INHABITE = "#86a07f"
SOL_HABITE_DENSE, SOL_HABITE_EPARS = "#2a7444", "#5e9b6c"
FIN = 2            # grille de dessin deux fois plus fine que la grille de calcul (≈ 100 m)
PUISSANCE = 1.35   # > 1 : sommets plus fins, bases plus évasées
# Cadre de la vue 3D (fractions de l'écran) : île centrée entre titre et jauge
AXES = [-0.41, -0.18, 1.72, 1.52]


def _grilles(res):
    """Grilles fines, calculées une fois par passage."""
    g, ch = res["grille"], res["chaleur"]
    lons, lats = np.array(g["lons"]), np.array(g["lats"])
    lo_f = np.linspace(lons[0], lons[-1], len(lons) * FIN)
    la_f = np.linspace(lats[0], lats[-1], len(lats) * FIN)
    LON, LAT = np.meshgrid(lo_f, la_f)
    fi = (LAT - lats[0]) / (lats[1] - lats[0])
    fj = (LON - lons[0]) / (lons[1] - lons[0])
    Vf = map_coordinates(ch["V"].astype(float), [fi, fj], order=1, mode="nearest")
    HABf = map_coordinates(ch["habite"].astype(float), [fi, fj], order=0, mode="nearest") > 0.5
    terre = contains_xy(ile(), LON, LAT)
    return {
        "X": (LON - LON_MIN) * KM_PAR_DEG_LON, "Y": (LAT - LAT_MIN) * KM_PAR_DEG_LAT,
        "V": Vf, "hab": HABf, "terre": terre,
        "bord": gaussian_filter(terre.astype(float), 2.0).clip(0, 1),
        "dens": gaussian_filter(HABf.astype(float), 3).clip(0, 1),
        "Z": np.where(terre, Vf, 0) ** PUISSANCE,
    }


def relief(res, dest, cfg, demo, montee=None, G=None):
    """`montee` (animation) : de 0 (île à plat) à 1 (relief complet)."""
    G = G or _grilles(res)
    ch = res["chaleur"]
    Zmax = G["Z"].max() * 1.15 or 1
    Z = G["Z"].copy()
    v_atteint = None
    if montee is not None:
        plafond = montee * G["Z"].max()
        Z = np.minimum(Z, plafond)                       # le relief monte, écrêté
        v_atteint = plafond ** (1 / PUISSANCE)           # taux déjà « dressé »
    Z = Z * G["bord"]

    # pendant la montée, chaque lieu prend la couleur de sa hauteur du moment :
    # les sommets passent du jaune au rouge puis au bourgogne en se dressant
    cols = _teinte(G["V"] if v_atteint is None else np.minimum(G["V"], v_atteint))
    plat = Z < 0.02 * Zmax
    hab = G["hab"]
    dense, epars = np.array(to_rgba(SOL_HABITE_DENSE)), np.array(to_rgba(SOL_HABITE_EPARS))
    sol = epars + (dense - epars) * G["dens"][..., None]
    cols[plat & hab] = sol[plat & hab]
    cols[plat & ~hab] = to_rgba(SOL_INHABITE)
    ombre = LightSource(azdeg=300, altdeg=40).hillshade(Z, vert_exag=1.0, dx=0.1, dy=0.1)
    cols[..., :3] = (cols[..., :3] * (0.45 + 0.75 * ombre[..., None])).clip(0, 1)
    cols[~G["terre"]] = (0, 0, 0, 0)

    fig = plt.figure(figsize=(W / 100, H / 100), dpi=100, facecolor=PAPIER)
    ax = fig.add_axes(AXES, projection="3d", facecolor=PAPIER)
    ax.plot_surface(G["X"], G["Y"], Z, facecolors=cols, rstride=1, cstride=1,
                    linewidth=0, antialiased=False, shade=False)
    ax.set_box_aspect((37, 44, 15))
    ax.set_xlim(2, 39)
    ax.set_ylim(0, 44)
    ax.set_zlim(0, Zmax)
    ax.view_init(elev=44, azim=-80)
    ax.set_axis_off()
    tmp = dest.with_suffix(".tmp.png")
    fig.savefig(tmp, dpi=100, facecolor=PAPIER)
    plt.close(fig)
    img = Image.open(tmp).convert("RGB")
    tmp.unlink()

    d = ImageDraw.Draw(img)
    d.text((8, 6), "SIX MOIS", font=police(11, True), fill=ENCRE)
    d.text((8, 21), "faits relatés / habitants", font=police(8), fill=ENCRE2)
    x_g, x_d, y0 = 10, 132, 298
    for x in range(x_g, x_d):
        f = (x - x_g) / (x_d - x_g)
        v = np.interp(f, np.linspace(0, 1, len(PALIERS)), PALIERS)
        if v_atteint is not None and v > max(v_atteint, 0.01):
            r, gg, b = 0.78, 0.77, 0.74            # barre encore « vierge »
        else:
            r, gg, b, _ = _teinte(v)
        d.line([(x, y0), (x, y0 + 6)], fill=(int(r * 255), int(gg * 255), int(b * 255)))
    for f, t in [(0, "0"), (0.4, "5"), (0.8, "20"), (1, "40")]:
        d.text((x_g + f * (x_d - x_g) - 4, y0 + 8), t, font=police(7), fill=ENCRE2)
    d.text((150, y0 - 1), "pour 10 000 hab.", font=police(7), fill=ENCRE2)
    if ch.get("taux_ile") is not None:
        d.text((150, y0 + 8), f"île : {ch['taux_ile']:.1f}".replace(".", ","), font=police(7, True), fill=ENCRE)
    d.text((W - 8 - d.textlength(date_fr(res["date"]), font=police(7)), 9), date_fr(res["date"]),
           font=police(7), fill=ENCRE2)
    if demo:
        _bandeau_demo(d, (W - 106, 24))
    img.save(dest, "JPEG", quality=cfg["rendu"]["qualite_jpeg"], progressive=False, optimize=False)


def tout_relief(res, dossier, cfg, demo, images=12):
    """Écran fixe + images de l'animation. Renvoie (fixe, [images])."""
    G = _grilles(res)
    relief(res, dossier / "relief.jpg", cfg, demo, G=G)
    noms = []
    for f in range(images):
        montee = (f / max(images - 1, 1)) ** 1.6     # lent au départ, puis les sommets
        nom = f"relief-{f + 1:02d}.jpg"
        relief(res, dossier / nom, cfg, demo, montee=montee, G=G)
        noms.append(nom)
    return "relief.jpg", noms
