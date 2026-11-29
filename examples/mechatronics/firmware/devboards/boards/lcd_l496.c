/* 32L496GDISCOVERY: the 240x240 ST7789H2 TFT on FMC bank 1 (16-bit 8080 bus, RS on A19: commands at 0x60000000, data
 * at 0x60080000). At every blink the demo writes its name and the blink count. Bare metal and short: on the real
 * board the FMC pins (ports D, E, G) also need their alternate function and the MFX expander releases the LCD reset
 * and backlight, as ST's BSP (stm32l496g_discovery_lcd.c) does. */
#include "board.h"
#include "font5x7.h"

#define LCD_REG  (*(volatile uint16_t *)0x60000000u)
#define LCD_DATA (*(volatile uint16_t *)0x60080000u)
#define BACKGROUND 0x0010u                         /* RGB565: dark blue */
#define INK 0xFFE0u                                /* yellow */
#define SCALE 3

static void command(uint8_t c, const uint8_t *p, int n)
{
    LCD_REG = c;
    for (int i = 0; i < n; i++)
        LCD_DATA = p[i];
}

static void window(int x0, int y0, int x1, int y1)
{
    command(0x2A, (const uint8_t[]){0, (uint8_t)x0, 0, (uint8_t)x1}, 4);
    command(0x2B, (const uint8_t[]){0, (uint8_t)y0, 0, (uint8_t)y1}, 4);
    LCD_REG = 0x2C;                                /* RAMWR: pixels follow */
}

static void text(int x, int y, const char *s)
{
    int length = 0;
    while (s[length])
        length++;
    int w = length * 6 * SCALE, h = 7 * SCALE;
    window(x, y, x + w - 1, y + h - 1);
    for (int row = 0; row < h; row++)
        for (int column = 0; column < w; column++) {
            int dx = (column / SCALE) % 6;
            const uint8_t *glyph = font_glyph(s[column / SCALE / 6]);
            LCD_DATA = dx < 5 && ((glyph[dx] >> (row / SCALE)) & 1) ? INK : BACKGROUND;
        }
}

void board_extra_init(void)
{
    REG32(0x40021050u) |= 1u;                      /* RCC AHB3ENR: FMC */
    REG32(0xA0000000u) = 0x000010D9u;              /* FMC BCR1: SRAM, 16 bits, write enable, bank on */
    REG32(0xA0000004u) = 0x00000F12u;              /* FMC BTR1: address setup 2, data phase 15 */
    command(0x01, 0, 0);                           /* software reset */
    command(0x11, 0, 0);                           /* sleep out */
    command(0x3A, (const uint8_t[]){0x05}, 1);     /* RGB565 */
    command(0x36, (const uint8_t[]){0x00}, 1);
    command(0x21, 0, 0);                           /* inversion on (this panel needs it) */
    command(0x29, 0, 0);                           /* display on */
    window(0, 0, 239, 239);
    for (int i = 0; i < 240 * 240; i++)
        LCD_DATA = BACKGROUND;
    text(3, 60, "EMBEDDYN DEMO");               /* 13 characters x 18 = 234 pixels */
}

void board_report(void)
{
    static unsigned count;
    char line[] = "BLINK      ";
    unsigned n = ++count;
    char digits[6];
    int k = 0;
    do {
        digits[k++] = (char)('0' + n % 10);
        n /= 10;
    } while (n && k < 5);
    for (int i = 0; i < k; i++)
        line[6 + i] = digits[k - 1 - i];
    text(3, 140, line);
}
