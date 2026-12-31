// A station: an ESP8266 (ESP8266_RTOS_SDK) that joins the hub's network and sends it readings over UDP.
#include <stdio.h>
#include <string.h>

#include "driver/gpio.h"
#include "esp_event.h"
#include "esp_netif.h"
#include "esp_system.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/event_groups.h"
#include "freertos/task.h"
#include "lwip/sockets.h"
#include "nvs_flash.h"

#define NAME "embeddyn-lab"
#define PASSWORD "change-this-password"
#define PORT 4210
#define LINK_LED GPIO_NUM_2       // on the module, on when the pin is low
#define JOINED BIT0

static EventGroupHandle_t state;
static uint32_t hub;

static void on_event(void *unused, esp_event_base_t base, int32_t id, void *data)
{
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_START) {
        esp_wifi_connect();
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        printf("esp8266: not joined (reason %d), trying again\n", ((wifi_event_sta_disconnected_t *)data)->reason);
        xEventGroupClearBits(state, JOINED);
        gpio_set_level(LINK_LED, 1);
        esp_wifi_connect();
    } else if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        const ip_event_got_ip_t *got = data;
        hub = got->ip_info.gw.addr;
        printf("esp8266: joined, address %s\n", ip4addr_ntoa(&got->ip_info.ip));
        gpio_set_level(LINK_LED, 0);
        xEventGroupSetBits(state, JOINED);
    }
}

void app_main(void)
{
    ESP_ERROR_CHECK(nvs_flash_init());
    gpio_config_t led = {.pin_bit_mask = 1ULL << LINK_LED, .mode = GPIO_MODE_OUTPUT};
    gpio_config(&led);
    gpio_set_level(LINK_LED, 1);
    state = xEventGroupCreate();
    tcpip_adapter_init();
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    wifi_init_config_t setup = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&setup));
    esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, on_event, NULL);
    esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, on_event, NULL);
    wifi_config_t network = {.sta = {.ssid = NAME, .password = PASSWORD}};
    network.sta.threshold.authmode = WIFI_AUTH_WPA2_PSK;
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    ESP_ERROR_CHECK(esp_wifi_set_config(ESP_IF_WIFI_STA, &network));
    ESP_ERROR_CHECK(esp_wifi_start());
    printf("esp8266: looking for \"%s\"\n", NAME);

    int port = -1;
    unsigned sent = 0, answered = 0;
    for (;;) {
        xEventGroupWaitBits(state, JOINED, pdFALSE, pdTRUE, portMAX_DELAY);
        if (port < 0) {
            port = socket(AF_INET, SOCK_DGRAM, IPPROTO_IP);
            struct timeval patience = {.tv_sec = 0, .tv_usec = 300000};
            setsockopt(port, SOL_SOCKET, SO_RCVTIMEO, &patience, sizeof patience);
        }
        struct sockaddr_in to = {.sin_family = AF_INET, .sin_port = htons(PORT), .sin_addr.s_addr = hub};
        char text[48];
        const unsigned tenth = 180 + sent % 40;                      // 18.0 .. 21.9 degrees
        const int length = snprintf(text, sizeof text, "esp8266 %u.%u0", tenth / 10, tenth % 10);
        const TickType_t start = xTaskGetTickCount();
        sendto(port, text, length, 0, (struct sockaddr *)&to, sizeof to);
        sent++;
        const int got = recv(port, text, sizeof text - 1, 0);
        if (got > 0) {
            answered++;
        }
        wifi_ap_record_t ap;
        const int strength = esp_wifi_sta_get_ap_info(&ap) == ESP_OK ? ap.rssi : 0;
        printf("esp8266: %u sent, %u answered, last after %u ms, %d dBm\n", sent, answered,
               (unsigned)((xTaskGetTickCount() - start) * portTICK_PERIOD_MS), strength);
        vTaskDelay(pdMS_TO_TICKS(500));
    }
}
