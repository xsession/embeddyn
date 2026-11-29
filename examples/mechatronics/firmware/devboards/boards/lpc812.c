/* LPCXpresso812-MAX / LPCXpresso LPC812: RGB LED red PIO0_7, green PIO0_17 (active low), SW1 on PIO0_5 (active
 * low, freed from RESET by the switch matrix); console on USART0, TXD PIO0_4. */
#include "board.h"

const char board_name[] = "LPCXpresso LPC812";
const int board_leds = 2;
const int board_has_button = 1;

#define GPIO 0xA0000000u
#define USART0 0x40064000u

void board_init(void)
{
    REG32(0x40048080u) |= (1u << 6) | (1u << 7) | (1u << 14) | (1u << 18);   /* SYSAHBCLKCTRL: GPIO, SWM, UART0, IOCON */
    REG32(0x40048094u) = 1;                         /* UARTCLKDIV */
    REG32(0x4000C000u) = 0xFFFF0004u;               /* PINASSIGN0: U0_TXD = PIO0_4, U0_RXD = PIO0_0 */
    REG32(0x4000C1C0u) |= 1u << 6;                  /* PINENABLE0: RESET off PIO0_5 */
    REG32(GPIO + 0x2200u) = (1u << 7) | (1u << 16) | (1u << 17);   /* SET0: all three LEDs off */
    REG32(GPIO + 0x2000u) |= (1u << 7) | (1u << 16) | (1u << 17);  /* DIR0 */
    REG32(USART0 + 0x20u) = 0;                      /* BRG */
    REG32(USART0 + 0x00u) = 1u | (1u << 2);         /* CFG: ENABLE, 8 bits */
}

void led_set(int index, int on)
{
    uint32_t bit = index ? (1u << 17) : (1u << 7);
    REG32(GPIO + (on ? 0x2280u : 0x2200u)) = bit;   /* CLR0 lights (active low) / SET0 */
}

int button_pressed(void) { return !((REG32(GPIO + 0x2100u) >> 5) & 1u); }    /* PIN0 */

void uart_putc(char c)
{
    while (!(REG32(USART0 + 0x08u) & (1u << 2))) {  /* STAT.TXRDY */
    }
    REG32(USART0 + 0x1Cu) = (uint8_t)c;             /* TXDAT */
}
