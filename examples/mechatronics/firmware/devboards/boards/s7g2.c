/* Renesas Synergy SK-S7G2: LED1/LED2 (P600/P601, assumed active low), switch S4 (P006, pressed = low), the console
 * on SCI3 (TXD P707, RXD P706: the kit's RS-232 header) and the 240x320 ILI9341V TFT on RSPI0 (CS P103, D/C P115,
 * reset P610), where the demo writes its name and the blink count. Bare metal: PORT (PCNTR1-3), PFS, SCI (SMR, BRR,
 * SCR, TDR, SSR) and RSPI (SPCR, SPSR, SPDR, SPCMD0) as in the S7G2 / RA6M3 manuals. */
#include "board.h"
#include "font5x7.h"

const char board_name[] = "SK-S7G2";
const int board_leds = 2;
const int board_has_button = 1;

#define PORT(n) (0x40040000u + 0x20u * (n))       /* PCNTR1 +0 (PDR, PODR), PCNTR2 +4 (PIDR), PCNTR3 +8 (POSR, PORR) */
#define PFS(port, pin) (0x40040800u + 0x40u * (port) + 4u * (pin))
#define PWPR 0x40040D03u
#define MSTPCRB 0x40047000u
#define SCI3 0x40070060u
#define RSPI0 0x40072000u

static void pin_output(int port, int pin, int high)
{
    REG32(PORT(port) + 0x08) = high ? (1u << pin) : (1u << (pin + 16));
    REG32(PORT(port)) |= 1u << pin;
}

static void pin_write(int port, int pin, int high)
{
    REG32(PORT(port) + 0x08) = high ? (1u << pin) : (1u << (pin + 16));
}

void board_init(void)
{
    REG32(MSTPCRB) &= ~((1u << 28) | (1u << 19));  /* SCI3, RSPI0 on */
    REG8(PWPR) = 0x00;                             /* PFS writes enabled */
    REG8(PWPR) = 0x40;
    REG32(PFS(7, 7)) = (5u << 24) | (1u << 16);    /* P707 TXD3: PSEL 5, peripheral */
    REG32(PFS(7, 6)) = (5u << 24) | (1u << 16);    /* P706 RXD3 */
    REG32(PFS(0, 6)) = 1u << 4;                    /* S4: input, pull-up (PCR) */
    REG32(PFS(0, 5)) = 1u << 4;                    /* S5 */
    pin_output(6, 0, 1);                           /* LEDs off (high) */
    pin_output(6, 1, 1);
    REG8(SCI3 + 0x02) = 0;                         /* SCR */
    REG8(SCI3 + 0x00) = 0;                         /* SMR: 8N1, PCLKA/1 */
    REG8(SCI3 + 0x01) = 64;                        /* BRR: 115200 baud from 120 MHz */
    REG8(SCI3 + 0x02) = (1u << 5) | (1u << 4);     /* TE, RE */
}

void led_set(int index, int on) { pin_write(6, index, !on); }

int button_pressed(void) { return !(REG32(PORT(0) + 0x04) & (1u << 6)); }

void uart_putc(char c)
{
    while (!(REG8(SCI3 + 0x04) & 0x80))            /* TDRE */
        ;
    REG8(SCI3 + 0x03) = (uint8_t)c;
}

/* ---- the TFT ---- */
#define BACKGROUND 0x0010u                         /* RGB565: dark blue */
#define INK 0xFFE0u                                /* yellow */
#define SCALE 3

static void spi(uint8_t b)
{
    REG8(RSPI0 + 0x04) = b;
    while (!(REG8(RSPI0 + 0x03) & 0x80))           /* SPRF */
        ;
    (void)REG8(RSPI0 + 0x04);
}

static void command(uint8_t c, const uint8_t *p, int n)
{
    pin_write(1, 15, 0);                           /* D/C: command */
    spi(c);
    pin_write(1, 15, 1);
    for (int i = 0; i < n; i++)
        spi(p[i]);
}

static void pixel(uint16_t colour)
{
    spi((uint8_t)(colour >> 8));
    spi((uint8_t)colour);
}

static void window(int x0, int y0, int x1, int y1)
{
    command(0x2A, (const uint8_t[]){0, (uint8_t)x0, 0, (uint8_t)x1}, 4);
    command(0x2B, (const uint8_t[]){(uint8_t)(y0 >> 8), (uint8_t)y0, (uint8_t)(y1 >> 8), (uint8_t)y1}, 4);
    command(0x2C, 0, 0);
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
            pixel(dx < 5 && ((glyph[dx] >> (row / SCALE)) & 1) ? INK : BACKGROUND);
        }
}

void board_extra_init(void)
{
    pin_output(1, 3, 0);                           /* CS low: the panel is the only device */
    pin_output(1, 15, 1);                          /* D/C */
    pin_output(6, 10, 1);                          /* reset released */
    REG8(RSPI0 + 0x0A) = 4;                        /* SPBR: 12 MHz */
    REG16(RSPI0 + 0x10) = 0x0700;                  /* SPCMD0: 8-bit frames */
    REG8(RSPI0 + 0x00) = 0x48;                     /* SPE, MSTR */
    command(0x01, 0, 0);                           /* software reset */
    command(0x11, 0, 0);                           /* sleep out */
    command(0x3A, (const uint8_t[]){0x55}, 1);     /* RGB565 */
    command(0x29, 0, 0);                           /* display on */
    window(0, 0, 239, 319);
    for (int i = 0; i < 240 * 320; i++)
        pixel(BACKGROUND);
    text(3, 80, "EMBEDDYN DEMO");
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
    text(3, 180, line);
}
