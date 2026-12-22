/*
  Station de risque perçu — Mayotte
  ESP32 (WROOM) + écran ILI9341 2,4" SPI

  Rituel d'une consultation :
    appui → allumage → dernière image connue affichée tout de suite
    → connexion Wi-Fi → nouvelles images téléchargées si la version a changé
    → commune (11 s) → carte (12 s) → sources (8 s) → fondu → extinction.
  Un second appui pendant la séquence l'abrège et éteint la station.
  Bouton BOOT de l'ESP32 pressé pendant la connexion (anneau clignotant) :
  portail Wi-Fi « STATION-RISQUE ». (Ne pas le tenir AU MOMENT de l'allumage :
  l'ESP32 passerait en mode téléversement.)

  Bibliothèques (Gestionnaire de bibliothèques de l'IDE Arduino) :
    - LovyanGFX (lovyan03)       — écran + décodage JPEG depuis la mémoire flash
    - WiFiManager (tzapu)        — portail de configuration Wi-Fi
    - ArduinoJson (Benoît Blanchon, v7)
  Carte : « ESP32 Dev Module », cœur Arduino-ESP32 2.0.x ou 3.x.
  Partition : « Default 4MB with spiffs » (LittleFS utilise cette zone).
*/
#include <WiFi.h>
#include <WiFiManager.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <LittleFS.h>
#include <Preferences.h>
#include <ArduinoJson.h>
#include "driver/rtc_io.h"
#include "driver/gpio.h"
#define LGFX_USE_V1
#include <LovyanGFX.hpp>
#include "config.h"

// ── Description de l'écran pour LovyanGFX ─────────────────────
class LGFX : public lgfx::LGFX_Device {
  lgfx::Panel_ILI9341 _panel;   // si votre écran est un ST7789 : Panel_ST7789
  lgfx::Bus_SPI _bus;
  lgfx::Light_PWM _light;
 public:
  LGFX() {
    { auto c = _bus.config();
      c.spi_host = SPI3_HOST;  c.spi_mode = 0;
      c.freq_write = 10000000; c.freq_read = 16000000;  // 10 MHz : sûr avec des fils Dupont
      c.pin_sclk = PIN_TFT_SCLK; c.pin_mosi = PIN_TFT_MOSI;
      c.pin_miso = PIN_TFT_MISO; c.pin_dc = PIN_TFT_DC;
      c.dma_channel = SPI_DMA_CH_AUTO;
      _bus.config(c); _panel.setBus(&_bus); }
    { auto c = _panel.config();
      c.pin_cs = PIN_TFT_CS; c.pin_rst = PIN_TFT_RST; c.pin_busy = -1;
      c.panel_width = 240; c.panel_height = 320;
      c.readable = false; c.invert = false; c.rgb_order = false;
      _panel.config(c); }
    { auto c = _light.config();
      c.pin_bl = PIN_TFT_BL; c.invert = false; c.freq = 12000; c.pwm_channel = 7;
      _light.config(c); _panel.setLight(&_light); }
    setPanel(&_panel);
  }
};

LGFX lcd;
Preferences prefs;
String commune, version, dateDonnees;
bool enLigne = false;

// ── Petits outils ──────────────────────────────────────────────
#define LOG(...) do { Serial.printf("[station] " __VA_ARGS__); Serial.println(); } while (0)

void anneau(bool on) { digitalWrite(PIN_ANNEAU, on ? HIGH : LOW); }

bool configDemandee() { return digitalRead(PIN_CONFIG) == LOW; }  // BOOT appuyé

// Attend `ms`, mais un nouvel appui sur le bouton abrège la séquence
// (mode secteur ; en mode Pololu, c'est le Pololu qui coupe tout).
bool relache = false;
bool attendre(uint32_t ms) {
  uint32_t t0 = millis();
  while (millis() - t0 < ms) {
#if !MODE_ALIM_POLOLU
    bool appui = digitalRead(PIN_BOUTON) == LOW;
    if (!appui) relache = true;
    else if (relache) return false;
#endif
    delay(20);
  }
  return true;
}

void fondu(uint8_t de, uint8_t a, int ms = 600) {
  int pas = 30, n = ms / pas;
  for (int i = 0; i <= n; i++) { lcd.setBrightness(de + (a - de) * i / n); delay(pas); }
}

void message(const char* l1, const char* l2 = "", const char* l3 = "") {
  lcd.fillScreen(0x0841);
  lcd.setTextColor(0xEF7D, 0x0841);
  lcd.setFont(&fonts::DejaVu18); lcd.drawString(l1, 14, 70);
  lcd.setFont(&fonts::DejaVu12); lcd.drawString(l2, 14, 110); lcd.drawString(l3, 14, 130);
}

