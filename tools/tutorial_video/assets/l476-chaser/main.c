/* LED chaser for an STM32L476: four LEDs (PA5, PA6, PA7, PB0) light one after the other, the button on PC13
 * (active low) turns the direction round, and USART2 (PA2, 115200) reports every lap. Bare metal, no SDK. */
#include <stdint.h>

#define REG(a) (*(volatile uint32_t *)(a))
#define RCC_AHB2ENR  REG(0x4002104Cu)
#define RCC_APB1ENR1 REG(0x40021058u)
#define GPIO(port)   (0x48000000u + 0x400u * (uint32_t)((port) - 'A'))
#define MODER(port)  REG(GPIO(port) + 0x00u)
#define PUPDR(port)  REG(GPIO(port) + 0x0Cu)
#define IDR(port)    REG(GPIO(port) + 0x10u)
#define BSRR(port)   REG(GPIO(port) + 0x18u)
#define AFRL(port)   REG(GPIO(port) + 0x20u)
#define USART2       0x40004400u
#define SYST_CSR     REG(0xE000E010u)
#define SYST_RVR     REG(0xE000E014u)

struct led { char port; int pin; };
static const struct led leds[] = {{'A', 5}, {'A', 6}, {'A', 7}, {'B', 0}};
#define LEDS (int)(sizeof leds / sizeof leds[0])

volatile uint32_t ticks;                 /* milliseconds since start, counted by SysTick */
int direction = 1;                       /* 1: forwards, -1: backwards */
unsigned laps;

void SysTick_Handler(void) { ticks++; }

static void uart_put(const char *s)
{
    for (; *s; s++) {
        while (!(REG(USART2 + 0x1Cu) & (1u << 7))) {      /* ISR.TXE */
        }
        REG(USART2 + 0x28u) = (uint8_t)*s;                /* TDR */
    }
}

static void uart_number(unsigned n)
{
    char text[11];
    int i = 10;
    text[i] = 0;
    do {
        text[--i] = (char)('0' + n % 10);
        n /= 10;
    } while (n);
    uart_put(text + i);
}

static void led_set(int index, int on)
{
    const struct led *l = &leds[index];
    BSRR(l->port) = on ? 1u << l->pin : 1u << (l->pin + 16);
}

static int button_pressed(void) { return !(IDR('C') & (1u << 13)); }

static void wait_ms(uint32_t ms)
{
    uint32_t start = ticks;
    int was = button_pressed();
    while (ticks - start < ms) {
        int now = button_pressed();
        if (now && !was) {
            direction = -direction;
            uart_put(direction > 0 ? "button: forwards\r\n" : "button: backwards\r\n");
        }
        was = now;
    }
}

static void init(void)
{
    RCC_AHB2ENR |= 0x7u;                                  /* GPIOA, GPIOB, GPIOC */
    RCC_APB1ENR1 |= 1u << 17;                             /* USART2 */
    for (int k = 0; k < LEDS; k++)
        MODER(leds[k].port) = (MODER(leds[k].port) & ~(3u << 2 * leds[k].pin)) | (1u << 2 * leds[k].pin);
    MODER('C') &= ~(3u << 26);                            /* PC13 input, pull-up */
    PUPDR('C') = (PUPDR('C') & ~(3u << 26)) | (1u << 26);
    MODER('A') = (MODER('A') & ~(3u << 4)) | (2u << 4);   /* PA2: USART2_TX (AF7) */
    AFRL('A') = (AFRL('A') & ~(0xFu << 8)) | (7u << 8);
    REG(USART2 + 0x0Cu) = 35;                             /* 115200 from the 4 MHz MSI clock */
    REG(USART2 + 0x00u) = (1u << 3) | 1u;                 /* TE, UE */
    SYST_RVR = 4000 - 1;                                  /* 1 ms at 4 MHz */
    SYST_CSR = 7;                                         /* processor clock, interrupt, on */
}

int main(void)
{
    init();
    uart_put("\r\nLED chaser: 4 LEDs, the button turns it round\r\n");
    int at = 0;
    for (;;) {
        led_set(at, 1);
        wait_ms(150);
        led_set(at, 0);
        at += direction;
        if (at == LEDS || at < 0) {
            at = direction > 0 ? 0 : LEDS - 1;
            laps++;
            uart_put("lap ");
            uart_number(laps);
            uart_put("\r\n");
        }
    }
}
