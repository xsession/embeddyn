// The tracker: a TTGO LoRa32 with a NEO-6M GPS module sends where it is.
//   GPS TX -> GPIO34, GPS RX <- GPIO4, PPS -> GPIO39, VCC 3V3, GND
// Board: esp32:esp32:ttgo-lora32, revision V2.1 (1.6.1). Library: U8g2.
#include <U8g2lib.h>
#include <Wire.h>
#include "config.h"
#include "nmea.h"
#include "report.h"
#include "sx127x.h"

static const int kGpsRx = 34, kGpsTx = 4, kPps = 39;
static U8G2_SSD1306_128X64_NONAME_F_HW_I2C oled(U8G2_R0, U8X8_PIN_NONE, OLED_SCL, OLED_SDA);
static Sx127x radio;
static Nmea nmea;
static volatile uint32_t pulses;
static uint16_t number;
static uint32_t next;

static void IRAM_ATTR pulse() { pulses = pulses + 1; }

// A u-blox message with its check sum.
static void ubx(uint8_t group, uint8_t id, const uint8_t* data, uint8_t length) {
  uint8_t head[6] = {0xB5, 0x62, group, id, length, 0}, a = 0, b = 0;
  for (int i = 2; i < 6; i++) b += a += head[i];
  for (int i = 0; i < length; i++) b += a += data[i];
  Serial1.write(head, 6);
  Serial1.write(data, length);
  Serial1.write(a);
  Serial1.write(b);
}

// Asks the module which one it is.
static void identify() {
  char text[64] = "";
  uint8_t head[6] = {};
  ubx(0x0A, 0x04, nullptr, 0);
  for (const uint32_t start = millis(); millis() - start < 1500;) {
    if (!Serial1.available()) {
      delay(1);
      continue;
    }
    memmove(head, head + 1, 5);
    head[5] = Serial1.read();
    if (head[0] == 0xB5 && head[1] == 0x62 && head[2] == 0x0A && head[3] == 0x04) {
      const size_t got = Serial1.readBytes(text, 40);
      if (got == 40) {
        text[40] = 0;
        Serial.printf("tracker: GPS u-blox, software %s, hardware %s\n", text, text + 30);
        return;
      }
    }
  }
  Serial.println("tracker: no answer from the GPS module, check its wires");
}

static void show(const char* state) {
  const GpsFix& f = nmea.fix;
  char line[32];
  oled.clearBuffer();
  oled.setFont(u8g2_font_6x12_tf);
  snprintf(line, sizeof line, "TRACKER   %02u:%02u:%02u", f.hour, f.minute, f.second);
  oled.drawStr(0, 10, line);
  oled.drawHLine(0, 13, 128);
  if (f.valid) {
    snprintf(line, sizeof line, "%.5f", f.latitude / 1e7);
    oled.drawStr(0, 26, line);
    snprintf(line, sizeof line, "%.5f", f.longitude / 1e7);
    oled.drawStr(0, 38, line);
    snprintf(line, sizeof line, "%d m  %.1f km/h", f.altitude, f.speed / 10.0);
    oled.drawStr(0, 50, line);
  } else {
    oled.drawStr(0, 32, "no satellites yet");
  }
  snprintf(line, sizeof line, "%u sat  %s", f.satellites, state);
  oled.drawStr(0, 63, line);
  oled.sendBuffer();
}

void setup() {
  Serial.begin(115200);
  pinMode(LED_BUILTIN, OUTPUT);
  oled.begin();
  show("start");
  Serial1.begin(9600, SERIAL_8N1, kGpsRx, kGpsTx);
  pinMode(kPps, INPUT);
  attachInterrupt(kPps, pulse, RISING);
  if (!radio.begin(kFrequency, kSpreading, kPower)) {
    Serial.printf("tracker: no LoRa radio (version 0x%02X)\n", radio.version);
    show("NO RADIO");
    for (;;) delay(1000);
  }
  Serial.printf("tracker: LoRa radio on %.3f MHz, SF%u, %u dBm\n", kFrequency / 1e6, kSpreading, kPower);
  identify();
  for (uint8_t sentence : {1, 2, 3, 5}) {                      // GLL, GSA, GSV and VTG are not needed
    const uint8_t off[3] = {0xF0, sentence, 0};
    ubx(0x06, 0x01, off, 3);
  }
  next = millis() + 500;
}

void loop() {
  while (Serial1.available()) nmea.feed(Serial1.read());
  if ((int32_t)(millis() - next) < 0) {
    delay(2);
    return;
  }
  next += kEvery;
  const GpsFix& f = nmea.fix;
  Report r;
  r.id = 1;
  r.number = ++number;
  r.valid = f.valid;
  r.latitude = f.latitude;
  r.longitude = f.longitude;
  r.altitude = f.altitude;
  r.speed = f.speed;
  r.satellites = f.satellites;
  uint8_t bytes[Report::SIZE];
  r.write(bytes);
  digitalWrite(LED_BUILTIN, HIGH);
  const uint32_t start = millis();
  radio.send(bytes, sizeof bytes);
  digitalWrite(LED_BUILTIN, LOW);
  Serial.printf("tracker: sent %u in %lu ms, %s %.6f %.6f, %d m, %.1f km/h, %u satellites, %lu pulses, %lu broken sentences\n", r.number,
                millis() - start, r.valid ? "at" : "no fix, last", r.latitude / 1e7, r.longitude / 1e7, r.altitude, r.speed / 10.0, r.satellites,
                (unsigned long)pulses, (unsigned long)f.broken);
  char state[16];
  snprintf(state, sizeof state, "sent %u", r.number);
  show(state);
}
