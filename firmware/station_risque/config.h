// ───────────────────────────────────────────────────────────────
//  Réglages de la station — à adapter avant de téléverser
// ───────────────────────────────────────────────────────────────
#pragma once

// Adresse où GitHub Pages publie les écrans (garder le / final)
#define URL_BASE        "https://calvaria-rosario.github.io/station-risques/"

// Commune affichée par défaut (modifiable ensuite depuis le portail Wi-Fi)
// acoua bandraboua bandrele boueni chiconi chirongui dembeni dzaoudzi
// kani-keli koungou m-tsamboro m-tsangamouji mamoudzou ouangani
// pamandzi sada tsingoni
#define COMMUNE_DEFAUT  "mamoudzou"

// Version 2 (retenue) : secteur, sans interrupteur Pololu → 0
//   l'ESP32 dort (sommeil profond) et le bouton (GPIO33 ↔ GND) le réveille
// Version 1 : accu + interrupteur Pololu (zéro consommation au repos) → 1
#define MODE_ALIM_POLOLU 0

// ── Écran ILI9341 2,4" en SPI (bus VSPI de l'ESP32) ────────────
#define PIN_TFT_SCLK  18
#define PIN_TFT_MOSI  23
#define PIN_TFT_MISO  -1   // SDO (MISO) de l'écran : inutile, non branché
#define PIN_TFT_CS     5
#define PIN_TFT_DC    16
#define PIN_TFT_RST   17
#define PIN_TFT_BL    32   // rétroéclairage (via transistor si besoin)

// ── Commandes ──────────────────────────────────────────────────
#define PIN_BOUTON    33   // bouton vers GND, seulement en mode sans Pololu (réveil)
#define PIN_CONFIG     0   // bouton BOOT de la carte : appuyer pendant la connexion
                           // Wi-Fi (anneau clignotant) pour ouvrir le portail
#define PIN_POLOLU_OFF 25  // niveau haut = coupe l'alimentation (mode Pololu)
#define PIN_ANNEAU    26   // anneau lumineux du bouton via BC337 (facultatif)
#define PIN_BATTERIE  -1   // version 1 : 34 (pont 100 k / 100 k) ; version 2 : -1 (pas d'accu)

// ── Chorégraphie (millisecondes) ───────────────────────────────
#define DUREE_COMMUNE  11000
#define DUREE_CARTE    12000
#define DUREE_SOURCES   8000
#define LUMINOSITE       200   // 0 à 255

