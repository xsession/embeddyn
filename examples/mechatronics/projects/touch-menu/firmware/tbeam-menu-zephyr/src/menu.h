/*
 * A menu for a small LVGL screen, made of const tables. Keys come from an LVGL keypad: UP, DOWN, ENTER, ESC.
 *
 * SPDX-License-Identifier: Apache-2.0
 */
#pragma once

#include <lvgl.h>
#include <stdint.h>

struct menu;

/* One line of a menu. One of sub, action and value is set. */
struct menu_item {
	const char *label;
	const struct menu *sub;     /* opens another menu */
	void (*action)(void);       /* does something */
	int *value;                 /* a number to edit, from low to high */
	int low, high, step;
	void (*changed)(int value); /* told each new value while it is edited; may be NULL */
};

struct menu {
	const char *title;
	const struct menu_item *items;
	uint8_t count;
};

#define MENU(name_, title_, ...)                                                                               \
	static const struct menu_item name_##_items[] = {__VA_ARGS__};                                         \
	static const struct menu name_ = {title_, name_##_items, ARRAY_SIZE(name_##_items)}
#define MENU_SUB(label_, menu_)      {.label = label_, .sub = &menu_}
#define MENU_ACTION(label_, action_) {.label = label_, .action = action_}
#define MENU_NUMBER(label_, value_, low_, high_, step_, changed_)                                              \
	{.label = label_, .value = value_, .low = low_, .high = high_, .step = step_, .changed = changed_}

/* Shows the first menu; the keys of keypad go to it. */
void menu_start(const struct menu *root, lv_indev_t *keypad);

/* A message over the menu until the next key. */
void menu_notice(const char *text);
