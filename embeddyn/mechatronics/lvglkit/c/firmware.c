/* A board's display running the screen of ui.c with LVGL: the firmware embeddyn builds for "Run on the board".
 * Written by embeddyn (embeddyn/mechatronics/lvglkit); board.h, made from the board's wiring, says which panel,
 * which bus and which pins. Bare registers of the STM32F4 (no vendor library), 16 MHz from reset:
 *
 *   panels  ILI9341 and ST7789 on SPI (RGB565, high byte first); SSD1306 and SH1106 on I2C (one bit a pixel)
 *   touch   FT6206 / FT6236 / FT6336U and CST816S / CST816D on I2C: finger count and the first point at 0x02-0x06
 *
 * LVGL draws into a buffer of a few lines; flush() sends that window to the panel. The SysTick counts milliseconds
 * for LVGL and wakes the core from WFI. The pins of the SPI and I2C buses are set to the usual alternate functions
 * (SPI1 PA5-7, SPI2 PB13-15, SPI3 PC10-12, I2C1 PB6/7, I2C2 PB10/11, I2C3 PA8/PC9): on a board wired otherwise,
 * change bus_pins() below. */
#include <stddef.h>
#include <stdint.h>
#include "board.h"
#include "lvgl.h"
#include "lv_compat.h"
#include "ui.h"

/* the firmware's own code may define it (in a .c file next to ui.c) to attach events once the screen exists */
__attribute__((weak)) void ui_ready(void) {}

#define R(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define GPIO(p, r) R(0x40020000u + 0x400u * (uint32_t)(p) + (r))     /* 0 MODER, 4 OTYPER, 0x10 IDR, 0x18 BSRR, 0x20 AFR */
#define RCC_AHB1ENR 0x40023830u
#define RCC_APB1ENR 0x40023840u
#define RCC_APB2ENR 0x40023844u
#define SYST_CSR 0xE000E010u

/* --- what the compiler calls on its own (no C library) --- */
void *memcpy(void *to, const void *from, size_t n) { uint8_t *d = to; const uint8_t *s = from; while (n--) *d++ = *s++; return to; }
void *memmove(void *to, const void *from, size_t n)
{
    uint8_t *d = to; const uint8_t *s = from;
    if (d < s) while (n--) *d++ = *s++;
    else { d += n; s += n; while (n--) *--d = *--s; }
    return to;
}
void *memset(void *to, int value, size_t n) { uint8_t *d = to; while (n--) *d++ = (uint8_t)value; return to; }
int memcmp(const void *a, const void *b, size_t n)
{
    const uint8_t *x = a, *y = b;
    for (; n--; x++, y++) if (*x != *y) return *x - *y;
    return 0;
}
size_t strlen(const char *s) { size_t n = 0; while (s[n]) n++; return n; }
int strcmp(const char *a, const char *b) { while (*a && *a == *b) { a++; b++; } return (unsigned char)*a - (unsigned char)*b; }
char *strcpy(char *to, const char *from) { char *d = to; while ((*d++ = *from++)) {} return to; }

/* --- time --- */
static volatile uint32_t ms;
static void SysTick_Handler(void) { ms++; }
static uint32_t tick(void) { return ms; }
static void wait_ms(uint32_t n) { uint32_t from = ms; while (ms - from < n) __asm volatile("wfi"); }

/* --- pins: PORT_PIN(port, pin), port 0 = A; NO_PIN when not wired --- */
static void pin_mode(int pin, int mode, int function)            /* 0 input, 1 output, 2 alternate */
{
    if (pin == NO_PIN) return;
    int port = pin >> 4, n = pin & 15;
    GPIO(port, 0x20 + 4 * (n / 8)) = (GPIO(port, 0x20 + 4 * (n / 8)) & ~(15u << (4 * (n % 8)))) | ((uint32_t)function << (4 * (n % 8)));
    GPIO(port, 0) = (GPIO(port, 0) & ~(3u << (2 * n))) | ((uint32_t)mode << (2 * n));
}
static void pin_set(int pin, int on) { if (pin != NO_PIN) GPIO(pin >> 4, 0x18) = 1u << ((pin & 15) + (on ? 0 : 16)); }
static void open_drain(int pin) { if (pin != NO_PIN) GPIO(pin >> 4, 4) |= 1u << (pin & 15); }

