// The base: a TTGO LoRa32 that hears the tracker and tells how far away it is and in which direction.
// Board: esp32:esp32:ttgo-lora32, revision V2.1 (1.6.1). Library: U8g2.
#include <U8g2lib.h>
#include <Wire.h>
#include "config.h"
#include "report.h"
#include "sx127x.h"

static const int32_t kLatitude = 474979000, kLongitude = 190402000;      // where the base stands, 1e-7 degrees
static U8G2_SSD1306_128X64_NONAME_F_HW_I2C oled(U8G2_R0, U8X8_PIN_NONE, OLED_SCL, OLED_SDA);
static Sx127x radio;
static Report last;
static uint32_t came, missed, broken, at, drawn;
static float metres, bearing;

static void show() {
  char line[32];
  oled.clearBuffer();
  oled.setFont(u8g2_font_6x12_tf);
  snprintf(line, sizeof line, "BASE  %lu of %lu", (unsigned long)came, (unsigned long)(came + missed));
  oled.drawStr(0, 10, line);
  oled.drawHLine(0, 13, 128);
  const uint32_t silent = (millis() - at) / 1000;
  if (!came) {
    oled.drawStr(0, 36, "nothing heard yet");
  } else {
    oled.setFont(u8g2_font_ncenB14_tr);
    if (!last.valid) snprintf(line, sizeof line, "no GPS fix");
    else if (metres < 1000) snprintf(line, sizeof line, "%.0f m", metres);
    else snprintf(line, sizeof line, "%.2f km", metres / 1000);
    oled.drawStr(0, 34, line);
    oled.setFont(u8g2_font_6x12_tf);
    if (last.valid) snprintf(line, sizeof line, "%.0f deg  %.1f km/h", bearing, last.speed / 10.0);
    else snprintf(line, sizeof line, "%u satellites", last.satellites);
    oled.drawStr(0, 48, line);
    if (silent > 10) snprintf(line, sizeof line, "SILENT for %lu s", (unsigned long)silent);
    else snprintf(line, sizeof line, "%d dBm  SNR %.1f dB", radio.rssi, radio.snr);
    oled.drawStr(0, 63, line);
  }
  oled.sendBuffer();
}

void setup() {
  Serial.begin(115200);
  pinMode(LED_BUILTIN, OUTPUT);
  oled.begin();
  if (!radio.begin(kFrequency, kSpreading, kPower)) {
    Serial.printf("base: no LoRa radio (version 0x%02X)\n", radio.version);
    for (;;) delay(1000);
  }
  Serial.printf("base: LoRa radio on %.3f MHz, SF%u, listening\n", kFrequency / 1e6, kSpreading);
  radio.listen();
  show();
}

void loop() {
  uint8_t bytes[64];
  const int length = radio.receive(bytes, sizeof bytes);
  Report r;
  if (length < 0) {
    broken++;
  } else if (length > 0 && r.read(bytes, length)) {
    digitalWrite(LED_BUILTIN, HIGH);
    const uint16_t step = (uint16_t)(r.number - last.number);
    if (came && step > 1 && step < 1000) missed += step - 1;             // more: the tracker has started again
    came++;
    last = r;
    at = millis();
    wayTo(kLatitude, kLongitude, r.latitude, r.longitude, &metres, &bearing);
    if (r.valid) {
      Serial.printf("base: %u from tracker %u: %.6f %.6f, %d m, %.1f km/h; %.0f m away at %.0f deg; %d dBm, SNR %.1f dB; %lu came, %lu missed\n", r.number,
                    r.id, r.latitude / 1e7, r.longitude / 1e7, r.altitude, r.speed / 10.0, metres, bearing, radio.rssi, radio.snr, (unsigned long)came,
                    (unsigned long)missed);
    } else {
      Serial.printf("base: %u from tracker %u: no GPS fix, %u satellites; %d dBm, SNR %.1f dB; %lu came, %lu missed\n", r.number, r.id, r.satellites,
                    radio.rssi, radio.snr, (unsigned long)came, (unsigned long)missed);
    }
    show();
    digitalWrite(LED_BUILTIN, LOW);
  } else if (millis() - drawn > 1000) {
    drawn = millis();
    if (came && millis() - at > 10000) show();
  }
  delay(2);
}
