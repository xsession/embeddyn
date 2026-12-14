/*
 * A toaster oven on an STM32L476: the state machine of ../oven.html, its C written by CHSM (make), and the pins around it.
 *
 *   PC0 toast button, PC1 bake button, PC2 door switch (high: open)
 *   PA5 heater, PA6 lamp
 *   PA2 USART2, 115200 baud: a line "@oven off TOAST toasting" for each event that moved it
 *   PA3 USART2: a line "@oven TOAST" is that event, as if the button was pressed
 */
#include <stdint.h>
#include "oven.h"

#define REG(address)  (*(volatile uint32_t *)(address))
#define RCC_AHB2ENR   REG(0x4002104Cu)
#define RCC_APB1ENR1  REG(0x40021058u)
#define GPIOA         0x48000000u
#define GPIOC         0x48000800u
#define MODER(port)   REG((port) + 0x00u)
#define IDR(port)     REG((port) + 0x10u)
#define BSRR(port)    REG((port) + 0x18u)
#define AFRL(port)    REG((port) + 0x20u)
#define USART2_CR1    REG(0x40004400u)
#define USART2_BRR    REG(0x4000440Cu)
#define USART2_ISR    REG(0x4000441Cu)
#define USART2_RDR    REG(0x40004424u)
#define USART2_TDR    REG(0x40004428u)
#define SYST_CSR      REG(0xE000E010u)
#define SYST_RVR      REG(0xE000E014u)
#define SYST_CVR      REG(0xE000E018u)

#define CORE_HZ       4000000u                  /* MSI after reset */

oven_t oven;
static volatile bool tick;

void SysTick_Handler(void)
{
    tick = true;
}

static void text(const char *s)
{
    while (*s) {
        while ((USART2_ISR & (1u << 7)) == 0) {
        }
        USART2_TDR = (uint8_t)*s++;
    }
}

/* Called after every event (OVEN_TRACE). Lines for the ticks that change nothing would hide the rest. */
void oven_trace(const char *from, const char *signal, const char *to)
{
    if (from == to) {                           /* the names are constants: the same state, the same address */
        return;
    }
    text("@oven ");
    text(from);
    text(" ");
    text(signal);
    text(" ");
    text(to);
    text("\r\n");
}

/* Events that arrive as text. */
static void listen(void)
{
    static char line[32];
    static uint32_t length;

    while (USART2_ISR & (1u << 5)) {
        char c = (char)USART2_RDR;
        if (c != '\r' && c != '\n') {
            line[length] = c;
            length = length < sizeof line - 1u ? length + 1u : 0u;
        } else {
            line[length] = 0;
            length = 0;
            oven_command(&oven, line);
        }
    }
}

static void pin(uint32_t number, bool on)
{
    BSRR(GPIOA) = on ? 1u << number : 1u << (number + 16u);
}

int main(void)
{
    uint32_t before = 0;

    RCC_AHB2ENR |= 5u;                          /* GPIOA, GPIOC */
    RCC_APB1ENR1 |= 1u << 17;                   /* USART2 */
    MODER(GPIOA) = (MODER(GPIOA) & ~((0xFu << 4) | (3u << 10) | (3u << 12))) | (0xAu << 4) | (1u << 10) | (1u << 12);
    AFRL(GPIOA) |= 0x77u << 8;
    MODER(GPIOC) &= ~0x3Fu;
    USART2_BRR = CORE_HZ / 115200u;
    USART2_CR1 = (1u << 3) | (1u << 2) | 1u;
    SYST_RVR = CORE_HZ / 100u - 1u;             /* 10 ms */
    SYST_CVR = 0;
    SYST_CSR = 7u;

    oven_init(&oven);
    for (;;) {
        while (!tick) {
            __asm volatile ("wfi");
        }
        tick = false;
        listen();
        uint32_t now = IDR(GPIOC) & 7u, rose = now & ~before, fell = before & ~now;
        before = now;
        if (rose & 4u) {
            oven_dispatch(&oven, OVEN_DOOR_OPEN);
        }
        if (fell & 4u) {
            oven_dispatch(&oven, OVEN_DOOR_CLOSE);
        }
        if (rose & 1u) {
            oven_dispatch(&oven, OVEN_TOAST);
        }
        if (rose & 2u) {
            oven_dispatch(&oven, OVEN_BAKE);
        }
        oven_dispatch(&oven, OVEN_TICK);
        pin(5, oven.heater);
        pin(6, oven.lamp);
    }
}
