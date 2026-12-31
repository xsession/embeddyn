// The car: an ESP32 with a BG96. It tells an MQTT server where it is, and its button (BOOT) opens and closes the gate by text message.
//   BG96 TX -> GPIO16, RX <- GPIO17, PWRKEY <- GPIO4 through a transistor, button GPIO0 to GND
// Board: esp32:esp32:esp32
#include "at.h"

static const int kKey = 4, kButton = 0;
static const char* kGate = "+15550101";
static const char* kServer = "broker.example";                // yours
static Modem modem(Serial1, "car");
static uint32_t next;
static bool connected, gateOpen, pressed;

static bool connect() {
  if (!modem.waitForNetwork("AT+CEREG?", 5000)) {
    Serial.println("car: no network");
    return false;
  }
  modem.ask("AT+QMTCLOSE=0");
  if (!modem.ask(String("AT+QMTOPEN=0,\"") + kServer + "\",1883") || !modem.news("+QMTOPEN:", 20000)) return false;
  if (!modem.ask("AT+QMTCONN=0,\"car\"") || !modem.news("+QMTCONN:", 10000)) return false;
  Serial.printf("car: connected to %s\n", kServer);
  return true;
}

void setup() {
  Serial.begin(115200);
  pinMode(kButton, INPUT_PULLUP);
  while (!modem.begin(16, 17, kKey, 115200, 700)) Serial.println("car: the BG96 does not answer, check its wires and its supply");
  modem.ask("AT+CGMR");
  Serial.printf("car: BG96, software %s\n", modem.answer.c_str());
  while (!modem.waitForNetwork("AT+CEREG?", 30000)) Serial.println("car: no network");
  modem.ask("AT+CNMI=2,1");
  modem.ask("AT+QGPS=1");
}

static void report() {
  if (!modem.ask("AT+QGPSLOC=2")) {
    Serial.printf("car: no position yet (%s)\n", modem.answer.c_str());
    return;
  }
  // +QGPSLOC: 103005.0,47.49790,19.04020,...
  const int a = modem.answer.indexOf(','), b = modem.answer.indexOf(',', a + 1), c = modem.answer.indexOf(',', b + 1);
  const String text = "{\"lat\":" + modem.answer.substring(a + 1, b) + ",\"lon\":" + modem.answer.substring(b + 1, c) + "}";
  if (!connected) connected = connect();
  if (!connected) return;
  connected = modem.give("AT+QMTPUB=0,0,0,0,\"cars/1/position\"", text) && modem.news("+QMTPUB:", 15000);
  Serial.printf("car: %s %s\n", connected ? "published" : "could NOT publish", text.c_str());
}

void loop() {
  const bool down = !digitalRead(kButton);
  if (down && !pressed) modem.sms(kGate, gateOpen ? "CLOSE" : "OPEN");
  pressed = down;
  const String line = modem.unasked();
  String from, text;
  if (line.startsWith("+CMTI:") && modem.readSms(line, from, text)) {
    Serial.printf("car: text message from %s: %s\n", from.c_str(), text.c_str());
    if (from == kGate) gateOpen = text.endsWith("open");
  }
  if (line.startsWith("+QMTSTAT:")) connected = false;
  if ((int32_t)(millis() - next) >= 0) {
    next = millis() + 5000;
    report();
  }
  delay(20);
}
