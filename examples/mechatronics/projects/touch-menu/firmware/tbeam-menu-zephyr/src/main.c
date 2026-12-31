/*
 * A menu on the T-Beam's OLED with LVGL, walked through with an MPR121 touch keypad.
 *
 * SPDX-License-Identifier: Apache-2.0
 */
#include <stdio.h>
#include <zephyr/device.h>
#include <zephyr/drivers/display.h>
#include <zephyr/drivers/gpio.h>
#include <zephyr/kernel.h>
#include <zephyr/logging/log.h>
#include <zephyr/sys/reboot.h>
#include <lvgl.h>
#include <lvgl_input_device.h>

#include "menu.h"

LOG_MODULE_REGISTER(app, LOG_LEVEL_INF);

static const struct device *const display = DEVICE_DT_GET(DT_CHOSEN(zephyr_display));
static const struct device *const keypad = DEVICE_DT_GET(DT_COMPAT_GET_ANY_STATUS_OKAY(zephyr_lvgl_keypad_input));
static const struct device *const touch = DEVICE_DT_GET(DT_NODELABEL(touch_keys));
static const struct gpio_dt_spec led = GPIO_DT_SPEC_GET(DT_NODELABEL(status_led), gpios);

static int contrast = 128, blink_ms = 500, led_on = 1;

static void set_contrast(int value)
{
	display_set_contrast(display, value);
}

static void show_uptime(void)
{
	char text[24];

	snprintf(text, sizeof(text), "Up %u s", k_uptime_get_32() / 1000);
	menu_notice(text);
}

static void show_memory(void)
{
	size_t unused = 0;
	char text[24];

	k_thread_stack_space_get(k_current_get(), &unused);
	snprintf(text, sizeof(text), "Stack free %u", (unsigned int)unused);
	menu_notice(text);
}

static void show_touch(void)
{
	menu_notice(device_is_ready(touch) ? "MPR121 found" : "No MPR121");
}

static void restart(void)
{
	sys_reboot(SYS_REBOOT_COLD);
}

/* the menu: a line here is a line on the screen */
MENU(display_menu, "Display", MENU_NUMBER("Contrast", &contrast, 0, 255, 15, set_contrast));
MENU(led_menu, "LED", MENU_NUMBER("LED on", &led_on, 0, 1, 1, NULL), MENU_NUMBER("Blink ms", &blink_ms, 100, 2000, 100, NULL));
MENU(info_menu, "Info", MENU_ACTION("Uptime", show_uptime), MENU_ACTION("Memory", show_memory), MENU_ACTION("Touch chip", show_touch));
MENU(main_menu, "T-Beam", MENU_SUB("Display", display_menu), MENU_SUB("LED", led_menu), MENU_SUB("Info", info_menu),
     MENU_ACTION("Restart", restart));

/*
 * LVGL runs on the system work queue, where the MPR121 driver reads its chip. Both use one I2C bus, and Zephyr's ESP32 driver
 * waits for a free bus before it takes its lock: from two threads, the more urgent one can keep the other from
 * finishing its transfer, and fails with -EBUSY after half a second.
 */
static void ui_run(struct k_work *work)
{
	static bool started;

	if (!started) {
		set_contrast(contrast);
		menu_start(&main_menu, lvgl_input_get_indev(keypad));
		lv_task_handler();
		display_blanking_off(display);
		started = true;
		LOG_INF("menu ready");
	}
	uint32_t next = lv_task_handler();

	gpio_pin_set_dt(&led, led_on && k_uptime_get_32() / blink_ms % 2);
	k_work_schedule(k_work_delayable_from_work(work), K_MSEC(CLAMP(next, 1, 20)));
}

static K_WORK_DELAYABLE_DEFINE(ui_work, ui_run);

int main(void)
{
	if (!device_is_ready(display) || !gpio_is_ready_dt(&led)) {
		LOG_ERR("display or LED not ready");
		return -ENODEV;
	}
	if (!device_is_ready(touch)) {
		LOG_ERR("no touch keypad: check its wiring");
	}
	gpio_pin_configure_dt(&led, GPIO_OUTPUT_INACTIVE);
	k_work_schedule(&ui_work, K_NO_WAIT);
	return 0;
}
