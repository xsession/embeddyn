/* EK-LM3S2965: status LED on PG2 (active high), select button on PG4 (active low, pull-up); console on UART0,
 * the FT2232 virtual COM port. */
#include "board.h"

const char board_name[] = "EK-LM3S2965";
const int board_leds = 1;
const int board_has_button = 1;

#define GPIOG 0x40026000u
#define UART0 0x4000C000u

void board_init(void)
{
    REG32(0x400FE104u) |= 1u;                       /* RCGC1: UART0 */
    REG32(0x400FE108u) |= (1u << 6) | 1u;           /* RCGC2: GPIOG, GPIOA */
    for (volatile int i = 0; i < 10; i++) {
    }
    REG32(GPIOG + 0x400u) |= 1u << 2;               /* DIR: PG2 out */
    REG32(GPIOG + 0x510u) |= 1u << 4;               /* PUR: PG4 pull-up */
    REG32(GPIOG + 0x51Cu) |= (1u << 2) | (1u << 4); /* DEN */
    REG32(UART0 + 0x30u) = 0;
    REG32(UART0 + 0x24u) = 27;                      /* IBRD, FBRD: 115200 from 50 MHz */
    REG32(UART0 + 0x28u) = 8;
    REG32(UART0 + 0x2Cu) = 0x60;                    /* LCRH: 8 bits */
    REG32(UART0 + 0x30u) = 0x301;                   /* CTL: UARTEN, TXE, RXE */
}

void led_set(int index, int on)
{
    (void)index;
    REG32(GPIOG + ((1u << 2) << 2)) = on ? (1u << 2) : 0;    /* masked DATA write */
}

int button_pressed(void) { return !(REG32(GPIOG + ((1u << 4) << 2)) & (1u << 4)); }

void uart_putc(char c)
{
    while (REG32(UART0 + 0x18u) & (1u << 5)) {      /* FR.TXFF */
    }
    REG32(UART0) = (uint8_t)c;
}
