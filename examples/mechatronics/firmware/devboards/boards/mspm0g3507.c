/* LP-MSPM0G3507 LaunchPad: LED1 on PA0, RGB LED2 green on PB27 (both active high), S2 on PB21 (active low,
 * pull-up); console on UART0, TX on PA10 (the XDS110 back channel). */
#include "board.h"

const char board_name[] = "LP-MSPM0G3507";
const int board_leds = 2;
const int board_has_button = 1;

#define GPIOA 0x400A0000u
#define GPIOB 0x400A2000u
#define IOMUX 0x40428000u
#define UART0 0x40108000u
#define PINCM(n) (IOMUX + 0x4u + 4u * ((n) - 1u))
#define KEY 0x26000001u

void board_init(void)
{
    REG32(GPIOA + 0x800u) = KEY;                    /* PWREN */
    REG32(GPIOB + 0x800u) = KEY;
    REG32(UART0 + 0x800u) = KEY;
    REG32(PINCM(1)) = (1u << 7) | 1u;               /* PA0: GPIO */
    REG32(PINCM(58)) = (1u << 7) | 1u;              /* PB27: GPIO */
    REG32(PINCM(49)) = (1u << 7) | (1u << 18) | (1u << 17) | 1u;   /* PB21: GPIO input, pull-up */
    REG32(PINCM(21)) = (1u << 7) | 2u;              /* PA10: UART0 TX */
    REG32(GPIOA + 0x12A0u) = 1u << 0;               /* DOUTCLR */
    REG32(GPIOB + 0x12A0u) = 1u << 27;
    REG32(GPIOA + 0x12D0u) = 1u << 0;               /* DOESET */
    REG32(GPIOB + 0x12D0u) = 1u << 27;
    REG32(UART0 + 0x1008u) = 1u << 3;               /* CLKSEL: BUSCLK */
    REG32(UART0 + 0x1110u) = 17;                    /* IBRD, FBRD: 115200 from 32 MHz */
    REG32(UART0 + 0x1114u) = 23;
    REG32(UART0 + 0x1104u) = 3u << 4;               /* LCRH: 8 bits */
    REG32(UART0 + 0x1100u) = (1u << 4) | 1u;        /* CTL0: TXE, ENABLE */
}

void led_set(int index, int on)
{
    uint32_t port = index ? GPIOB : GPIOA, bit = index ? (1u << 27) : 1u;
    REG32(port + (on ? 0x1290u : 0x12A0u)) = bit;   /* DOUTSET / DOUTCLR */
}

int button_pressed(void) { return !((REG32(GPIOB + 0x1380u) >> 21) & 1u); }   /* DIN31_0 */

void uart_putc(char c)
{
    while (REG32(UART0 + 0x1108u) & (1u << 7)) {    /* STAT.TXFF */
    }
    REG32(UART0 + 0x1120u) = (uint8_t)c;            /* TXDATA */
}