// Bandeau discret : batterie et état de la connexion
void incrustations() {
  lcd.setFont(&fonts::Font0);
  if (!enLigne && dateDonnees.length()) {
    String t = "hors ligne - donnees du " + dateDonnees;
    lcd.fillRect(0, 232, 320, 8, 0x0841);
    lcd.setTextColor(0xE9AD, 0x0841);
    lcd.drawString(t, 4, 232);
  }
#if PIN_BATTERIE >= 0
  {
    float v = analogReadMilliVolts(PIN_BATTERIE) * 2 / 1000.0;
    int niveau = constrain((int)((v - 3.4) / (4.15 - 3.4) * 14), 0, 14);
    uint16_t c = niveau < 3 ? 0xE9AD : 0x9CF3;
    lcd.drawRect(296, 228, 18, 9, c); lcd.fillRect(314, 231, 2, 3, c);
    lcd.fillRect(298, 230, niveau, 5, c);
  }
#endif
}

bool afficher(const char* chemin) {
  if (!LittleFS.exists(chemin)) return false;
  lcd.drawJpgFile(LittleFS, chemin, 0, 0);
  incrustations();
  return true;
}

// ── Réseau ─────────────────────────────────────────────────────
bool telecharger(const String& chemin, const char* dest) {
  WiFiClientSecure client;
  client.setInsecure();  // données publiques et non sensibles (voir dossier)
  HTTPClient http;
  http.setTimeout(12000);
  http.setFollowRedirects(HTTPC_STRICT_FOLLOW_REDIRECTS);
  if (!http.begin(client, String(URL_BASE) + chemin)) return false;
  int code = http.GET();
  LOG("GET %s -> %d", chemin.c_str(), code);
  if (code != 200) { http.end(); return false; }
  String tmp = String(dest) + ".tmp";
  File f = LittleFS.open(tmp, "w");
  int n = http.writeToStream(&f);
  f.close(); http.end();
  if (n <= 0) { LittleFS.remove(tmp); return false; }
  LittleFS.remove(dest);
  return LittleFS.rename(tmp, dest);
}

void mettreAJour() {
  if (!telecharger("manifest.json", "/manifest.json")) return;
  File f = LittleFS.open("/manifest.json", "r");
  JsonDocument doc;
  if (deserializeJson(doc, f)) { f.close(); return; }
  f.close();
  String v = doc["version"] | "";
  const char* fichierCommune = doc["communes"][commune] | (const char*)nullptr;
  if (!fichierCommune) { message("Commune inconnue :", commune.c_str(), "verifier le portail Wi-Fi"); delay(4000); return; }
  bool communeAbsente = !LittleFS.exists("/commune.jpg");
  if (v == version && !communeAbsente) return;  // rien de neuf
  anneau(true);
  bool ok = telecharger(fichierCommune, "/commune.jpg")
         && telecharger(doc["fichiers"]["carte"].as<String>(), "/carte.jpg")
         && telecharger(doc["fichiers"]["sources"].as<String>(), "/sources.jpg");
  if (ok) {
    version = v;
    dateDonnees = (const char*)(doc["date"] | "");
    prefs.putString("version", version);
    prefs.putString("date", dateDonnees);
  }
}

// Le démarrage du Wi-Fi tire un pic de courant qui peut faire perdre ses
// réglages à l'écran (image grise rayée) : on le réinitialise après.
// On renvoie seulement la configuration à la dalle : un second lcd.init()
// rattacherait le rétroéclairage à la PWM et l'éteindrait (cœur ESP32 3.x).
void reinitEcran() {
  lcd.getPanel()->init(true);
  lcd.setColorDepth(16);
  lcd.setRotation(1);
  lcd.setBrightness(LUMINOSITE);
}

void portail() {
  message("Configuration", "Rejoindre le reseau Wi-Fi", "STATION-RISQUE puis 192.168.4.1");
  fondu(0, LUMINOSITE, 300);
  WiFiManager wm;
  char buf[24];
  commune.toCharArray(buf, sizeof(buf));
  WiFiManagerParameter p("commune", "Commune (ex. mamoudzou, kani-keli)", buf, 23);
  wm.addParameter(&p);
  wm.setAPCallback([](WiFiManager*) {
    LOG("point d'acces actif, ecran reinitialise");
    delay(300);
    reinitEcran();
    message("Configuration", "Rejoindre le reseau Wi-Fi", "STATION-RISQUE puis 192.168.4.1");
  });
  wm.setConfigPortalTimeout(240);
  wm.setDebugOutput(true);
  wm.startConfigPortal("STATION-RISQUE");
  String c = String(p.getValue()); c.trim(); c.toLowerCase();
  if (c.length() && c != commune) {
    commune = c;
    prefs.putString("commune", commune);
    prefs.putString("version", "");  // force le téléchargement de la nouvelle commune
    version = "";
    LittleFS.remove("/commune.jpg");
  }
}

