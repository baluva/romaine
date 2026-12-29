// SmartStock : balance, sonde de température et lecteur RFID vers MQTT.
// Chaque mesure est horodatée puis mise en file ; elle n'en sort qu'une fois envoyée.
// Une coupure de Wi-Fi retarde donc les mesures sans les perdre (dans la limite de BUFFER_SIZE).
#include <Arduino.h>
#include <DallasTemperature.h>
#include <HX711.h>
#include <MFRC522.h>
#include <OneWire.h>
#include <PubSubClient.h>
#include <SPI.h>
#include <WiFi.h>
#include <time.h>

#include "config.h"
#if __has_include("secrets.h")
#include "secrets.h"
#else
#include "secrets.example.h"
#endif

enum Kind : uint8_t { WEIGHT, TEMP };
struct Sample { time_t ts; uint32_t seq; float value; Kind kind; };

static Sample queue_[BUFFER_SIZE];
static size_t head_ = 0, count_ = 0;
static uint32_t seq_ = 0, boot_ = 0;

static WiFiClient net;
static PubSubClient mqtt(net);
static HX711 scale;
static OneWire wire(DS_PIN);
static DallasTemperature probe(&wire);
static MFRC522 rfid(RFID_SS, RFID_RST);

static void push(Kind kind, float value) {
  if (count_ == BUFFER_SIZE) {  // file pleine : on sacrifie la plus ancienne
    head_ = (head_ + 1) % BUFFER_SIZE;
    count_--;
  }
  queue_[(head_ + count_++) % BUFFER_SIZE] = {time(nullptr), ++seq_, value, kind};
}

static void isoTime(time_t t, char *out, size_t n) {
  struct tm tmv;
  gmtime_r(&t, &tmv);
  strftime(out, n, "%Y-%m-%dT%H:%M:%SZ", &tmv);
}

static bool send(const Sample &s) {
  char topic[80], body[160], ts[24];
  isoTime(s.ts, ts, sizeof ts);
  snprintf(topic, sizeof topic, "smartstock/%s/%s/%s", SITE, s.kind == WEIGHT ? "weight" : "temp", s.kind == WEIGHT ? PRODUCT : ZONE);
  snprintf(body, sizeof body, "{\"device\":\"%s\",\"boot\":%lu,\"seq\":%lu,\"ts\":\"%s\",\"value\":%.3f}",
           DEVICE, (unsigned long)boot_, (unsigned long)s.seq, ts, s.value);
  return mqtt.publish(topic, body);
}

// Médiane de 5 lectures : un choc sur le plan de travail ne fausse pas la mesure.
static bool readWeight(float &kg) {
  long v[5];
  for (long &x : v) {
    if (!scale.wait_ready_timeout(300)) return false;
    x = scale.read();
  }
  std::sort(v, v + 5);
  kg = (v[2] - HX_OFFSET) / HX_COUNTS_PER_KG;
  return true;
}

static void sample() {
  float kg;
  if (readWeight(kg)) push(WEIGHT, kg);
  else Serial.println("balance : pas de réponse du HX711");

  probe.requestTemperatures();
  float c = probe.getTempCByIndex(0);
  // -127 = sonde débranchée, 85 = valeur de mise sous tension : ce ne sont pas des températures
  if (c > -120 && c != 85.0f) push(TEMP, c);
  else Serial.println("sonde : lecture invalide");
}

static void pollRfid() {
  if (!rfid.PICC_IsNewCardPresent() || !rfid.PICC_ReadCardSerial()) return;
  char code[21] = "";
  for (byte i = 0; i < rfid.uid.size && i < 10; i++) snprintf(code + 2 * i, 3, "%02X", rfid.uid.uidByte[i]);
  rfid.PICC_HaltA();
  char body[200], ts[24], topic[60];
  isoTime(time(nullptr), ts, sizeof ts);
  snprintf(topic, sizeof topic, "smartstock/%s/scan", SITE);
  snprintf(body, sizeof body, "{\"device\":\"%s-rfid\",\"ts\":\"%s\",\"code\":\"%s\",\"mode\":\"%s\"}", DEVICE, ts, code,
           digitalRead(MODE_PIN) == LOW ? "discard" : "receive");
  if (!mqtt.publish(topic, body)) Serial.println("scan non envoyé, à refaire");
}

static void keepConnected() {
  static uint32_t last = 0;
  if (mqtt.connected() || millis() - last < 5000) return;
  last = millis();
  if (WiFi.status() != WL_CONNECTED) { WiFi.reconnect(); return; }
  if (!mqtt.connect(DEVICE, MQTT_USER, MQTT_PASSWORD)) Serial.printf("MQTT : erreur %d\n", mqtt.state());
}

void setup() {
  Serial.begin(115200);
  pinMode(MODE_PIN, INPUT_PULLUP);
  scale.begin(HX_DOUT, HX_SCK);
  probe.begin();
  SPI.begin();
  rfid.PCD_Init();
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setBufferSize(512);
  configTime(0, 0, "pool.ntp.org");
}

void loop() {
  static uint32_t last = 0;
  bool clockReady = time(nullptr) > 1700000000;  // pas de mesure sans heure fiable
  if (clockReady && boot_ == 0) boot_ = time(nullptr);
  keepConnected();
  mqtt.loop();
  if (clockReady && millis() - last >= SAMPLE_MS) {
    last = millis();
    sample();
  }
  while (count_ && mqtt.connected() && send(queue_[head_])) {
    head_ = (head_ + 1) % BUFFER_SIZE;
    count_--;
  }
  if (clockReady && mqtt.connected()) pollRfid();
  delay(20);
}
