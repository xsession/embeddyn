/* Renesas YRPBRL78G13 (R5F100LEA, RL78/G13): LED D2 on P77 (assumed active low), the console on UART2 (SAU1
 * channels 0/1, TxD2 P13, RxD2 P14: the board's USB virtual UART), 115200 baud from the 32 MHz on-chip clock. No
 * user switch. Bare metal: ports (P, PM), the serial array unit (PER0, SPS, SMR, SCR, SDR, SO, SOE, SS, SSR) as in
 * the RL78/G13 hardware manual (R01UH0146). */
#include "board.h"

const char board_name[] = "YRPBRL78G13 (RL78/G13)";
const int board_leds = 1;
const int board_has_button = 0;

#define P1    REG8(0xFFF01)
#define P7    REG8(0xFFF07)
#define PM1   REG8(0xFFF21)
#define PM7   REG8(0xFFF27)
#define PER0  REG8(0xF00F0)
#define SSR10 REG16(0xF0140)
#define SMR10 REG16(0xF0150)
#define SMR11 REG16(0xF0152)
#define SCR10 REG16(0xF0158)
#define SCR11 REG16(0xF015A)
#define SS1   REG16(0xF0162)
#define SPS1  REG16(0xF0166)
#define SO1   REG16(0xF0168)
#define SOE1  REG16(0xF016A)
#define SOL1  REG16(0xF0174)
#define SDR10 REG16(0xFFF48)
#define SDR11 REG16(0xFFF4A)
#define TXD2  REG8(0xFFF48)

void board_init(void)
{
    P7 |= 0x80;                                    /* LED off (high) */
    PM7 &= (uint8_t)~0x80;                         /* P77 output */
    PER0 |= 0x08;                                  /* SAU1EN */
    SPS1 = 0x0001;                                 /* CK00 = fCLK / 2 = 16 MHz */
    SMR10 = 0x0022;                                /* channel 0: UART, transmit, buffer-empty interrupt */
    SCR10 = 0x8097;                                /* transmit, no parity, LSB first, 1 stop bit, 8 bits */
    SDR10 = (uint16_t)(68u << 9);                  /* 16 MHz / (2 * (68 + 1)) = 115942 baud */
    SMR11 = 0x0122;                                /* channel 1: UART, receive, RxD2 pin */
    SCR11 = 0x4097;
    SDR11 = (uint16_t)(68u << 9);
    SOL1 &= (uint16_t)~1u;
    SO1 |= 1u;
    SOE1 |= 1u;
    P1 |= 0x08;                                    /* TxD2 idles high */
    PM1 &= (uint8_t)~0x08;                         /* P13 output, P14 input */
    SS1 = 0x0003;                                  /* start channels 0 and 1 */
}

void led_set(int index, int on)
{
    (void)index;
    if(on)
        P7 &= (uint8_t)~0x80;
    else
        P7 |= 0x80;
}

int button_pressed(void) { return 0; }

void uart_putc(char c)
{
    while(SSR10 & 0x0020)                          /* BFF: the buffer still holds a byte */
        ;
    TXD2 = (uint8_t)c;
}
