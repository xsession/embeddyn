// Mesh node for an ESP8266 (ESP8266_RTOS_SDK): ESP-NOW only. Its analog input is the sensor.
#include <stdio.h>
#include <string.h>

#include "driver/adc.h"
#include "driver/gpio.h"
#include "esp_event.h"
#include "esp_now.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/task.h"
#include "nvs_flash.h"

#include "mesh.h"

#define CHANNEL 6
#define LED GPIO_NUM_2                // on the module, on when the pin is low

typedef struct {
    uint8_t length;
    int8_t strength;
    uint8_t data[MESH_SIZE];
} arrival;

static const uint8_t all[6] = {0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF};
static QueueHandle_t arrivals;
static mesh node;

// The strength of a frame is known only to the radio's monitor, and while that is on this chip gives ESP-NOW nothing. So the node takes
// its ESP-NOW packets out of the monitor's frames: header (24), "vendor" and maker (4), a random number (4), then the element
// DD length 18-FE-34 04 01 data.
static void monitor(void *buffer, wifi_promiscuous_pkt_type_t type)
{
    const wifi_promiscuous_pkt_t *packet = buffer;
    const uint8_t *frame = packet->payload;
    static const uint8_t maker[4] = {0x7F, 0x18, 0xFE, 0x34};
    if (type != WIFI_PKT_MGMT || frame[0] != 0xD0 || memcmp(frame + 24, maker, 4) || frame[32] != 0xDD || memcmp(frame + 34, maker + 1, 3)
        || frame[37] != 4 || frame[33] < 5 || frame[33] - 5 > MESH_SIZE) {
        return;
    }
    arrival a = {.length = (uint8_t)(frame[33] - 5), .strength = packet->rx_ctrl.rssi};
    memcpy(a.data, frame + 39, a.length);
    xQueueSend(arrivals, &a, 0);
}

void app_main(void)
{
    ESP_ERROR_CHECK(nvs_flash_init());
    gpio_config_t led = {.pin_bit_mask = 1ULL << LED, .mode = GPIO_MODE_OUTPUT};
    gpio_config(&led);
    adc_config_t adc = {.mode = ADC_READ_TOUT_MODE, .clk_div = 8};
    adc_init(&adc);
    arrivals = xQueueCreate(24, sizeof(arrival));

    tcpip_adapter_init();
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    wifi_init_config_t setup = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&setup));
    ESP_ERROR_CHECK(esp_wifi_set_storage(WIFI_STORAGE_RAM));
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    ESP_ERROR_CHECK(esp_wifi_start());
    esp_wifi_set_ps(WIFI_PS_NONE);
    const wifi_promiscuous_filter_t only = {.filter_mask = WIFI_PROMIS_FILTER_MASK_MGMT};
    esp_wifi_set_promiscuous_filter(&only);
    esp_wifi_set_promiscuous_rx_cb(monitor);
    esp_wifi_set_promiscuous(true);
    ESP_ERROR_CHECK(esp_wifi_set_channel(CHANNEL, WIFI_SECOND_CHAN_NONE));
    ESP_ERROR_CHECK(esp_now_init());
    esp_now_peer_info_t peer = {.channel = CHANNEL, .ifidx = ESP_IF_WIFI_STA};
    memcpy(peer.peer_addr, all, 6);
    ESP_ERROR_CHECK(esp_now_add_peer(&peer));

    uint8_t mac[6];
    esp_efuse_mac_get_default(mac);
    uint32_t now = (uint32_t)(esp_timer_get_time() / 1000), next = 0, off = 0;
    mesh_start(&node, mac[5], MESH_ESP8266, now);
    printf("mesh: node %u (ESP8266) on ESP-NOW channel %d\n", node.id, CHANNEL);
    for (;;) {
        arrival a;
        const int got = xQueueReceive(arrivals, &a, 1);
        now = (uint32_t)(esp_timer_get_time() / 1000);
        if (got) {
            mesh_hear(&node, a.data, a.length, a.strength, now);
            gpio_set_level(LED, 0);
            off = now + 15;
        } else if ((int32_t)(now - off) >= 0) {
            gpio_set_level(LED, 1);
        }
        mesh_packet packet;
        while (mesh_send(&node, now, &packet)) {
            uint16_t raw = 0;
            adc_read(&raw);                                     // 0..1023 for 0..1 V
            node.value = (int16_t)(1500 + raw * 1000 / 1023);   // 0.1 V for a degree: 0 V is 15, 0.5 V is 20 degrees
            esp_now_send(all, packet.data, packet.length);
        }
        if ((int32_t)(now - next) >= 0) {
            next = now + 5000;
            mesh_report(&node, now, printf);
        }
    }
}
