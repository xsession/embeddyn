/* SAMD10 Xplained Mini: LED0 on PA09 (active high), SW0 on PA25 (active low, pull-up); console on SERCOM2 USART
 * (PA10 TX), the mEDBG virtual COM port. */
#include "board.h"

const char board_name[] = "SAMD10 Xplained Mini";
const int board_leds = 1;
const int board_has_button = 1;

#define PORT 0x41004400u
#define SERCOM2 0x42001000u

void board_init(void)
{
    REG32(PORT + 0x14u) = 1u << 9;                  /* OUTCLR: LED off */
    REG32(PORT + 0x08u) = 1u << 9;                  /* DIRSET */
    REG8(PORT + 0x40u + 25u) = 0x06;                /* PINCFG25: INEN, PULLEN */
    REG32(PORT + 0x18u) = 1u << 25;                 /* OUTSET: pull-up */
    REG32(0x40000420u) |= 1u << 4;                  /* PM APBCMASK: SERCOM2 */
    REG16(0x40000C02u) = 0x4000u | 0x10u;           /* GCLK CLKCTRL: CLKEN, GEN0 -> SERCOM2_CORE */
    REG32(SERCOM2 + 0x00u) = (1u << 30) | (1u << 16) | (1u << 2);   /* CTRLA: LSB first, TX on PAD2, USART */
    REG32(SERCOM2 + 0x04u) = 1u << 16;              /* CTRLB: TXEN */
    REG16(SERCOM2 + 0x0Cu) = 50437;                 /* BAUD: 115200 from 8 MHz */
    REG32(SERCOM2 + 0x00u) |= 1u << 1;              /* ENABLE */
}

void led_set(int index, int on)
{
    (void)index;
    REG32(PORT + (on ? 0x18u : 0x14u)) = 1u << 9;
}

int button_pressed(void) { return !((REG32(PORT + 0x20u) >> 25) & 1u); }

void uart_putc(char c)
{
    while (!(REG8(SERCOM2 + 0x18u) & 1u)) {         /* INTFLAG.DRE */
    }
    REG16(SERCOM2 + 0x28u) = (uint8_t)c;
}