/* --- SPI --- */
#if defined(PANEL_SPI)
static void spi_begin(void)
{
    uint32_t base = PANEL_SPI;
    if (base == 0x40013000u) { R(RCC_APB2ENR) |= 1u << 12; pin_mode(0x05, 2, 5); pin_mode(0x06, 2, 5); pin_mode(0x07, 2, 5); }
    else if (base == 0x40003800u) { R(RCC_APB1ENR) |= 1u << 14; pin_mode(0x1D, 2, 5); pin_mode(0x1E, 2, 5); pin_mode(0x1F, 2, 5); }
    else if (base == 0x40003C00u) { R(RCC_APB1ENR) |= 1u << 15; pin_mode(0x2A, 2, 6); pin_mode(0x2B, 2, 6); pin_mode(0x2C, 2, 6); }
    else if (base == 0x40013400u) R(RCC_APB2ENR) |= 1u << 13;
    R(base) = 1u << 2 | 1u << 8 | 1u << 9;          /* master, software chip select, clock / 2 */
    R(base) |= 1u << 6;
}
static void spi_byte(uint8_t b) { while (!(R(PANEL_SPI + 8) & 2)) {} R(PANEL_SPI + 0x0C) = b; }
static void spi_done(void) { while (!(R(PANEL_SPI + 8) & 2)) {} while (R(PANEL_SPI + 8) & 0x80) {} (void)R(PANEL_SPI + 0x0C); }
static void command(uint8_t c, const uint8_t *data, int n)
{
    pin_set(PANEL_DC, 0);
    pin_set(PANEL_CS, 0);
    spi_byte(c);
    spi_done();
    pin_set(PANEL_DC, 1);
    while (n-- > 0) spi_byte(*data++);
    spi_done();
    pin_set(PANEL_CS, 1);
}
#endif

/* --- I2C (the STM32F4's, 100 kHz from 16 MHz) --- */
#if defined(PANEL_I2C) || defined(TOUCH_I2C)
static void i2c_begin(uint32_t base)
{
    static uint32_t started[3];
    for (int k = 0; k < 3; k++) if (started[k] == base) return;
    for (int k = 0; k < 3; k++) if (!started[k]) { started[k] = base; break; }
    if (base == 0x40005400u) { R(RCC_APB1ENR) |= 1u << 21; pin_mode(0x16, 2, 4); pin_mode(0x17, 2, 4); open_drain(0x16); open_drain(0x17); }
    else if (base == 0x40005800u) { R(RCC_APB1ENR) |= 1u << 22; pin_mode(0x1A, 2, 4); pin_mode(0x1B, 2, 4); open_drain(0x1A); open_drain(0x1B); }
    else if (base == 0x40005C00u) { R(RCC_APB1ENR) |= 1u << 23; pin_mode(0x08, 2, 4); pin_mode(0x29, 2, 4); open_drain(0x08); open_drain(0x29); }
    R(base) = 1u << 15;                             /* reset the block */
    R(base) = 0;
    R(base + 4) = 16;                               /* the bus clock in MHz */
    R(base + 0x1C) = 80;                            /* 100 kHz */
    R(base + 0x20) = 17;
    R(base) = 1;
}
static int i2c_wait(uint32_t base, uint32_t flag)
{
    for (int k = 0; !(R(base + 0x14) & flag); k++) if (k > 20000) { R(base) |= 1u << 9; return 0; }
    return 1;
}
static int i2c_start(uint32_t base, int address)
{
    R(base) |= 1u << 8 | 1u << 10;
    if (!i2c_wait(base, 1)) return 0;
    R(base + 0x10) = (uint32_t)address;
    if (!i2c_wait(base, 2)) return 0;
    (void)R(base + 0x18);
    return 1;
}
static void i2c_send(uint32_t base, uint8_t byte) { i2c_wait(base, 0x80); R(base + 0x10) = byte; }
__attribute__((unused)) static void i2c_stop(uint32_t base) { i2c_wait(base, 4); R(base) |= 1u << 9; }
static int i2c_read(uint32_t base, int address, uint8_t reg, uint8_t *out, int n)
{
    if (!i2c_start(base, address << 1)) return 0;
    i2c_send(base, reg);
    i2c_wait(base, 4);
    if (!i2c_start(base, address << 1 | 1)) return 0;
    for (int k = 0; k < n; k++) {
        if (k == n - 1) R(base) = (R(base) & ~(1u << 10)) | 1u << 9;   /* the last byte: no acknowledge, stop */
        if (!i2c_wait(base, 0x40)) return 0;
        out[k] = (uint8_t)R(base + 0x10);
    }
    R(base) |= 1u << 10;
    return 1;
}
#endif

