// The gate: an ESP32 with a SIM900. A text message opens or closes it, and it answers with one.
//   SIM900 TX -> GPIO16, RX <- GPIO17, PWRKEY <- GPIO4 through a transistor, relay (here an LED) on GPIO2
// Board: esp32:esp32:esp32
#include "at.h"

static const int kRelay = 2, kKey = 4;
static const char* kAllowed = "+15550102";                    // only this number may move the gate
static Modem modem(Serial1, "gate");

void setup() {
  Serial.begin(115200);
  pinMode(kRelay, OUTPUT);
  while (!modem.begin(16, 17, kKey, 9600, 1200)) Serial.println("gate: the SIM900 does not answer, check its wires and its supply");
  modem.ask("ATI");
  Serial.printf("gate: modem %s\n", modem.answer.c_str());
  while (!modem.waitForNetwork("AT+CREG?", 30000)) Serial.println("gate: no network");
  modem.ask("AT+CNMI=2,1");
  modem.ask("AT+CSQ");
  Serial.printf("gate: in the network, %s\n", modem.answer.c_str());
}

void loop() {
  const String line = modem.unasked();
  String from, text;
  if (line.startsWith("+CMTI:") && modem.readSms(line, from, text)) {
    Serial.printf("gate: text message from %s: %s\n", from.c_str(), text.c_str());
    text.toUpperCase();
    if (from != kAllowed) {
      Serial.println("gate: not on the list, nothing happens");
    } else if (text == "OPEN" || text == "CLOSE") {
      digitalWrite(kRelay, text == "OPEN");
      modem.sms(from, text == "OPEN" ? "gate is open" : "gate is closed");
    } else {
      modem.sms(from, "say OPEN or CLOSE");
    }
  }
  delay(20);
}