void eteindre() {
  LOG("extinction");
  fondu(LUMINOSITE, 0, 900);
  lcd.sleep();
  anneau(false);
  // Sans cela, pendant le sommeil profond la broche BL flotte et le module
  // allume son rétroéclairage : l'écran devient blanc.
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcDetach(PIN_TFT_BL);
#else
  ledcDetachPin(PIN_TFT_BL);
#endif
  pinMode(PIN_TFT_BL, OUTPUT);
  digitalWrite(PIN_TFT_BL, LOW);
  gpio_hold_en((gpio_num_t)PIN_TFT_BL);
  gpio_deep_sleep_hold_en();
  Serial.flush();
#if MODE_ALIM_POLOLU
  digitalWrite(PIN_POLOLU_OFF, HIGH);  // le Pololu coupe tout ; rien après cette ligne
  delay(500);
#endif
#if !MODE_ALIM_POLOLU
  // Mode sans Pololu : sommeil profond, réveil par le bouton (GPIO33 vers GND)
  rtc_gpio_pullup_en((gpio_num_t)PIN_BOUTON);   // garde le rappel au + pendant le sommeil
  rtc_gpio_pulldown_dis((gpio_num_t)PIN_BOUTON);
  esp_sleep_enable_ext0_wakeup((gpio_num_t)PIN_BOUTON, 0);
#endif
  // Repli si le Pololu n'a pas coupé : sommeil profond sans réveil
  esp_deep_sleep_start();
}

// ── Programme principal ────────────────────────────────────────
void setup() {
  gpio_hold_dis((gpio_num_t)PIN_TFT_BL);   // libère le rétroéclairage tenu pendant le sommeil
  pinMode(PIN_POLOLU_OFF, OUTPUT); digitalWrite(PIN_POLOLU_OFF, LOW);
  pinMode(PIN_ANNEAU, OUTPUT); anneau(true);
  pinMode(PIN_BOUTON, INPUT_PULLUP);
  pinMode(PIN_CONFIG, INPUT_PULLUP);
  Serial.begin(115200);
  delay(50);
  LOG("demarrage, cause du reveil : %d", (int)esp_sleep_get_wakeup_cause());

  lcd.init(); lcd.setRotation(1); lcd.setBrightness(0);
  LittleFS.begin(true);
  prefs.begin("station", false);
  commune = prefs.getString("commune", COMMUNE_DEFAUT);
  version = prefs.getString("version", "");
  dateDonnees = prefs.getString("date", "");

  // 1. Mémoire : la dernière image connue s'affiche immédiatement
  if (!afficher("/commune.jpg")) message("Station de risque percu", "premiere connexion...");
  fondu(0, LUMINOSITE);

  // 2. Le présent : Wi-Fi puis mise à jour
  WiFiManager wm;
  bool forcerPortail = !wm.getWiFiIsSaved();
  LOG("wifi enregistre : %s", forcerPortail ? "non" : "oui");
  if (!forcerPortail) {
    lcd.setFont(&fonts::Font0);
    lcd.fillRect(0, 222, 320, 18, 0x0841);
    lcd.setTextColor(0x9CF3, 0x0841);
    lcd.drawString("connexion Wi-Fi...  (BOOT = configurer)", 4, 227);
    WiFi.mode(WIFI_STA); WiFi.begin();
    uint32_t t0 = millis();
    while (WiFi.status() != WL_CONNECTED && millis() - t0 < 9000) {
      anneau((millis() / 300) % 2); delay(50);
      if (configDemandee()) { forcerPortail = true; break; }
    }
    // Laisser 2 s pour appuyer sur BOOT même si la connexion a été rapide
    while (!forcerPortail && millis() - t0 < 2000) {
      anneau((millis() / 300) % 2); delay(50);
      if (configDemandee()) forcerPortail = true;
    }
  }
  // Première mise en route : aucune image en mémoire et pas de connexion
  // → on ouvre le portail sans attendre qu'on pense à appuyer sur BOOT.
  if (!forcerPortail && WiFi.status() != WL_CONNECTED && !LittleFS.exists("/commune.jpg")) {
    LOG("pas de connexion ni de donnees : portail automatique");
    forcerPortail = true;
  }
  if (forcerPortail) { LOG("portail de configuration"); WiFi.disconnect(); portail(); }
  enLigne = WiFi.status() == WL_CONNECTED;
  LOG("en ligne : %s", enLigne ? "oui" : "non");
  if (enLigne) mettreAJour();
  WiFi.disconnect(true); WiFi.mode(WIFI_OFF);
  delay(100);
  reinitEcran();   // l'écran a pu être perturbé pendant le Wi-Fi
  anneau(true);

  // 3. La séquence
  if (!LittleFS.exists("/commune.jpg")) {
    message("Aucune donnee", "Appuyer sur BOOT pendant", "la connexion pour le Wi-Fi");
    delay(8000);
    eteindre();
  }
  afficher("/commune.jpg");
  if (attendre(DUREE_COMMUNE) && afficher("/carte.jpg") && attendre(DUREE_CARTE)
      && afficher("/sources.jpg")) attendre(DUREE_SOURCES);
  eteindre();
}

void loop() {}
