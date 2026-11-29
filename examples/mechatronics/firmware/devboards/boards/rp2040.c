/* Raspberry Pi Pico: LED on GPIO25 (active high), no user button (BOOTSEL is on the flash chip select);
 * console on UART0, TX on GPIO0. Boot stage 2 (boot2.S) only points the core at the vector table. */
#include "board.h"

const char board_name[] = "Raspberry Pi Pico";
const int board_leds = 1;
const int board_has_button = 0;

#define RESETS 0x4000C000u
#define IO_BANK0 0x40014000u
#define SIO 0xD0000000u
#define UART0 0x40034000u

void board_init(void)
{
    uint32_t bits = (1u << 5) | (1u << 8) | (1u << 22);        /* IO_BANK0, PADS_BANK0, UART0 */
    REG32(RESETS + 0x3000u) = bits;                            /* atomic clear: out of reset */
    for (int i = 0; i < 100000 && (REG32(RESETS + 0x8u) & bits) != bits; i++) {
    }
    REG32(IO_BANK0 + 8u * 25u + 4u) = 5;                       /* GPIO25: SIO */
    REG32(IO_BANK0 + 8u * 0u + 4u) = 2;                        /* GPIO0: UART0 TX */
    REG32(SIO + 0x18u) = 1u << 25;                             /* GPIO_OUT_CLR */
    REG32(SIO + 0x24u) = 1u << 25;                             /* GPIO_OE_SET */
    REG32(UART0 + 0x24u) = 67;                                 /* IBRD, 115200 from 125 MHz */
    REG32(UART0 + 0x28u) = 52;                                 /* FBRD */
    REG32(UART0 + 0x2Cu) = 0x70;                               /* LCR_H: 8 bits, FIFO */
    REG32(UART0 + 0x30u) = 0x301;                              /* CR: UARTEN, TXE, RXE */
}

void led_set(int index, int on)
{
    (void)index;
    REG32(SIO + (on ? 0x14u : 0x18u)) = 1u << 25;              /* GPIO_OUT_SET / CLR */
}

int button_pressed(void) { return 0; }

void uart_putc(char c)
{
    while (REG32(UART0 + 0x18u) & (1u << 5)) {                 /* FR.TXFF */
    }
    REG32(UART0) = (uint8_t)c;
}
