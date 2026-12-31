/*
 * NXP MPR121 touch keypad for Zephyr's input subsystem: each electrode is a key of the devicetree's input-codes.
 *
 * SPDX-License-Identifier: Apache-2.0
 */
#define DT_DRV_COMPAT nxp_mpr121

#include <zephyr/device.h>
#include <zephyr/drivers/gpio.h>
#include <zephyr/drivers/i2c.h>
#include <zephyr/input/input.h>
#include <zephyr/kernel.h>
#include <zephyr/logging/log.h>
#include <zephyr/sys/byteorder.h>

LOG_MODULE_REGISTER(mpr121, CONFIG_INPUT_LOG_LEVEL);

#define ELECTRODES 12

#define REG_TOUCHED   0x00
#define REG_THRESHOLD 0x41 /* touch and release, two for each electrode */
#define REG_DEBOUNCE  0x5B
#define REG_CONFIG1   0x5C
#define REG_CONFIG2   0x5D
#define REG_ELECTRODE 0x5E
#define REG_AUTO      0x7B
#define REG_RESET     0x80

struct mpr121_config {
	struct i2c_dt_spec i2c;
	struct gpio_dt_spec irq;
	uint32_t poll_ms;
	uint8_t touch, release;
	uint8_t keys;
	uint16_t codes[ELECTRODES];
};

struct mpr121_data {
	const struct device *dev;
	struct k_work_delayable work;
	struct gpio_callback callback;
	uint16_t touched;
};

/* The baseline's filters (application note AN3944), then charge currents for 3.3 V: control, upper, lower, target */
static const uint8_t setup[][2] = {
	{0x2B, 0x01}, {0x2C, 0x01}, {0x2D, 0x0E}, {0x2E, 0x00}, {0x2F, 0x01}, {0x30, 0x05},
	{0x31, 0x01}, {0x32, 0x00}, {0x33, 0x00}, {0x34, 0x00}, {0x35, 0x00},
	{REG_DEBOUNCE, 0x11}, {REG_CONFIG2, 0x20},
	{0x7D, 200}, {0x7E, 130}, {0x7F, 180}, {REG_AUTO, 0x0B},
};

static void mpr121_read(struct k_work *work)
{
	struct mpr121_data *data = CONTAINER_OF(k_work_delayable_from_work(work), struct mpr121_data, work);
	const struct mpr121_config *config = data->dev->config;
	uint8_t raw[2];
	int err = i2c_burst_read_dt(&config->i2c, REG_TOUCHED, raw, sizeof(raw));

	if (err) {
		LOG_ERR("read failed: %d", err); /* no release: the finger may still be there */
	} else {
		uint16_t now = sys_get_le16(raw) & BIT_MASK(ELECTRODES);
		uint16_t changed = now ^ data->touched;

		data->touched = now;
		for (uint8_t i = 0; i < config->keys; i++) {
			if (changed & BIT(i)) {
				LOG_DBG("electrode %u %s", i, now & BIT(i) ? "touched" : "released");
				if (config->codes[i]) {
					input_report_key(data->dev, config->codes[i], (now & BIT(i)) != 0, true, K_FOREVER);
				}
			}
		}
	}
	if (!config->irq.port || err) {
		k_work_schedule(&data->work, K_MSEC(config->poll_ms));
	}
}

static void mpr121_irq(const struct device *port, struct gpio_callback *callback, uint32_t pins)
{
	struct mpr121_data *data = CONTAINER_OF(callback, struct mpr121_data, callback);

	k_work_reschedule(&data->work, K_NO_WAIT);
}

static int mpr121_init(const struct device *dev)
{
	const struct mpr121_config *config = dev->config;
	struct mpr121_data *data = dev->data;
	uint8_t value[2];
	int err;

	data->dev = dev;
	k_work_init_delayable(&data->work, mpr121_read);

	if (!i2c_is_ready_dt(&config->i2c)) {
		return -ENODEV;
	}
	err = i2c_reg_write_byte_dt(&config->i2c, REG_RESET, 0x63);
	k_msleep(1);
	err = err ? err : i2c_burst_read_dt(&config->i2c, REG_CONFIG1, value, sizeof(value));
	if (err) {
		LOG_ERR("no MPR121 at 0x%02x (%d)", config->i2c.addr, err);
		return err;
	}
	if (value[0] != 0x10 || value[1] != 0x24) {
		/* no reason to give up: Zephyr 3.6's ESP32 driver puts a STOP between the register's number and the reading,
		 * after which a chip may answer from register 0. That is where the touches are, so the keys still work. */
		LOG_WRN("0x%02x answers 0x%02x 0x%02x, an MPR121 0x10 0x24", config->i2c.addr, value[0], value[1]);
	}
	for (uint8_t i = 0; !err && i < ELECTRODES; i++) {
		err = i2c_reg_write_byte_dt(&config->i2c, REG_THRESHOLD + 2 * i, config->touch);
		err = err ? err : i2c_reg_write_byte_dt(&config->i2c, REG_THRESHOLD + 2 * i + 1, config->release);
	}
	for (size_t i = 0; !err && i < ARRAY_SIZE(setup); i++) {
		err = i2c_reg_write_byte_dt(&config->i2c, setup[i][0], setup[i][1]);
	}
	/* run with all electrodes; the baseline starts at the first reading */
	err = err ? err : i2c_reg_write_byte_dt(&config->i2c, REG_ELECTRODE, 0x80 | ELECTRODES);

	if (!err && config->irq.port) {
		if (!gpio_is_ready_dt(&config->irq)) {
			return -ENODEV;
		}
		err = gpio_pin_configure_dt(&config->irq, GPIO_INPUT);
		gpio_init_callback(&data->callback, mpr121_irq, BIT(config->irq.pin));
		err = err ? err : gpio_add_callback(config->irq.port, &data->callback);
		err = err ? err : gpio_pin_interrupt_configure_dt(&config->irq, GPIO_INT_EDGE_TO_ACTIVE);
	}
	if (err) {
		LOG_ERR("setup failed: %d", err);
		return err;
	}
	LOG_INF("MPR121 at 0x%02x, %s", config->i2c.addr, config->irq.port ? "interrupt" : "polled");
	k_work_schedule(&data->work, K_MSEC(config->poll_ms));
	return 0;
}

#define MPR121_DEFINE(n)                                                                                       \
	BUILD_ASSERT(DT_INST_PROP_LEN(n, input_codes) <= ELECTRODES, "the MPR121 has 12 electrodes");           \
	BUILD_ASSERT(DT_INST_PROP(n, release_threshold) < DT_INST_PROP(n, touch_threshold));                    \
	static const struct mpr121_config config_##n = {                                                       \
		.i2c = I2C_DT_SPEC_INST_GET(n),                                                                \
		.irq = GPIO_DT_SPEC_INST_GET_OR(n, irq_gpios, {0}),                                            \
		.poll_ms = DT_INST_PROP(n, poll_interval_ms),                                                  \
		.touch = DT_INST_PROP(n, touch_threshold),                                                     \
		.release = DT_INST_PROP(n, release_threshold),                                                 \
		.keys = DT_INST_PROP_LEN(n, input_codes),                                                      \
		.codes = DT_INST_PROP(n, input_codes),                                                         \
	};                                                                                                     \
	static struct mpr121_data data_##n;                                                                    \
	DEVICE_DT_INST_DEFINE(n, mpr121_init, NULL, &data_##n, &config_##n, POST_KERNEL,                        \
			      CONFIG_INPUT_INIT_PRIORITY, NULL);

DT_INST_FOREACH_STATUS_OKAY(MPR121_DEFINE)