/* --- the panel --- */
#if defined(PANEL_ILI9341) || defined(PANEL_ST7789)
static void panel_begin(void)
{
    static const uint8_t pixel16 = 0x55, upright = PANEL_MADCTL;
    pin_mode(PANEL_CS, 1, 0); pin_mode(PANEL_DC, 1, 0); pin_mode(PANEL_RST, 1, 0);
    pin_set(PANEL_CS, 1);
    pin_set(PANEL_RST, 0); wait_ms(10); pin_set(PANEL_RST, 1); wait_ms(120);
    spi_begin();
    command(0x01, 0, 0); wait_ms(150);              /* software reset */
    command(0x11, 0, 0); wait_ms(120);              /* sleep out */
    command(0x3A, &pixel16, 1);                     /* RGB565 */
    command(0x36, &upright, 1);
#if defined(PANEL_ST7789)
    command(0x21, 0, 0);                            /* IPS glass: inversion on gives the right colours */
#endif
    command(0x13, 0, 0);
    command(0x29, 0, 0);                            /* display on */
}
static void flush(lv_display_t *display, const lv_area_t *area, uint8_t *map)
{
    uint8_t columns[4] = {(uint8_t)(area->x1 >> 8), (uint8_t)area->x1, (uint8_t)(area->x2 >> 8), (uint8_t)area->x2};
    uint8_t rows[4] = {(uint8_t)((area->y1 + PANEL_ROW_OFFSET) >> 8), (uint8_t)(area->y1 + PANEL_ROW_OFFSET),
                       (uint8_t)((area->y2 + PANEL_ROW_OFFSET) >> 8), (uint8_t)(area->y2 + PANEL_ROW_OFFSET)};
    command(0x2A, columns, 4);
    command(0x2B, rows, 4);
    int n = (area->x2 - area->x1 + 1) * (area->y2 - area->y1 + 1);
    const uint16_t *p = (const uint16_t *)map;
    pin_set(PANEL_DC, 0);
    pin_set(PANEL_CS, 0);
    spi_byte(0x2C);
    spi_done();
    pin_set(PANEL_DC, 1);
    while (n--) { uint16_t c = *p++; spi_byte((uint8_t)(c >> 8)); spi_byte((uint8_t)c); }
    spi_done();
    pin_set(PANEL_CS, 1);
    lv_display_flush_ready(display);
}
#elif defined(PANEL_SSD1306) || defined(PANEL_SH1106)
static uint8_t frame[PANEL_WIDTH * PANEL_HEIGHT / 8];
static void oled_commands(const uint8_t *c, int n)
{
    if (!i2c_start(PANEL_I2C, PANEL_ADDRESS << 1)) return;
    i2c_send(PANEL_I2C, 0);
    while (n--) i2c_send(PANEL_I2C, *c++);
    i2c_stop(PANEL_I2C);
}
static void panel_begin(void)
{
    static const uint8_t setup[] = {0xAE, 0xD5, 0x80, 0xA8, PANEL_HEIGHT - 1, 0xD3, 0, 0x40, 0x8D, 0x14, 0x20, 0x02, 0xA1, 0xC8,
                                    0xDA, PANEL_HEIGHT == 32 ? 0x02 : 0x12, 0x81, 0xCF, 0xD9, 0xF1, 0xDB, 0x40, 0xA4, 0xA6, 0xAF};
    pin_mode(PANEL_RST, 1, 0);
    pin_set(PANEL_RST, 0); wait_ms(10); pin_set(PANEL_RST, 1); wait_ms(10);
    i2c_begin(PANEL_I2C);
    oled_commands(setup, sizeof setup);
}
static void flush(lv_display_t *display, const lv_area_t *area, uint8_t *map)
{
    const uint16_t *p = (const uint16_t *)map;
    for (int y = area->y1; y <= area->y2; y++)
        for (int x = area->x1; x <= area->x2; x++) {
            uint16_t c = *p++;
            int lit = ((c >> 11 & 31) * 3 * 8 + (c >> 5 & 63) * 6 * 4 + (c & 31) * 8) / 10 >= 128;
            uint8_t *byte = &frame[(y / 8) * PANEL_WIDTH + x];
            *byte = lit ? (uint8_t)(*byte | 1u << (y % 8)) : (uint8_t)(*byte & ~(1u << (y % 8)));
        }
    if (lv_display_flush_is_last(display)) {
        for (int page = 0; page < PANEL_HEIGHT / 8; page++) {
            uint8_t where[3] = {(uint8_t)(0xB0 + page), (uint8_t)(PANEL_COLUMN_OFFSET & 15), (uint8_t)(0x10 | PANEL_COLUMN_OFFSET >> 4)};
            oled_commands(where, 3);
            if (!i2c_start(PANEL_I2C, PANEL_ADDRESS << 1)) break;
            i2c_send(PANEL_I2C, 0x40);
            for (int x = 0; x < PANEL_WIDTH; x++) i2c_send(PANEL_I2C, frame[page * PANEL_WIDTH + x]);
            i2c_stop(PANEL_I2C);
        }
    }
    lv_display_flush_ready(display);
}
#endif

