/* The screen of ui.c drawn by LVGL itself, on the computer: the pixels the board's display will show.
 *
 *   sim OUT.rgb WIDTH HEIGHT MILLISECONDS MONO [x,y@from-to ...]
 *
 * runs build_ui() for MILLISECONDS of LVGL time (animations end, timers run), with the finger on (x, y) from `from` to
 * `to` ms for each touch given, then writes the picture: WIDTH x HEIGHT pixels, 3 bytes (R, G, B) each. MONO 1 makes
 * every pixel black or white as on a one-colour OLED. Written by embeddyn (embeddyn/mechatronics/lvglkit). */
#include <stdio.h>
#include <stdlib.h>
#include "lvgl.h"
#include "lv_compat.h"
#include "ui.h"

/* the firmware's own code may define it (in a .c file next to ui.c) to attach events once the screen exists */
__attribute__((weak)) void ui_ready(void) {}

static uint32_t now;
static int width, height, mono;
static unsigned char *picture;
static int touch_x = -1, touch_y = -1;

static uint32_t tick(void) { return now; }

static void flush(lv_display_t *display, const lv_area_t *area, uint8_t *map)
{
    const uint16_t *p = (const uint16_t *)map;
    for (int y = area->y1; y <= area->y2; y++)
        for (int x = area->x1; x <= area->x2; x++) {
            uint16_t c = *p++;
            /* what the glass shows: the panel keeps 6 bits a colour (ILI9341, ST7789: red and blue get their top bit
               again as the lowest), and 6 bits light the glass as 8 with their top bits repeated; Renode's model too */
            unsigned r5 = c >> 11 & 31, g6 = c >> 5 & 63, b5 = c & 31;
            unsigned r6 = r5 << 1 | r5 >> 4, b6 = b5 << 1 | b5 >> 4;
            unsigned r = r6 << 2 | r6 >> 4, g = g6 << 2 | g6 >> 4, b = b6 << 2 | b6 >> 4;
            if (mono) r = g = b = (r5 * 3 * 8 + g6 * 6 * 4 + b5 * 8) / 10 >= 128 ? 255 : 0;   /* as firmware.c lights a pixel */
            if (x >= 0 && y >= 0 && x < width && y < height) {
                unsigned char *o = picture + 3 * ((size_t)y * width + x);
                o[0] = (unsigned char)r; o[1] = (unsigned char)g; o[2] = (unsigned char)b;
            }
        }
    lv_display_flush_ready(display);
}

static void finger(lv_indev_t *indev, lv_indev_data_t *data)
{
    (void)indev;
    data->point.x = touch_x < 0 ? 0 : touch_x;
    data->point.y = touch_y < 0 ? 0 : touch_y;
    data->state = touch_x >= 0 ? LV_INDEV_STATE_PRESSED : LV_INDEV_STATE_RELEASED;
}

int main(int argc, char **argv)
{
    if (argc < 6) { fprintf(stderr, "usage: sim OUT WIDTH HEIGHT MS MONO [x,y@from-to ...]\n"); return 2; }
    width = atoi(argv[2]); height = atoi(argv[3]);
    int ms = atoi(argv[4]);
    mono = atoi(argv[5]);
    picture = calloc((size_t)width * height, 3);
    lv_init();
    lv_tick_set_cb(tick);
    lv_display_t *display = lv_display_create(width, height);
    size_t bytes = (size_t)width * 40 * 2;
    void *buffer = malloc(bytes);
    lv_display_set_buffers(display, buffer, NULL, (uint32_t)bytes, LV_DISPLAY_RENDER_MODE_PARTIAL);
    lv_display_set_flush_cb(display, flush);
#if LV_USE_THEME_MONO
    if (mono) lv_display_set_theme(display, lv_theme_mono_init(display, true, LV_FONT_DEFAULT));
#endif
    lv_indev_t *pointer = lv_indev_create();
    lv_indev_set_type(pointer, LV_INDEV_TYPE_POINTER);
    lv_indev_set_read_cb(pointer, finger);
    build_ui(lv_screen_active());
    ui_ready();
    for (int t = 0; t <= ms; t += 5) {
        touch_x = touch_y = -1;
        for (int k = 6; k < argc; k++) {
            int x, y, from, to;
            if (sscanf(argv[k], "%d,%d@%d-%d", &x, &y, &from, &to) == 4 && t >= from && t < to) { touch_x = x; touch_y = y; }
        }
        now = (uint32_t)t;
        lv_timer_handler();
    }
    lv_obj_invalidate(lv_screen_active());
    lv_refr_now(NULL);
    FILE *out = fopen(argv[1], "wb");
    if (!out) { perror(argv[1]); return 1; }
    fwrite(picture, 3, (size_t)width * height, out);
    fclose(out);
    return 0;
}
