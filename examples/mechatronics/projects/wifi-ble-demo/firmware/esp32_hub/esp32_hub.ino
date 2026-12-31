// The hub: an ESP32 that opens a Wi-Fi network (WPA2), collects the stations' readings over UDP, and offers the last one over
// Bluetooth LE: in its advertising, and as a characteristic to read.
#include <BLE.h>
#include <WiFi.h>
#include <WiFiUdp.h>

static const char* kName = "embeddyn-lab";
static const char* kPassword = "change-this-password";      // use your own: anybody who reads this file knows it
static const uint16_t kPort = 4210;
static const int kLinkLed = 2, kTrafficLed = 18;

// Environmental Sensing, temperature in 0.01 degrees
static const BLEUUID kService((uint16_t)0x181A), kTemperature((uint16_t)0x2A6E);

static WiFiUDP udp;
static BLECharacteristic temperature;
static BLEAdvertising advertising;
static uint32_t readings;
static unsigned long lightOff;

static void advertise(int16_t value) {
  BLEAdvertisementData data;
  data.setFlags(BLEAdvFlag::GeneralDisc | BLEAdvFlag::BrEdrNotSupported);
  data.addServiceUUID(kService);
  data.setServiceData(kService, (const uint8_t*)&value, sizeof value);
  advertising.setAdvertisementData(data);
}

static void bluetooth() {
  if (!BLE.begin("embeddyn hub")) {
    Serial.println("hub: no Bluetooth");
    return;
  }
  BLEServer server = BLE.createServer();
  server.onDisconnect([](BLEServer s, const BLEConnInfo&, uint8_t) { s.startAdvertising(); });
  BLEService service = server.createService(kService);
  temperature = service.createCharacteristic(kTemperature, BLEProperty::Read | BLEProperty::Notify, BLEPermission::ReadOpen);
  const int16_t none = 0;
  temperature.setValue((const uint8_t*)&none, sizeof none);
  server.start();
  advertising = BLE.getAdvertising();
  advertise(0);
  BLEAdvertisementData name;
  name.setName("embeddyn hub");
  advertising.setScanResponseData(name);
  advertising.setInterval(100, 100);
  Serial.println(advertising.start() ? "hub: Bluetooth advertising" : "hub: Bluetooth cannot advertise");
}

void setup() {
  Serial.begin(115200);
  pinMode(kLinkLed, OUTPUT);
  pinMode(kTrafficLed, OUTPUT);
  WiFi.mode(WIFI_AP);
  const bool open = WiFi.softAP(kName, kPassword, 6);
  udp.begin(kPort);
  Serial.printf("hub: network \"%s\" %s, channel 6, %s\n", kName, open ? "open" : "FAILED", WiFi.softAPIP().toString().c_str());
  bluetooth();
}

void loop() {
  char text[64];
  const int size = udp.parsePacket();
  if (size > 0) {
    const int got = udp.read(text, sizeof text - 1);
    text[got > 0 ? got : 0] = 0;
    char from[16] = "";
    float degrees = 0;
    if (sscanf(text, "%15s %f", from, &degrees) == 2) {
      readings++;
      Serial.printf("hub: %s says %.2f C (%lu readings)\n", from, degrees, (unsigned long)readings);
      udp.beginPacket(udp.remoteIP(), udp.remotePort());
      udp.printf("ok %lu", (unsigned long)readings);
      udp.endPacket();
      int16_t value = (int16_t)lroundf(degrees * 100);
      temperature.setValue((const uint8_t*)&value, sizeof value);
      advertise(value);
      digitalWrite(kTrafficLed, HIGH);
      lightOff = millis() + 60;
    }
  }
  if (lightOff && millis() > lightOff) {
    digitalWrite(kTrafficLed, LOW);
    lightOff = 0;
  }
  digitalWrite(kLinkLed, WiFi.softAPgetStationNum() > 0);
  delay(2);
}
