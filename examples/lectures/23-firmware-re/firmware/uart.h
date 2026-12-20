// STM32L476 (NUCLEO-L476RG): LD2 on PA5, USART2 on PA2 (the ST-LINK's virtual COM port), 4 MHz MSI after reset.
#pragma once
#include <stdint.h>

#define REG(a) (*(volatile uint32_t *)(a))
#define RCC_AHB2ENR  REG(0x4002104Cu)
#define RCC_APB1ENR1 REG(0x40021058u)
#define GPIOA_MODER  REG(0x48000000u)
#define GPIOA_AFRL   REG(0x48000020u)
#define GPIOA_ODR    REG(0x48000014u)
#define USART2_CR1   REG(0x40004400u)
#define USART2_BRR   REG(0x4000440Cu)
#define USART2_ISR   REG(0x4000441Cu)
#define USART2_TDR   REG(0x40004428u)

static inline void board_init(uint32_t baud)
{
    RCC_AHB2ENR |= 1u << 0;                                         // GPIOA
    RCC_APB1ENR1 |= 1u << 17;                                       // USART2
    GPIOA_MODER = (GPIOA_MODER & ~(3u << 10 | 3u << 4)) | 1u << 10 | 2u << 4;   // PA5 out, PA2 alternate
    GPIOA_AFRL = (GPIOA_AFRL & ~(0xFu << 8)) | 7u << 8;             // PA2 = AF7 USART2_TX
    USART2_BRR = 4000000u / baud;
    USART2_CR1 = 1u << 3 | 1u << 0;                                 // TE, UE
}

static inline void uart_puts(const char *text)
{
    while (*text) {
        while (!(USART2_ISR & (1u << 7))) {}
        USART2_TDR = (uint8_t)*text++;
    }
}

static inline void led_toggle(void) { GPIOA_ODR ^= 1u << 5; }
