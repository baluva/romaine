#pragma once
// Identité du boîtier : ce qui est posé sur la balance et la zone de la sonde.
#define SITE "pilote"
#define PRODUCT "beurre"
#define ZONE "froid"
#define DEVICE "esp32-1"

// Balance : cellule de charge + HX711
#define HX_DOUT 32
#define HX_SCK 33
// Facteur à mesurer une fois : (lecture avec un poids connu - lecture à vide) / poids en kg
#define HX_COUNTS_PER_KG 21500.0f
#define HX_OFFSET 0L

// Sonde DS18B20 (résistance de 4,7 kOhm entre DATA et 3V3)
#define DS_PIN 4

// Lecteur RFID RC522 (SPI : SCK 18, MISO 19, MOSI 23)
#define RFID_SS 5
#define RFID_RST 27
// Interrupteur : ouvert = réception, fermé à la masse = mise au rebut
#define MODE_PIN 25

#define SAMPLE_MS 10000UL     // une mesure toutes les 10 s
#define BUFFER_SIZE 360       // une heure de mesures gardées si le Wi-Fi tombe
