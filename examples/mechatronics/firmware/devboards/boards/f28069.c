/* LAUNCHXL-F28069M: LD2 (GPIO34) and LD3 (GPIO39), both active low, and the console on SCI-A (GPIO28 RX, GPIO29
 * TX: the XDS100's serial port), 115200 baud from LSPCLK 22.5 MHz. No user button (S1 is reset). Bare metal with
 * TI cl2000 (EABI): the watchdog, GPIO and SCI registers as in the F2806x TRM (SPRUH18); C28x addresses count
 * 16-bit words and protected registers need EALLOW. */
#include "board.h"

const char board_name[] = "LAUNCHXL-F28069M";
const int board_leds = 2;
const int board_has_button = 0;

#define R16(a) (*(volatile unsigned int *)(a))
#define R32(a) (*(volatile unsigned long *)(a))
#define EALLOW __asm(" EALLOW")
#define EDIS __asm(" EDIS")

#define WDCR 0x7029
#define PCLKCR0 0x701C
#define GPAMUX2 0x6F88
#define GPBDIR 0x6F9A
#define GPBSET 0x6FCA
#define GPBCLEAR 0x6FCC
#define SCIA 0x7050                                /* SCICCR +0, SCICTL1 +1, HBAUD +2, LBAUD +3, SCICTL2 +4, TXBUF +9 */

static const unsigned long led_mask[2] = {1UL << 2, 1UL << 7};    /* GPIO34, GPIO39 in port B */

void board_init(void)
{
    EALLOW;
    R16(WDCR) = 0x0068;                            /* watchdog off */
    R16(PCLKCR0) |= 1u << 10;                      /* SCIAENCLK */
    R32(GPAMUX2) = (R32(GPAMUX2) & ~(0xFUL << 24)) | (0x5UL << 24);    /* GPIO28/29: SCIRXDA/SCITXDA */
    R32(GPBSET) = led_mask[0] | led_mask[1];       /* LEDs off (high) */
    R32(GPBDIR) |= led_mask[0] | led_mask[1];
    EDIS;
    R16(SCIA + 0) = 0x0007;                        /* 8 data bits, 1 stop, no parity */
    R16(SCIA + 1) = 0x0003;                        /* TX, RX enabled, in reset */
    R16(SCIA + 2) = 0;
    R16(SCIA + 3) = 23;                            /* 22.5 MHz / (8 * 115200) - 1 */
    R16(SCIA + 1) = 0x0023;                        /* out of reset */
}

void led_set(int index, int on)
{
    if (on)
        R32(GPBCLEAR) = led_mask[index];
    else
        R32(GPBSET) = led_mask[index];
}

int button_pressed(void) { return 0; }

void uart_putc(char c)
{
    while (!(R16(SCIA + 4) & 0x80))                /* TXRDY */
        ;
    R16(SCIA + 9) = (unsigned int)c & 0xFF;
}
