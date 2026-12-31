// ESP-NOW: packets straight from board to board, without a router. They go to everybody on the channel; link.h drops the packets of
// strangers and repeats lost ones.
#include <WiFi.h>
#include <esp_now.h>
#include <esp_wifi.h>

#include "config.h"
#include "radio.h"

static RadioReceive handler;
static const uint8_t kEverybody[6] = {0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF};

static void received(const esp_now_recv_info_t*, const uint8_t* data, int size) {
  if (size > 0) handler(data, size_t(size));
}

bool radioBegin(RadioReceive receive) {
  handler = receive;
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);                       // asleep it would miss packets
  if (esp_wifi_set_channel(kWifiChannel, WIFI_SECOND_CHAN_NONE) != ESP_OK || esp_now_init() != ESP_OK) return false;
  esp_now_peer_info_t peer = {};
  memcpy(peer.peer_addr, kEverybody, 6);
  peer.channel = kWifiChannel;
  peer.ifidx = WIFI_IF_STA;
  return esp_now_register_recv_cb(received) == ESP_OK && esp_now_add_peer(&peer) == ESP_OK;
}

void radioSend(const uint8_t* packet, size_t size) { esp_now_send(kEverybody, packet, size); }

const char* radioName() { return "ESP-NOW"; }
