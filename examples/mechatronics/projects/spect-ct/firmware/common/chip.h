/* The STM32L476 of both controllers: 80 MHz, pins, converter, console, and a 1 kHz interrupt. Bare metal, no SDK. */
#ifndef CHIP_H
#define CHIP_H
#include <stdint.h>

#define REG(addr) (*(volatile uint32_t *)(addr))
#define RCC(offset)   REG(0x40021000u + (offset))
#define GPIOA 0x48000000u
#define GPIOB 0x48000400u
#define GPIOC 0x48000800u
#define TIM2  0x40000000u
#define TIM3  0x40000400u
#define TIM4  0x40000800u
#define ADC(offset)   REG(0x50040000u + (offset))
#define USART(offset) REG(0x40004400u + (offset))

static inline uint32_t pin(uint32_t port, uint32_t n) { return (REG(port + 0x10u) >> n) & 1u; }
static inline void drive(uint32_t port, uint32_t n, uint32_t level) { REG(port + 0x18u) = level ? 1u << n : 1u << (n + 16u); }
/* mode: 0 input, 1 output, 2 a timer or the UART (function), 3 analog */
static inline void pin_mode(uint32_t port, uint32_t n, uint32_t mode, uint32_t function)
{
    volatile uint32_t *alt = &REG(port + (n < 8u ? 0x20u : 0x24u));
    *alt = (*alt & ~(15u << (n % 8u * 4u))) | function << (n % 8u * 4u);
    REG(port) = (REG(port) & ~(3u << (n * 2u))) | mode << (n * 2u);
    if (mode == 3u) {
        REG(port + 0x2Cu) |= 1u << n;
    }
}

static inline void clock_80mhz(void)
{
    REG(0x40022000u) = (REG(0x40022000u) & ~7u) | 4u;      /* flash wait states */
    RCC(0x00) |= 1u << 8;                                  /* HSI16 */
    while ((RCC(0x00) & (1u << 10)) == 0) {
    }
    RCC(0x00) &= ~(1u << 24);
    while (RCC(0x00) & (1u << 25)) {
    }
    RCC(0x0C) = 2u | (10u << 8) | (1u << 24);              /* 16 MHz x 10 / 2 */
    RCC(0x00) |= 1u << 24;
    while ((RCC(0x00) & (1u << 25)) == 0) {
    }
    RCC(0x08) = (RCC(0x08) & ~3u) | 3u;
    while (((RCC(0x08) >> 2) & 3u) != 3u) {
    }
    RCC(0x4C) |= 7u | (1u << 13);                          /* ports A B C, ADC */
    RCC(0x58) |= 7u | (1u << 17);                          /* TIM2 TIM3 TIM4, USART2 */
}

static inline void adc_start(void)
{
    RCC(0x88) |= 3u << 28;
    ADC(0x308) = 1u << 16;
    ADC(0x08) &= ~(1u << 29);
    ADC(0x08) |= 1u << 28;
    for (volatile uint32_t i = 0; i < 2000u; i++) {
    }
    ADC(0x08) |= 1u << 31;
    while (ADC(0x08) & (1u << 31)) {
    }
    ADC(0x14) = (2u << 3) | (2u << 6);
    ADC(0x00) = 1u;
    ADC(0x08) |= 1u;
    while ((ADC(0x00) & 1u) == 0) {
    }
}
static inline float volts(uint32_t channel)
{
    ADC(0x30) = channel << 6;
    ADC(0x00) = (1u << 2) | (1u << 3);
    ADC(0x08) |= 1u << 2;
    while ((ADC(0x00) & (1u << 2)) == 0) {
    }
    return (float)(ADC(0x40) & 0xFFFu) * (3.3f / 4095.0f);
}

/* TIM3 on PA6/PA7 and TIM4 on PB6/PB7 count the encoders of both motors. */
static inline void encoders_start(void)
{
    pin_mode(GPIOA, 6, 2, 2);
    pin_mode(GPIOA, 7, 2, 2);
    pin_mode(GPIOB, 6, 2, 2);
    pin_mode(GPIOB, 7, 2, 2);
    for (uint32_t t = TIM3; t <= TIM4; t += 0x400u) {
        REG(t + 0x2Cu) = 0xFFFFu;
        REG(t + 0x18u) = 1u | (1u << 8);
        REG(t + 0x08u) = 3u;
        REG(t) = 1u;
    }
}
static inline uint16_t encoder(int axis) { return (uint16_t)REG((axis ? TIM4 : TIM3) + 0x24u); }

/* console on PA2/PA3, 115200 baud: a buffer that the loop sends from, so that text never holds the control up */
static char out[512];
static uint32_t out_head, out_tail;
static void put(char c)
{
    uint32_t next = (out_head + 1u) % sizeof out;
    if (next != out_tail) {
        out[out_head] = c;
        out_head = next;
    }
}
static void text(const char *s)
{
    while (*s) {
        put(*s++);
    }
}
static inline void tenths(float v)
{
    char digits[12];
    int n = 0;
    uint32_t left = (uint32_t)((v < 0 ? -v : v) * 10.0f + 0.5f);
    if (v < 0 && left) {
        put('-');
    }
    do {
        digits[n++] = (char)('0' + left % 10u);
        left /= 10u;
    } while (left || n < 2);
    while (n) {
        put(digits[--n]);
        if (n == 1) {
            put('.');
        }
    }
}
/* the names of the bits that are set */
static void names(uint32_t bits, const char *const *name)
{
    for (; bits; bits >>= 1, name++) {
        if (bits & 1u) {
            put(' ');
            text(*name);
            if (bits > 1u) {
                put(',');
            }
        }
    }
    text("\r\n");
}
static inline void console_send(void)
{
    if (out_tail != out_head && (USART(0x1C) & (1u << 7))) {
        USART(0x28) = (uint32_t)(unsigned char)out[out_tail];
        out_tail = (out_tail + 1u) % sizeof out;
    }
}
static inline void console_start(void)
{
    pin_mode(GPIOA, 2, 2, 7);
    pin_mode(GPIOA, 3, 2, 7);
    USART(0x0C) = 80000000u / 115200u;
    USART(0x00) = (1u << 3) | (1u << 2) | 1u;
}

extern const void *const vectors[];
static inline void run_1khz(void)              /* TIM2_IRQHandler from now on */
{
    REG(0xE000ED08u) = (uint32_t)vectors;
    REG(TIM2 + 0x28u) = 79u;
    REG(TIM2 + 0x2Cu) = 999u;
    REG(TIM2 + 0x0Cu) = 1u;
    REG(TIM2 + 0x14u) = 1u;
    REG(TIM2 + 0x10u) = 0;
    REG(0xE000E100u) = 1u << 28;
    REG(TIM2) = 1u;
    for (;;) {
        __asm volatile ("wfi");
    }
}
#endif
