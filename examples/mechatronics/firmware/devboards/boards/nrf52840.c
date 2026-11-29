/* nRF52840 SuperMini: blue LED on P0.15 (active high), no user button; console on UARTE0 (EasyDMA), TX on P0.06
 * (header pin). */
#include "board.h"

const char board_name[] = "nRF52840 SuperMini";
const int board_leds = 1;
const int board_has_button = 0;

#define P0 0x50000000u
#define UART0 0x40002000u

void board_init(void)
{
    REG32(P0 + 0x50Cu) = 1u << 15;          /* OUTCLR: off */
    REG32(P0 + 0x518u) = 1u << 15;          /* DIRSET */
    REG32(UART0 + 0x50Cu) = 6;              /* PSEL.TXD = P0.06 */
    REG32(UART0 + 0x524u) = 0x01D80000u;    /* BAUDRATE 115200 */
    REG32(UART0 + 0x500u) = 8;              /* ENABLE: UARTE */
}

void led_set(int index, int on)
{
    (void)index;
    REG32(P0 + (on ? 0x508u : 0x50Cu)) = 1u << 15;    /* OUTSET / OUTCLR */
}

int button_pressed(void) { return 0; }

static volatile uint8_t tx_byte;            /* EasyDMA reads from RAM only */

void uart_putc(char c)
{
    tx_byte = (uint8_t)c;
    REG32(UART0 + 0x120u) = 0;              /* EVENTS_ENDTX */
    REG32(UART0 + 0x544u) = (uint32_t)(uintptr_t)&tx_byte;   /* TXD.PTR */
    REG32(UART0 + 0x548u) = 1;              /* TXD.MAXCNT */
    REG32(UART0 + 0x008u) = 1;              /* TASKS_STARTTX */
    for (int i = 0; i < 100000 && !REG32(UART0 + 0x120u); i++) {
    }
}
