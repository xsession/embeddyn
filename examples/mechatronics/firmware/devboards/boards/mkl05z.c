/* FRDM-KL05Z: RGB LED red PTB8, green PTB9 (active low); no user button (reset only); console on UART0, TX on
 * PTB1 (OpenSDA virtual COM port). The COP watchdog runs from reset and is stopped first. */
#include "board.h"

const char board_name[] = "FRDM-KL05Z";
const int board_leds = 2;
const int board_has_button = 0;

#define GPIOB 0x400FF040u
#define PORTB 0x4004A000u
#define UART0 0x4006A000u

void board_early(void) { REG32(0x40048100u) = 0; }  /* SIM_COPC: watchdog off */

/* Flash configuration field (0x400): backdoor key, protection off, FOPT default, FSEC unsecured. */
__attribute__((section(".flashcfg"), used)) const uint8_t flash_config[16] = {
    0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFE, 0xFF, 0xFF, 0xFF};

void board_init(void)
{
    REG32(0x40048038u) |= (1u << 9) | (1u << 10);   /* SCGC5: PORTA, PORTB */
    REG32(0x40048034u) |= 1u << 10;                 /* SCGC4: UART0 */
    REG32(0x40048004u) = (REG32(0x40048004u) & ~(3u << 26)) | (1u << 26);   /* SOPT2: UART0 from MCGFLLCLK */
    REG32(PORTB + 4u * 8u) = 1u << 8;               /* PTB8, PTB9, PTB10: GPIO */
    REG32(PORTB + 4u * 9u) = 1u << 8;
    REG32(PORTB + 4u * 10u) = 1u << 8;
    REG32(PORTB + 4u * 1u) = 2u << 8;               /* PTB1: UART0 TX */
    REG32(GPIOB + 0x04u) = (1u << 8) | (1u << 9) | (1u << 10);    /* PSOR: all three LEDs off */
    REG32(GPIOB + 0x14u) |= (1u << 8) | (1u << 9) | (1u << 10);   /* PDDR */
    REG8(UART0 + 0x00u) = 0;                        /* BDH, BDL: 115200 from 21 MHz (OSR 16) */
    REG8(UART0 + 0x01u) = 11;
    REG8(UART0 + 0x03u) = 1u << 3;                  /* C2: TE */
}

void led_set(int index, int on)
{
    uint32_t bit = index ? (1u << 9) : (1u << 8);
    REG32(GPIOB + (on ? 0x08u : 0x04u)) = bit;      /* PCOR lights (active low) / PSOR */
}

int button_pressed(void) { return 0; }

void uart_putc(char c)
{
    while (!(REG8(UART0 + 0x04u) & (1u << 7))) {    /* S1.TDRE */
    }
    REG8(UART0 + 0x07u) = (uint8_t)c;               /* D */
}
