/*
 * The menu's screen: a title, a line, and a list whose lines are LVGL objects in a group, so that LVGL keeps the
 * focus, scrolls to it and repeats a held key.
 *
 * SPDX-License-Identifier: Apache-2.0
 */
#include "menu.h"

#include <zephyr/kernel.h>
#include <zephyr/logging/log.h>

LOG_MODULE_REGISTER(menu, LOG_LEVEL_INF);

#define DEPTH     6
#define TITLE_H   12
#define ROW_H     12

static struct {
	const struct menu *menu;
	uint8_t cursor;
} path[DEPTH];
static uint8_t level;
static bool editing;
static int before; /* the number when editing began */

static lv_group_t *group;
static lv_obj_t *title, *list, *notice;
static lv_style_t plain, chosen;

/* on an SSD1306 (PIXEL_FORMAT_MONO01) Zephyr lights the pixels that LVGL calls black */
#define LIT  lv_color_black()
#define DARK lv_color_white()

static const struct menu_item *item_of(lv_obj_t *row)
{
	return lv_obj_get_user_data(row);
}

static void show_value(lv_obj_t *row)
{
	const struct menu_item *item = item_of(row);
	lv_obj_t *right = lv_obj_get_child(row, 1);

	if (item->value) {
		lv_label_set_text_fmt(right, editing ? "<%d>" : "%d", *item->value);
	}
}

static void on_key(lv_event_t *event);

static void open_menu(void)
{
	const struct menu *menu = path[level].menu;

	lv_group_remove_all_objs(group);
	lv_obj_clean(list);
	lv_label_set_text_static(title, menu->title);
	for (uint8_t i = 0; i < menu->count; i++) {
		const struct menu_item *item = &menu->items[i];
		lv_obj_t *row = lv_obj_create(list);
		lv_obj_t *left, *right;

		lv_obj_remove_style_all(row);
		lv_obj_add_style(row, &plain, 0);
		lv_obj_add_style(row, &chosen, LV_STATE_FOCUSED);
		lv_obj_set_size(row, lv_pct(100), ROW_H);
		lv_obj_set_y(row, i * ROW_H);
		lv_obj_clear_flag(row, LV_OBJ_FLAG_SCROLLABLE);
		lv_obj_set_user_data(row, (void *)item);
		left = lv_label_create(row);
		lv_label_set_text_static(left, item->label);
		lv_obj_align(left, LV_ALIGN_LEFT_MID, 3, 0);
		right = lv_label_create(row);
		lv_label_set_text_static(right, item->sub ? ">" : "");
		lv_obj_align(right, LV_ALIGN_RIGHT_MID, -3, 0);
		show_value(row);
		lv_obj_add_event_cb(row, on_key, LV_EVENT_KEY, NULL);
		lv_group_add_obj(group, row);
	}
	lv_group_focus_obj(lv_obj_get_child(list, path[level].cursor));
}

static void move(int by)
{
	uint8_t count = path[level].menu->count;
	lv_obj_t *row;

	path[level].cursor = (path[level].cursor + count + by) % count;
	row = lv_obj_get_child(list, path[level].cursor);
	lv_group_focus_obj(row);
	lv_obj_scroll_to_view(row, LV_ANIM_OFF);
}

static void set_number(const struct menu_item *item, int value)
{
	value = CLAMP(value, item->low, item->high);
	if (value != *item->value) {
		*item->value = value;
		if (item->changed) {
			item->changed(value);
		}
	}
}

static void edit(const struct menu_item *item, uint32_t key)
{
	switch (key) {
	case LV_KEY_UP:
		set_number(item, *item->value + item->step);
		break;
	case LV_KEY_DOWN:
		set_number(item, *item->value - item->step);
		break;
	case LV_KEY_ESC:
		set_number(item, before);
		editing = false;
		break;
	case LV_KEY_ENTER:
		editing = false;
		break;
	}
}

/* Returns false when open_menu() has deleted the row. */
static bool walk(const struct menu_item *item, uint32_t key)
{
	switch (key) {
	case LV_KEY_UP:
		move(-1);
		break;
	case LV_KEY_DOWN:
		move(1);
		break;
	case LV_KEY_ESC:
		if (level) {
			level--;
			open_menu();
			return false;
		}
		break;
	case LV_KEY_ENTER:
		if (item->sub && level + 1 < DEPTH) {
			path[++level].menu = item->sub;
			path[level].cursor = 0;
			open_menu();
			return false;
		} else if (item->value) {
			before = *item->value;
			editing = true;
		} else if (item->action) {
			item->action();
		}
		break;
	}
	return true;
}

static void on_key(lv_event_t *event)
{
	lv_obj_t *row = lv_event_get_target(event);
	const struct menu_item *item = item_of(row);
	uint32_t key = lv_event_get_key(event);

	if (!lv_obj_has_flag(notice, LV_OBJ_FLAG_HIDDEN)) {
		lv_obj_add_flag(notice, LV_OBJ_FLAG_HIDDEN); /* the first key only closes the message */
		return;
	}
	if (editing) {
		edit(item, key);
		show_value(row);
	} else if (walk(item, key)) {
		show_value(row);
	}
	item = &path[level].menu->items[path[level].cursor];
	LOG_INF("%s > %s%s", path[level].menu->title, item->label, editing ? " (editing)" : "");
}

void menu_notice(const char *text)
{
	lv_label_set_text(lv_obj_get_child(notice, 0), text);
	lv_obj_clear_flag(notice, LV_OBJ_FLAG_HIDDEN);
}

static lv_obj_t *box(lv_obj_t *parent, lv_coord_t y, lv_coord_t height)
{
	lv_obj_t *made = lv_obj_create(parent);

	lv_obj_remove_style_all(made);
	lv_obj_add_style(made, &plain, 0);
	lv_obj_set_pos(made, 0, y);
	lv_obj_set_size(made, lv_pct(100), height);
	return made;
}

void menu_start(const struct menu *root, lv_indev_t *keypad)
{
	lv_obj_t *screen = lv_scr_act(), *head;
	lv_coord_t height = lv_disp_get_ver_res(NULL);

	lv_style_init(&plain);
	lv_style_set_bg_opa(&plain, LV_OPA_COVER);
	lv_style_set_bg_color(&plain, DARK);
	lv_style_set_text_color(&plain, LIT);
	lv_style_init(&chosen);
	lv_style_set_bg_color(&chosen, LIT);
	lv_style_set_text_color(&chosen, DARK);

	lv_obj_add_style(screen, &plain, 0);
	head = box(screen, 0, TITLE_H);
	lv_obj_set_style_border_width(head, 1, 0);
	lv_obj_set_style_border_side(head, LV_BORDER_SIDE_BOTTOM, 0);
	lv_obj_set_style_border_color(head, LIT, 0);
	title = lv_label_create(head);
	lv_obj_align(title, LV_ALIGN_LEFT_MID, 3, 0);
	list = box(screen, TITLE_H + 2, height - TITLE_H - 2);
	lv_obj_set_scrollbar_mode(list, LV_SCROLLBAR_MODE_OFF);
	notice = box(screen, TITLE_H + 2, height - TITLE_H - 2);
	lv_obj_center(lv_label_create(notice));
	lv_obj_add_flag(notice, LV_OBJ_FLAG_HIDDEN);

	group = lv_group_create();
	lv_indev_set_group(keypad, group);
	path[0].menu = root;
	open_menu();
}
