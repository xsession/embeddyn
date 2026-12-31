// A station: an ESP32 that looks which networks there are, joins the hub's, sends it readings, and reads
// the hub's Bluetooth service as a phone would.
#include <BLE.h>
#include <WiFi.h>
#include <WiFiUdp.h>

static const char* kName = "embeddyn-lab";
static const char* kPassword = "change-this-password";
static const uint16_t kPort = 4210;
static const int kLinkLed = 2, kTrafficLed = 18;
static const BLEUUID kService((uint16_t)0x181A), kTemperature((uint16_t)0x2A6E);

static WiFiUDP udp;
static BLEClient client;
static BLERemoteCharacteristic temperature;
static unsigned long nextReading, sentAt;
static uint32_t sent, answered;

static void scan() {
  const int found = WiFi.scanNetworks();
  for (int i = 0; i < found; i++) {
    Serial.printf("station: found \"%s\" channel %d, %d dBm, %s\n", WiFi.SSID(i).c_str(), WiFi.channel(i), WiFi.RSSI(i),
                  WiFi.encryptionType(i) == WIFI_AUTH_OPEN ? "open" : "protected");
  }
  if (found <= 0) Serial.println("station: found no network");
}

// Looks for the hub over Bluetooth and stays connected to it.
static void bluetooth() {
  BLEScan scanner = BLE.getScan();
  scanner.setActiveScan(true);
  scanner.setInterval(60);
  scanner.setWindow(60);
  BLEScan::Results results = scanner.startBlocking(1000);
  for (const BLEAdvertisedDevice& device : results) {
    if (!device.isAdvertisingService(kService)) continue;
    Serial.printf("station: Bluetooth \"%s\" %s, %d dBm\n", device.getName().c_str(), device.getAddress().toString().c_str(), device.getRSSI());
    client = BLE.createClient();
    if (!client.connect(device)) {
      Serial.println("station: Bluetooth connection failed");
      break;
    }
    BLERemoteService service = client.getService(kService);
    temperature = service ? service.getCharacteristic(kTemperature) : BLERemoteCharacteristic();
    break;
  }
  scanner.clearResults();
}

static void readBluetooth() {
  int16_t t = 0;
  if (!client || !client.isConnected()) {
    bluetooth();
  } else if (temperature && temperature.readValue((uint8_t*)&t, sizeof t) == sizeof t) {
    Serial.printf("station: over Bluetooth the hub says %.2f C\n", t / 100.0);
  } else {
    Serial.println("station: could not read over Bluetooth");
  }
}

// In a task of its own: a search or a connection that finds nobody takes seconds, and the readings over Wi-Fi go on meanwhile.
static void bluetoothTask(void*) {
  for (;;) {
    readBluetooth();
    delay(2000);
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(kLinkLed, OUTPUT);
  pinMode(kTrafficLed, OUTPUT);
  WiFi.mode(WIFI_STA);
  scan();
  WiFi.begin(kName, kPassword);
  if (WiFi.waitForConnectResult(15000) == WL_CONNECTED) {
    Serial.printf("station: joined, address %s, %d dBm\n", WiFi.localIP().toString().c_str(), WiFi.RSSI());
  } else {
    Serial.printf("station: could not join (%d)\n", WiFi.status());
  }
  udp.begin(kPort);
  if (BLE.begin("station")) {
    xTaskCreatePinnedToCore(bluetoothTask, "bluetooth", 8192, nullptr, 1, nullptr, 1);
  } else {
    Serial.println("station: no Bluetooth");
  }
}

void loop() {
  const bool joined = WiFi.status() == WL_CONNECTED;
  digitalWrite(kLinkLed, joined);
  if (joined && millis() >= nextReading) {
    nextReading = millis() + 500;
    const float degrees = 20.0f + (sent % 50) * 0.1f;
    udp.beginPacket(WiFi.gatewayIP(), kPort);
    udp.printf("esp32 %.2f", degrees);
    udp.endPacket();
    sentAt = millis();
    sent++;
    digitalWrite(kTrafficLed, HIGH);
  }
  char text[32];
  if (udp.parsePacket() > 0) {
    const int got = udp.read(text, sizeof text - 1);
    text[got > 0 ? got : 0] = 0;
    answered++;
    digitalWrite(kTrafficLed, LOW);
    Serial.printf("station: %lu sent, %lu answered, last after %lu ms, %d dBm\n", (unsigned long)sent, (unsigned long)answered,
                  millis() - sentAt, WiFi.RSSI());
  }
  delay(2);
}
