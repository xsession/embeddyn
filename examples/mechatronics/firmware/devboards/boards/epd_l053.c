/* 32L0538DISCOVERY: the GDE021A1 e-paper (172x72, 4 greys) on SPI1 (PB3 SCK, PB5 MOSI), D/C on PB11, RESET on
 * PB2. At every blink the demo draws its name and the blink count and refreshes the panel. Bare metal: the STM32L0
 * SPI (CR1, SR, DR) and the panel's controller commands as in ST's BSP driver (gde021a1.c). */
#include "board.h"
#include "font5x7.h"

#define SPI1 0x40013000u
#define GPIOB 0x50000400u
#define WIDTH 172                                  /* RAM Y: the panel's long side */
#define BYTES 18                                   /* RAM X: 4 pixels per byte, 72 rows */

static void spi_send(uint8_t value)
{
    while (!(REG32(SPI1 + 0x08) & 2u))             /* TXE */
        ;
    REG8(SPI1 + 0x0C) = value;
    while (REG32(SPI1 + 0x08) & 0x80u)             /* BSY */
        ;
}

static void dc(int data) { REG32(GPIOB + 0x18) = data ? (1u << 11) : (1u << 27); }

static void command(uint8_t c, const uint8_t *p, int n)
{
    dc(0);
    spi_send(c);
    dc(1);
    for (int i = 0; i < n; i++)
        spi_send(p[i]);
}

static char line1[] = "EMBEDDYN DEMO", line2[] = "BLINK      ";

/* pixel (column, row) of the picture: the two text lines at 2x, black (0) on white (3) */
static int ink(int column, int row)
{
    const char *text = row < 36 ? line1 : line2;
    int top = row < 36 ? 8 : 44, x = column - 4, y = row - top;
    if (x < 0 || y < 0 || y >= 14)
        return 0;
    int index = x / 12, dx = (x % 12) / 2, length = 0;
    while (text[length])
        length++;
    if (dx >= 5 || index >= length)
        return 0;
    return (font_glyph(text[index])[dx] >> (y / 2)) & 1;
}

void board_extra_init(void)
{
    REG32(0x40021034u) |= 1u << 12;                /* RCC APB2ENR: SPI1 */
    uint32_t moder = REG32(GPIOB);
    moder &= ~((3u << 22) | (3u << 4));
    REG32(GPIOB) = moder | (1u << 22) | (1u << 4); /* PB11 D/C, PB2 RESET: outputs */
    REG32(GPIOB + 0x18) = 1u << 18;                /* RESET low ... */
    REG32(GPIOB + 0x18) = 1u << 2;                 /* ... and high */
    REG32(SPI1) = (1u << 9) | (1u << 8) | (1u << 6) | (1u << 2);    /* SSM, SSI, SPE, master */
    command(0x10, (const uint8_t[]){0x00}, 1);     /* deep sleep off */
    command(0x11, (const uint8_t[]){0x03}, 1);     /* data entry: X and Y increment, X first */
}

void board_report(void)
{
    static unsigned count;
    unsigned n = ++count;
    for (int i = 10; i >= 6; i--) {                /* "BLINK n", right after the word */
        line2[i] = ' ';
    }
    char digits[6];
    int k = 0;
    do {
        digits[k++] = (char)('0' + n % 10);
        n /= 10;
    } while (n && k < 5);
    for (int i = 0; i < k; i++)
        line2[6 + i] = digits[k - 1 - i];
    command(0x44, (const uint8_t[]){0x00, BYTES - 1}, 2);
    command(0x45, (const uint8_t[]){0x00, WIDTH - 1}, 2);
    command(0x4E, (const uint8_t[]){0x00}, 1);
    command(0x4F, (const uint8_t[]){0x00}, 1);
    dc(0);
    spi_send(0x24);                                /* write RAM */
    dc(1);
    for (int column = 0; column < WIDTH; column++)
        for (int b = 0; b < BYTES; b++) {
            uint8_t v = 0;
            for (int p = 0; p < 4; p++)
                v |= (uint8_t)((ink(column, b * 4 + p) ? 0 : 3) << (6 - 2 * p));
            spi_send(v);
        }
    command(0x22, (const uint8_t[]){0xC4}, 1);     /* update: clock, analog, display */
    command(0x20, 0, 0);                           /* master activation */
}
