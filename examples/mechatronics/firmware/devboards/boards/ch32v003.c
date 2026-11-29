/* A CH32V003F4P6 board: the LED on PD0 (active high, an assumption: see the board file), the console on USART1
 * (TX PD5, 115200 baud from the 24 MHz HSI). The QingKe SysTick interrupts every millisecond and the demo prints
 * the uptime it counted, which also shows the PFIC's vector table working. Bare metal: RCC, GPIO (CFGLR, OUTDR,
 * BSHR), USART (STATR, DATAR, BRR, CTLR1) and STK as in the CH32V003 reference manual. */
#include "board.h"

const char board_name[] = "CH32V003F4P6";
const int board_leds = 1;
const int board_has_button = 0;

#define RCC_APB2PCENR 0x40021018u
#define GPIOD 0x40011400u
#define USART1 0x40013800u
#define STK 0xE000F000u
#define PFIC 0xE000E000u

static volatile uint32_t milliseconds;

__attribute__((interrupt)) void SysTick_Handler(void)
{
    REG32(STK + 0x04) = 0;                         /* clear CNTIF */
    milliseconds++;
}

void board_init(void)
{
    REG32(RCC_APB2PCENR) |= (1u << 5) | (1u << 14) | 1u;           /* IOPD, USART1, AFIO */
    uint32_t cfg = REG32(GPIOD);
    cfg &= ~((0xFu << 0) | (0xFu << 20));
    REG32(GPIOD) = cfg | (0x1u << 0) | (0xBu << 20);                 /* PD0 output, PD5 alternate push-pull */
    REG32(GPIOD + 0x14) = 1u;                                         /* LED off */
    REG32(USART1 + 0x08) = 24000000u / 115200u;                      /* BRR */
    REG32(USART1 + 0x0C) = (1u << 13) | (1u << 3) | (1u << 2);       /* UE, TE, RE */
}

void board_extra_init(void)
{
    REG32(STK + 0x10) = 24000u - 1u;                                  /* 1 ms at HCLK 24 MHz */
    REG32(STK + 0x08) = 0;
    REG32(STK + 0x04) = 0;
    REG32(PFIC + 0x100) = 1u << 12;                                   /* IENR: SysTick */
    REG32(STK) = 0xFu;                                                /* STE, STIE, HCLK, STRE */
}

static void put(const char *s)
{
    while (*s)
        uart_putc(*s++);
}

void board_report(void)
{
    char text[12];
    int i = 11;
    uint32_t n = milliseconds;
    text[i] = 0;
    do {
        text[--i] = (char)('0' + n % 10);
        n /= 10;
    } while (n);
    put("uptime ");
    put(text + i);
    put(" ms\r\n");
}

void led_set(int index, int on)
{
    (void)index;
    REG32(GPIOD + 0x10) = on ? 1u : (1u << 16);                       /* BSHR */
}

int button_pressed(void) { return 0; }

void uart_putc(char c)
{
    while (!(REG32(USART1) & (1u << 7)))                              /* TXE */
        ;
    REG32(USART1 + 0x04) = (uint8_t)c;
}
