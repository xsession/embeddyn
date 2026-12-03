/* LP-MSPM0C1104 LaunchPad: LED1 on PA22 (active high), S1 on PA16 (active low, pull-up);
 * console on UART0, TX on PA17 (the XDS110 back channel). GPIOA is the only GPIO port. */
#include "board.h"

const char board_name[] = "LP-MSPM0C1104";
const int board_leds = 1;
const int board_has_button = 1;

#define GPIOA 0x400A0000u
#define IOMUX 0x40428000u
#define UART0 0x40108000u
#define PINCM(n) (IOMUX + 0x4u + 4u * ((n) - 1u))
#define KEY 0x26000001u

void board_init(void)
{
    REG32(GPIOA + 0x800u) = KEY;                    /* PWREN */
    REG32(UART0 + 0x800u) = KEY;
    REG32(PINCM(23)) = (1u << 7) | 1u;              /* PA22: GPIO */
    REG32(PINCM(17)) = (1u << 7) | (1u << 18) | (1u << 17) | 1u;   /* PA16: GPIO input, pull-up */
    REG32(PINCM(18)) = (1u << 7) | 2u;              /* PA17: UART0 TX */
    REG32(GPIOA + 0x12A0u) = 1u << 22;              /* DOUTCLR */
    REG32(GPIOA + 0x12D0u) = 1u << 22;              /* DOESET */
    REG32(UART0 + 0x1008u) = 1u << 3;               /* CLKSEL: BUSCLK */
    REG32(UART0 + 0x1110u) = 13;                    /* IBRD, FBRD: 115200 from 24 MHz */
    REG32(UART0 + 0x1114u) = 1;
    REG32(UART0 + 0x1104u) = 3u << 4;               /* LCRH: 8 bits */
    REG32(UART0 + 0x1100u) = (1u << 4) | 1u;        /* CTL0: TXE, ENABLE */
}

void led_set(int index, int on)
{
    (void)index;
    REG32(GPIOA + (on ? 0x1290u : 0x12A0u)) = 1u << 22;   /* DOUTSET / DOUTCLR */
}

int button_pressed(void) { return !((REG32(GPIOA + 0x1380u) >> 16) & 1u); }   /* DIN31_0 */

void uart_putc(char c)
{
    while (REG32(UART0 + 0x1108u) & (1u << 7)) {    /* STAT.TXFF */
    }
    REG32(UART0 + 0x1120u) = (uint8_t)c;            /* TXDATA */
}
