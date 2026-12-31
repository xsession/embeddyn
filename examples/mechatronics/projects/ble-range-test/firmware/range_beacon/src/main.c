/* Bluetooth LE range test, the board that stays: sends a numbered advertisement every 100 ms. nRF52840 SuperMini, Zephyr. */
#include <zephyr/bluetooth/bluetooth.h>
#include <zephyr/drivers/gpio.h>
#include <zephyr/kernel.h>
#include <zephyr/sys/byteorder.h>
#include <zephyr/sys/printk.h>

#include "range.h"

static const struct gpio_dt_spec led = GPIO_DT_SPEC_GET(DT_ALIAS(led0), gpios);

int main(void)
{
    static uint8_t raw[RANGE_SIZE] = {RANGE_COMPANY & 0xFF, RANGE_COMPANY >> 8, 'R', 'T', 0, 0, 0, 0, 0 /* dBm */};
    const struct bt_data data[] = {BT_DATA(BT_DATA_MANUFACTURER_DATA, raw, sizeof raw)};
    uint32_t number = 0;

    gpio_pin_configure_dt(&led, GPIO_OUTPUT_INACTIVE);
    if (bt_enable(NULL)
        || bt_le_adv_start(BT_LE_ADV_PARAM(BT_LE_ADV_OPT_USE_IDENTITY, RANGE_INTERVAL, RANGE_INTERVAL, NULL), data, ARRAY_SIZE(data),
                           NULL, 0)) {
        printk("range: no Bluetooth\n");
        return 0;
    }
    printk("range: beacon, 10 packets a second at 0 dBm\n");
    for (;;) {
        /* the number goes up every 100 ms of the clock, so a packet that is never sent counts as lost too */
        k_sleep(K_TIMEOUT_ABS_MS(100 * (int64_t)(number + 10)));
        sys_put_le32(++number, raw + 4);
        bt_le_adv_update_data(data, ARRAY_SIZE(data), NULL, 0);
        gpio_pin_set_dt(&led, number % 10 == 0);
        if (number % 50 == 0) {
            printk("range: sent %u\n", number);
        }
    }
}