/* --- touch --- */
#if defined(TOUCH_I2C)
static void finger(lv_indev_t *indev, lv_indev_data_t *data)
{
    (void)indev;
    static int32_t last_x, last_y;
    uint8_t b[5];
    data->state = LV_INDEV_STATE_RELEASED;
    if (i2c_read(TOUCH_I2C, TOUCH_ADDRESS, 0x02, b, 5) && (b[0] & 0x0F) && (b[0] & 0x0F) < 6) {
        int32_t x = (b[1] & 0x0F) << 8 | b[2], y = (b[3] & 0x0F) << 8 | b[4];
#if TOUCH_SWAP_XY
        int32_t t = x; x = y; y = t;
#endif
        x = x * PANEL_WIDTH / TOUCH_COLUMNS;
        y = y * PANEL_HEIGHT / TOUCH_ROWS;
#if TOUCH_INVERT_X
        x = PANEL_WIDTH - 1 - x;
#endif
#if TOUCH_INVERT_Y
        y = PANEL_HEIGHT - 1 - y;
#endif
        last_x = x < 0 ? 0 : x >= PANEL_WIDTH ? PANEL_WIDTH - 1 : x;
        last_y = y < 0 ? 0 : y >= PANEL_HEIGHT ? PANEL_HEIGHT - 1 : y;
        data->state = LV_INDEV_STATE_PRESSED;
    }
    data->point.x = last_x;
    data->point.y = last_y;
}
#endif

static uint8_t lines[PANEL_WIDTH * DRAW_LINES * 2] __attribute__((aligned(4)));

int main(void)
{
    R(RCC_AHB1ENR) |= 0x9F;                         /* GPIO A-E and H */
    R(SYST_CSR + 4) = CPU_HZ / 1000 - 1;
    R(SYST_CSR + 8) = 0;
    R(SYST_CSR) = 7;
#if defined(LIGHT_PIN)
    pin_mode(LIGHT_PIN, 1, 0);
    pin_set(LIGHT_PIN, !LIGHT_ACTIVE_LOW);
#endif
    panel_begin();
    lv_init();
    lv_tick_set_cb(tick);
    lv_display_t *display = lv_display_create(PANEL_WIDTH, PANEL_HEIGHT);
    lv_display_set_buffers(display, lines, NULL, sizeof lines, LV_DISPLAY_RENDER_MODE_PARTIAL);
    lv_display_set_flush_cb(display, flush);
#if LV_USE_THEME_MONO
    lv_display_set_theme(display, lv_theme_mono_init(display, true, LV_FONT_DEFAULT));   /* one colour: lit on dark */
#endif
#if defined(TOUCH_I2C)
    pin_mode(TOUCH_RST, 1, 0);
    pin_set(TOUCH_RST, 0); wait_ms(5); pin_set(TOUCH_RST, 1); wait_ms(50);
    i2c_begin(TOUCH_I2C);
    lv_indev_t *pointer = lv_indev_create();
    lv_indev_set_type(pointer, LV_INDEV_TYPE_POINTER);
    lv_indev_set_read_cb(pointer, finger);
#endif
    build_ui(lv_screen_active());
    ui_ready();
    for (;;) {
        uint32_t wait = lv_timer_handler();
        uint32_t from = ms;
        while (ms - from < (wait > 10 ? 10 : wait ? wait : 1)) __asm volatile("wfi");
    }
}

/* --- start --- */
extern uint32_t _estack, _sidata, _sdata, _edata, _sbss, _ebss;
void Reset_Handler(void);
static void (*const vectors[16])(void);
void Reset_Handler(void)
{
    uint32_t *from = &_sidata, *to = &_sdata;
    while (to < &_edata) *to++ = *from++;
    for (to = &_sbss; to < &_ebss;) *to++ = 0;
    R(0xE000ED08u) = (uint32_t)(uintptr_t)vectors;  /* the interrupts' table: this image's, wherever it was loaded */
    R(0xE000ED88u) |= 0xFu << 20;                   /* the FPU */
    main();
    for (;;) {}
}
static void Fault_Handler(void) { for (;;) {} }
__attribute__((section(".vectors"), used)) static void (*const vectors[16])(void) = {
    (void (*)(void))(uintptr_t)&_estack, Reset_Handler, Fault_Handler, Fault_Handler, Fault_Handler, Fault_Handler, Fault_Handler, 0, 0, 0, 0,
    Fault_Handler, Fault_Handler, 0, Fault_Handler, SysTick_Handler,
};
