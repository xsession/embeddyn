/* Mesh node for an nRF52840 (SuperMini; Zephyr): Bluetooth LE advertising and scanning only. The voltage on P0.02 is the sensor. */
#include <zephyr/bluetooth/bluetooth.h>
#include <zephyr/bluetooth/hci.h>
#include <zephyr/drivers/adc.h>
#include <zephyr/drivers/gpio.h>
#include <zephyr/kernel.h>
#include <zephyr/sys/printk.h>
#include <hal/nrf_ficr.h>
#include <stdarg.h>

#include "mesh.h"

struct arrival {
    uint8_t length;
    int8_t strength;
    uint8_t data[MESH_SIZE];
};
K_MSGQ_DEFINE(arrivals, sizeof(struct arrival), 24, 4);

static const struct gpio_dt_spec led = GPIO_DT_SPEC_GET(DT_ALIAS(led0), gpios);
static const struct device *const adc = DEVICE_DT_GET(DT_NODELABEL(adc));
static mesh node;

static bool field(struct bt_data *data, void *user)
{
    const struct arrival *from = user;
    if (data->type == BT_DATA_MANUFACTURER_DATA && data->data_len > 2 && data->data_len - 2 <= MESH_SIZE && data->data[0] == 0xFF
        && data->data[1] == 0xFF) {
        struct arrival a = {.length = data->data_len - 2, .strength = from->strength};
        memcpy(a.data, data->data + 2, a.length);
        k_msgq_put(&arrivals, &a, K_NO_WAIT);
    }
    return true;
}

static void heard(const bt_addr_le_t *address, int8_t rssi, uint8_t type, struct net_buf_simple *data)
{
    struct arrival a = {.strength = rssi};
    ARG_UNUSED(address);
    ARG_UNUSED(type);
    bt_data_parse(data, field, &a);
}

static int print(const char *format, ...)
{
    va_list list;
    va_start(list, format);
    vprintk(format, list);
    va_end(list);
    return 0;
}

static int16_t sensor(void)
{
    int16_t raw = 0;
    const struct adc_sequence sequence = {.channels = BIT(0), .buffer = &raw, .buffer_size = sizeof raw, .resolution = 12};
    if (adc_read(adc, &sequence)) {
        return 0;
    }
    return (int16_t)(1500 + raw * 3600 / 4096);              /* 0.6 V reference, gain 1/6; 0.1 V for a degree: 0 V is 15, 0.5 V is 20 degrees */
}

int main(void)
{
    const struct adc_channel_cfg channel = {.gain = ADC_GAIN_1_6, .reference = ADC_REF_INTERNAL, .acquisition_time = ADC_ACQ_TIME_DEFAULT,
                                            .channel_id = 0, .input_positive = 1 /* AIN0: P0.02 */};
    const struct bt_le_scan_param scan = {.type = BT_LE_SCAN_TYPE_PASSIVE, .interval = 0x50, .window = 0x50};
    static uint8_t raw[2 + MESH_SIZE] = {0xFF, 0xFF};
    uint32_t until = 0, next = 0, off = 0;
    bool on_air = false;
    mesh_packet waiting[8];
    uint8_t head = 0, count = 0;

    gpio_pin_configure_dt(&led, GPIO_OUTPUT_INACTIVE);
    adc_channel_setup(adc, &channel);
    mesh_start(&node, NRF_FICR->DEVICEADDR[0] & 0xFF, MESH_NRF52840, k_uptime_get_32());
    if (bt_enable(NULL) || bt_le_scan_start(&scan, heard)) {
        printk("mesh: no Bluetooth\n");
        return 0;
    }
    printk("mesh: node %u (nRF52840) on Bluetooth\n", node.id);
    for (;;) {
        struct arrival a;
        const bool got = k_msgq_get(&arrivals, &a, K_MSEC(1)) == 0;
        const uint32_t now = k_uptime_get_32();
        if (got) {
            mesh_hear(&node, a.data, a.length, a.strength, now);
            gpio_pin_set_dt(&led, 1);
            off = now + 15;
        } else if ((int32_t)(now - off) >= 0) {
            gpio_pin_set_dt(&led, 0);
        }
        mesh_packet packet;
        while (mesh_send(&node, now, &packet)) {
            node.value = sensor();
            if (count < ARRAY_SIZE(waiting)) {
                waiting[(head + count++) % ARRAY_SIZE(waiting)] = packet;
            }
        }
        /* one advertisement after the other, each on the air twice */
        if ((int32_t)(now - until) >= 0) {
            if (on_air) {
                bt_le_adv_stop();
            }
            on_air = count > 0;
            if (on_air) {
                const struct bt_data data[] = {BT_DATA(BT_DATA_MANUFACTURER_DATA, raw, 2 + waiting[head].length)};
                memcpy(raw + 2, waiting[head].data, waiting[head].length);
                head = (head + 1) % ARRAY_SIZE(waiting);
                count--;
                until = now + 112;
                bt_le_adv_start(BT_LE_ADV_PARAM(BT_LE_ADV_OPT_USE_IDENTITY, 0xA0, 0xA0, NULL), data, ARRAY_SIZE(data), NULL, 0);
            }
        }
        if ((int32_t)(now - next) >= 0) {
            next = now + 5000;
            mesh_report(&node, now, print);
        }
    }
}
