// Mesh node for an ESP32: it has both radios, so it carries packets between the ESP8266 nodes (ESP-NOW) and the nRF52840 nodes
// (Bluetooth LE advertising). With GPIO13 to GND it also prints what it knows of the mesh every two seconds.
#include <WiFi.h>
#include <esp_bt.h>
#include <esp_mac.h>
#include <esp_now.h>
#include <esp_wifi.h>

#include "mesh.h"      // ../mesh.h: build.sh tells the compiler where it is; in the Arduino IDE copy it into this folder

static const int kReport = 13, kLed = 2, kSensor = 34, kChannel = 6;
static const uint8_t kAll[6] = {0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF};

extern "C" bool bleInUse() { return true; }                  // the core gives Bluetooth's memory away otherwise

struct Arrival {
  uint8_t data[MESH_SIZE];
  uint8_t length;
  int8_t strength;
};
static QueueHandle_t arrivals;
static mesh node;
static mesh_packet airing[8];                                // waiting for their turn as an advertisement
static uint8_t airingHead, airingCount;
static uint32_t airUntil, nextReport, nextSensor, ledOff;
static bool onAir;

static void arrived(const uint8_t* data, int length, int strength) {
  Arrival a;
  if (length < 10 || length > MESH_SIZE || data[0] != MESH_MAGIC) return;
  memcpy(a.data, data, length);
  a.length = length;
  a.strength = strength;
  xQueueSend(arrivals, &a, 0);
}

// -- Bluetooth: straight to the controller, no host stack needed for advertising and scanning ---------------------------------------
static void hci(uint16_t command, const uint8_t* data, uint8_t length) {
  uint8_t packet[4 + 64] = {1, (uint8_t)command, (uint8_t)(command >> 8), length};
  memcpy(packet + 4, data, length);
  for (int i = 0; i < 50 && !esp_vhci_host_check_send_available(); i++) delay(1);
  esp_vhci_host_send_packet(packet, 4 + length);
}

static int fromController(uint8_t* p, uint16_t length) {
  // event, LE meta, advertising report with one entry: type, address type, address, length, data, RSSI
  if (length < 14 || p[0] != 4 || p[1] != 0x3E || p[3] != 2 || p[4] != 1) return 0;
  const uint8_t size = p[13];
  const uint8_t* ad = p + 14;
  if (length < 15 + size) return 0;
  for (int i = 0; i + 1 < size && ad[i]; i += ad[i] + 1) {
    if (ad[i + 1] == 0xFF && ad[i] >= 4 && i + ad[i] < size && ad[i + 2] == 0xFF && ad[i + 3] == 0xFF) {
      arrived(ad + i + 4, ad[i] - 3, (int8_t)ad[size]);
    }
  }
  return 0;
}

static void bluetooth() {
  static esp_vhci_host_callback_t host = {[] {}, fromController};
  if (!btStartMode(BT_MODE_BLE)) {
    Serial.println("mesh: no Bluetooth");
    return;
  }
  esp_vhci_host_register_callback(&host);
  hci(0x0C03, nullptr, 0);                                    // reset
  delay(20);
  const uint8_t events[8] = {0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0x3F};
  hci(0x0C01, events, 8);
  const uint8_t advertising[15] = {0xA0, 0, 0xA0, 0, 3, 0, 0, 0, 0, 0, 0, 0, 0, 7, 0};      // 100 ms, not connectable
  hci(0x2006, advertising, sizeof advertising);
  const uint8_t scan[7] = {0, 0x50, 0, 0x50, 0, 0, 0};        // passive, 50 ms on each channel, without a break
  hci(0x200B, scan, sizeof scan);
  const uint8_t on[2] = {1, 0};                               // every packet, also those that look the same
  hci(0x200C, on, sizeof on);
}

static void air(const mesh_packet& packet) {
  uint8_t data[32] = {};
  data[1] = 3 + packet.length;
  data[2] = 0xFF;                                             // manufacturer's data, company 0xFFFF: for tests
  data[3] = data[4] = 0xFF;
  memcpy(data + 5, packet.data, packet.length);
  data[0] = 4 + packet.length;
  const uint8_t on = 1;
  hci(0x2008, data, sizeof data);
  hci(0x200A, &on, 1);
}

static void setAir(bool on) {
  const uint8_t value = on;
  hci(0x200A, &value, 1);
}

// -- ESP-NOW ------------------------------------------------------------------------------------------------------------------------
static void wifi() {
  WiFi.mode(WIFI_STA);
  esp_wifi_set_ps(WIFI_PS_MIN_MODEM);                         // the driver wants its pauses while Bluetooth is on
  esp_wifi_set_channel(kChannel, WIFI_SECOND_CHAN_NONE);
  esp_now_peer_info_t all = {};
  memcpy(all.peer_addr, kAll, 6);
  all.channel = kChannel;
  all.ifidx = WIFI_IF_STA;
  if (esp_now_init() != ESP_OK || esp_now_add_peer(&all) != ESP_OK) {
    Serial.println("mesh: no ESP-NOW");
    return;
  }
  esp_now_register_recv_cb([](const esp_now_recv_info_t* info, const uint8_t* data, int length) {
    arrived(data, length, info->rx_ctrl->rssi);
  });
}

static int print(const char* format, ...) {
  va_list list;
  va_start(list, format);
  const int n = Serial.vprintf(format, list);
  va_end(list);
  return n;
}

void setup() {
  Serial.begin(115200);
  pinMode(kReport, INPUT_PULLUP);
  pinMode(kLed, OUTPUT);
  arrivals = xQueueCreate(24, sizeof(Arrival));
  uint8_t mac[6];
  esp_read_mac(mac, ESP_MAC_BASE);
  mesh_start(&node, mac[5], MESH_ESP32, millis());
  wifi();
  bluetooth();
  Serial.printf("mesh: node %u (ESP32) on ESP-NOW channel %d and Bluetooth\n", node.id, kChannel);
}

void loop() {
  const uint32_t now = millis();
  Arrival a;
  while (xQueueReceive(arrivals, &a, 0)) {
    mesh_hear(&node, a.data, a.length, a.strength, now);
    digitalWrite(kLed, HIGH);
    ledOff = now + 15;
  }
  if ((int32_t)(now - ledOff) >= 0) digitalWrite(kLed, LOW);
  if ((int32_t)(now - nextSensor) >= 0) {
    nextSensor = now + 200;
    node.value = (int16_t)(1500 + analogRead(kSensor) * 3300 / 4095);  // 0.1 V for a degree: 0 V is 15, 0.5 V is 20 degrees; roughly, uncalibrated
  }
  mesh_packet packet;
  while (mesh_send(&node, now, &packet)) {
    esp_now_send(kAll, packet.data, packet.length);
    if (airingCount < 8) airing[(airingHead + airingCount++) % 8] = packet;
  }
  // one advertisement after the other, each on the air twice
  if ((int32_t)(now - airUntil) >= 0) {
    if (onAir) setAir(false);
    onAir = airingCount > 0;
    if (onAir) {
      air(airing[airingHead]);
      airingHead = (airingHead + 1) % 8;
      airingCount--;
      airUntil = now + 112;
    }
  }
  if (digitalRead(kReport) == LOW && (int32_t)(now - nextReport) >= 0) {
    nextReport = now + 2000;
    mesh_report(&node, now, print);
  }
  delay(1);
}
