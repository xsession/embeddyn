/* Bluetooth LE range test, the board that is carried away: counts the beacon's packets and measures their strength.
 * nRF52840 SuperMini, Zephyr. One line a second; the LED is on while less than one packet in ten is lost and blinks up to one in two. */
#include <zephyr/bluetooth/bluetooth.h>
#include <zephyr/bluetooth/hci.h>
#include <zephyr/drivers/gpio.h>
#include <zephyr/kernel.h>
#include <zephyr/sys/byteorder.h>
#include <zephyr/sys/printk.h>

#include "range.h"

#define WINDOW 5                      /* seconds that the loss is taken over */

static const struct gpio_dt_spec led = GPIO_DT_SPEC_GET(DT_ALIAS(led0), gpios);
static struct k_spinlock lock;
static uint32_t got, last;            /* packets since the last line, newest number */
static uint32_t measured;             /* of these, with a strength: the stack gives 127 below zero when it has none */
static int32_t sum;
static int8_t weakest;

static bool field(struct bt_data *data, void *user)
{
    const int8_t rssi = *(const int8_t *)user;
    if (data->type != BT_DATA_MANUFACTURER_DATA || data->data_len != RANGE_SIZE || sys_get_le16(data->data) != RANGE_COMPANY
        || data->data[2] != 'R' || data->data[3] != 'T') {
        return true;
    }
    const uint32_t number = sys_get_le32(data->data + 4);
    const k_spinlock_key_t key = k_spin_lock(&lock);
    if (number != last) {             /* the same one may come twice when the beacon is late with the next */
        last = number;
        got++;
        if (rssi > -127 && rssi < 20) {
            weakest = measured && weakest < rssi ? weakest : rssi;
            sum += rssi;
            measured++;
        }
    }
    k_spin_unlock(&lock, key);
    return false;
}

static void heard(const bt_addr_le_t *address, int8_t rssi, uint8_t type, struct net_buf_simple *data)
{
    ARG_UNUSED(address);
    ARG_UNUSED(type);
    bt_data_parse(data, field, &rssi);
}

int main(void)
{
    const struct bt_le_scan_param scan = {.type = BT_LE_SCAN_TYPE_PASSIVE, .interval = 0x50, .window = 0x50};
    uint32_t history[WINDOW] = {0};

    gpio_pin_configure_dt(&led, GPIO_OUTPUT_INACTIVE);
    if (bt_enable(NULL) || bt_le_scan_start(&scan, heard)) {
        printk("range: no Bluetooth\n");
        return 0;
    }
    printk("range: receiver\n");
    for (uint32_t second = 1;; second++) {
        k_sleep(K_TIMEOUT_ABS_MS(1000 * (int64_t)(second + 1)));
        const k_spinlock_key_t key = k_spin_lock(&lock);
        const uint32_t n = got;
        const int32_t mean = measured ? sum / (int32_t)measured : 0;
        const int8_t low = weakest;
        got = 0;
        measured = 0;
        sum = 0;
        k_spin_unlock(&lock, key);
        history[second % WINDOW] = n;
        uint32_t all = 0;
        for (int i = 0; i < WINDOW; i++) {
            all += history[i];
        }
        const uint32_t due = 10 * MIN(second, WINDOW);
        const uint32_t loss = all >= due ? 0 : 100 * (due - all) / due;
        if (n) {
            printk("range: %u of 10, %d dBm (weakest %d), %u %% lost in %u s\n", n, mean, low, loss, due / 10);
        } else {
            printk("range: 0 of 10, nothing heard, %u %% lost in %u s\n", loss, due / 10);
        }
        gpio_pin_set_dt(&led, loss < 10 || (loss <= 50 && second % 2));
    }
}
