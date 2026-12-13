/* Motion panel: the example firmware of an imported board (docs/guides/your-own-board.md).
 *
 * The pot points the servo, the knob sets the motor's speed (push it: the other direction), Start and Stop run the motor,
 * the fan relay follows the temperature while "Auto" is on. The OLED and the 4-digit display show it all; the RGB LED is
 * as bright as the photocell is dark. PWM comes from the timers, as in real firmware. STM32F411, 16 MHz from reset. */
#include <stdint.h>
#include "font5x7.h"

#define R(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define GPIO(p, r) R(0x40020000u + 0x400u * (p) + (r))     /* 0 MODER, 0x10 IDR, 0x18 BSRR, 0x20 AFR */
#define TIM(b, r) R((b) + (r))
#define TIM1 0x40010000u
#define TIM2 0x40000000u
#define TIM3 0x40000400u
#define TIM4 0x40000800u
#define USART2 0x40004400u
#define I2C1 0x40005400u
#define ADC1 0x40012000u
enum { PA, PB, PC };

extern uint32_t _estack, _sidata, _sdata, _edata, _sbss, _ebss;
static volatile uint32_t ticks;                             /* quarter milliseconds */
static volatile int32_t turned;

/* --- pins --- */
static void pin_mode(int port, int pin, int mode, int function)         /* 0 input, 1 output, 2 alternate, 3 analog */
{
    GPIO(port, 0x20 + 4 * (pin / 8)) = (GPIO(port, 0x20 + 4 * (pin / 8)) & ~(15u << (4 * (pin % 8)))) | ((uint32_t)function << (4 * (pin % 8)));
    GPIO(port, 0) = (GPIO(port, 0) & ~(3u << (2 * pin))) | ((uint32_t)mode << (2 * pin));
}
static void pin_pull_up(int port, int pin) { GPIO(port, 0x0C) = (GPIO(port, 0x0C) & ~(3u << (2 * pin))) | (1u << (2 * pin)); }
static void pin_set(int port, int pin, int on) { GPIO(port, 0x18) = 1u << (pin + (on ? 0 : 16)); }
static int pin_get(int port, int pin) { return (GPIO(port, 0x10) >> pin) & 1; }

/* --- time, and the knob's quadrature, four times a millisecond --- */
static void SysTick_Handler(void)
{
    static const int8_t step[16] = {0, 1, -1, 0, -1, 0, 0, 1, 1, 0, 0, -1, 0, -1, 1, 0};
    static int last = 3;
    int now = pin_get(PB, 12) << 1 | pin_get(PB, 13);
    turned -= step[last << 2 | now];
    last = now;
    ticks++;
}
static void wait_ms(uint32_t ms) { uint32_t from = ticks; while (ticks - from < 4 * ms) {} }

/* --- console --- */
static void put(char c) { while (!(R(USART2) & 0x80)) {} R(USART2 + 4) = (uint8_t)c; }
static void print(const char *s) { while (*s) put(*s++); }
static char *number(char *to, int value, int width)
{
    char digits[12];
    int n = 0, minus = value < 0;
    unsigned v = minus ? -value : value;
    do digits[n++] = (char)('0' + v % 10); while (v /= 10);
    if (minus) digits[n++] = '-';
    while (width-- > n) *to++ = ' ';
    while (n) *to++ = digits[--n];
    *to = 0;
    return to;
}

static char *word(char *to, const char *s) { while (*s) *to++ = *s++; return to; }

/* --- I2C: the OLED (0x3C) and the LM75 thermometer (0x48) --- */
static int i2c_start(int address)
{
    R(I2C1) |= 0x100 | 0x400;
    for (int k = 0; !(R(I2C1 + 0x14) & 1); k++) if (k > 10000) return 0;
    R(I2C1 + 0x10) = address;
    for (int k = 0; !(R(I2C1 + 0x14) & 2); k++) if (k > 10000) return 0;
    (void)R(I2C1 + 0x18);
    return 1;
}
static void i2c_send(int byte) { while (!(R(I2C1 + 0x14) & 0x80)) {} R(I2C1 + 0x10) = byte; }
static void i2c_stop(void) { while (!(R(I2C1 + 0x14) & 4)) {} R(I2C1) |= 0x200; }
static int temperature(void)                                /* tenths of a degree */
{
    if (!i2c_start(0x48 << 1)) return 0;
    i2c_send(0);
    while (!(R(I2C1 + 0x14) & 4)) {}
    i2c_start(0x48 << 1 | 1);
    while (!(R(I2C1 + 0x14) & 0x40)) {}
    int high = (int8_t)R(I2C1 + 0x10);
    R(I2C1) = (R(I2C1) & ~0x400u) | 0x200;                  /* the last byte: no acknowledge, stop */
    while (!(R(I2C1 + 0x14) & 0x40)) {}
    int raw = high * 256 + (int)(R(I2C1 + 0x10) & 0xFF);
    return (raw >> 5) * 10 / 8;
}

/* --- OLED: SSD1306, 128 x 64 --- */
static void oled_command(const uint8_t *c, int n)
{
    if (!i2c_start(0x3C << 1)) return;
    i2c_send(0);
    while (n--) i2c_send(*c++);
    i2c_stop();
}
static void oled_begin(void)
{
    static const uint8_t setup[] = {0xAE, 0xA8, 0x3F, 0xD3, 0, 0x40, 0xA1, 0xC8, 0xDA, 0x12, 0x81, 0x7F, 0xA4, 0xA6, 0xD5, 0x80, 0x8D, 0x14, 0x20, 0, 0xAF};
    oled_command(setup, sizeof setup);
}
static const uint8_t *glyph(char c)
{
    static const uint8_t none[5], percent[5] = {0x23, 0x13, 0x08, 0x64, 0x62}, dot[5] = {0, 0x60, 0x60, 0, 0}, dash[5] = {8, 8, 8, 8, 8};
    if (c >= '0' && c <= '9') return font_digits[c - '0'];
    if (c >= 'A' && c <= 'Z') return font_letters[c - 'A'];
    return c == '%' ? percent : c == '.' ? dot : c == '-' ? dash : none;
}
static void oled_text(int line, const char *text)           /* a whole line of 21 characters */
{
    uint8_t window[] = {0x21, 0, 127, 0x22, (uint8_t)line, (uint8_t)line};
    oled_command(window, sizeof window);
    if (!i2c_start(0x3C << 1)) return;
    i2c_send(0x40);
    i2c_send(0);
    for (int n = 0; n < 21; n++) {
        const uint8_t *g = glyph(*text);
        if (*text) text++;
        for (int k = 0; k < 5; k++) i2c_send(g[k]);
        i2c_send(0);
    }
    i2c_send(0);
    i2c_stop();
}
static void oled_bar(int line, int percent)
{
    uint8_t window[] = {0x21, 0, 127, 0x22, (uint8_t)line, (uint8_t)line};
    oled_command(window, sizeof window);
    if (!i2c_start(0x3C << 1)) return;
    i2c_send(0x40);
    for (int x = 0; x < 128; x++) i2c_send(x == 0 || x == 127 ? 0x7E : x * 100 < percent * 127 ? 0x7E : 0x42);
    i2c_stop();
}

/* --- TM1637: four digits on PB15 (clock) and PB14 (data) --- */
static void tm_wait(void) { for (volatile int k = 0; k < 8; k++) {} }
static void tm_line(int pin, int level) { pin_set(PB, pin, level); tm_wait(); }
static void tm_byte(int byte)
{
    for (int k = 0; k < 8; k++, byte >>= 1) { tm_line(15, 0); tm_line(14, byte & 1); tm_line(15, 1); }
    tm_line(15, 0); tm_line(14, 1); tm_line(15, 1); tm_line(15, 0);     /* the acknowledge bit */
}
static void tm_start(void) { tm_line(14, 1); tm_line(15, 1); tm_line(14, 0); tm_line(15, 0); }
static void tm_stop(void) { tm_line(14, 0); tm_line(15, 1); tm_line(14, 1); }
static void tm_show(int value)
{
    static const uint8_t segments[10] = {0x3F, 0x06, 0x5B, 0x4F, 0x66, 0x6D, 0x7D, 0x07, 0x7F, 0x6F};
    uint8_t digit[4] = {0, 0, 0, 0};
    int minus = value < 0, k = 3;
    unsigned v = minus ? -value : value;
    do digit[k--] = segments[v % 10]; while ((v /= 10) && k >= 0);
    if (minus && k >= 0) digit[k] = 0x40;
    tm_start(); tm_byte(0x40); tm_stop();
    tm_start(); tm_byte(0xC0); for (k = 0; k < 4; k++) tm_byte(digit[k]); tm_stop();
    tm_start(); tm_byte(0x8F); tm_stop();
}

static int analog(int channel)                              /* 0..4095 */
{
    R(ADC1 + 0x34) = channel;
    R(ADC1 + 0x08) |= 1u << 30;
    while (!(R(ADC1) & 2)) {}
    return R(ADC1 + 0x4C) & 0xFFF;
}

static void timer_pwm(uint32_t timer, int prescaler, int period)
{
    TIM(timer, 0x28) = prescaler - 1;
    TIM(timer, 0x2C) = period - 1;
    TIM(timer, 0x18) = 0x6868;                              /* PWM mode 1, preloaded, on all four channels */
    TIM(timer, 0x1C) = 0x6868;
    TIM(timer, 0x14) = 1;
    TIM(timer, 0x00) = 0x81;
}

static void tone(int hertz)                                 /* 0: silent */
{
    if (hertz) { TIM(TIM2, 0x2C) = 1000000 / hertz - 1; TIM(TIM2, 0x34) = 500000 / hertz; }
    else TIM(TIM2, 0x34) = 0;
}
static void beep(int hertz, int ms) { tone(hertz); wait_ms(ms); tone(0); }

int main(void)
{
    R(0x40023830) = 7;                                      /* GPIOA..C */
    R(0x40023840) = 1 | 2 | 4 | 1u << 17 | 1u << 21;        /* TIM2..4, USART2, I2C1 */
    R(0x40023844) = 1 | 1u << 8;                            /* TIM1, ADC1 */
    pin_mode(PA, 2, 2, 7); pin_mode(PA, 3, 2, 7);           /* console */
    R(USART2 + 8) = 139; R(USART2 + 12) = 0x200C;           /* 115200 */
    print("\r\nMotion panel\r\n");

    pin_mode(PB, 8, 2, 4); pin_mode(PB, 9, 2, 4);           /* I2C1 */
    GPIO(PB, 4) |= 3u << 8; pin_pull_up(PB, 8); pin_pull_up(PB, 9);
    R(I2C1 + 4) = 16; R(I2C1 + 0x1C) = 80; R(I2C1 + 0x20) = 17; R(I2C1) = 1;
    pin_mode(PA, 1, 3, 0); pin_mode(PA, 4, 3, 0);           /* pot, photocell */
    R(ADC1 + 8) = 1; R(ADC1 + 0x10) = 3u << 3 | 3u << 12;

    pin_mode(PC, 13, 1, 0); pin_mode(PA, 7, 1, 0); pin_mode(PB, 1, 1, 0); pin_mode(PB, 2, 1, 0);   /* run LED, relay, motor direction */
    pin_mode(PB, 14, 1, 0); pin_mode(PB, 15, 1, 0);         /* TM1637 */
    const int inputs[][2] = {{PA, 0}, {PB, 10}, {PC, 14}, {PB, 12}, {PB, 13}, {PB, 5}};   /* Start, Stop, Auto, the knob and its push */
    for (unsigned k = 0; k < sizeof inputs / sizeof inputs[0]; k++) { pin_mode(inputs[k][0], inputs[k][1], 0, 0); pin_pull_up(inputs[k][0], inputs[k][1]); }

    timer_pwm(TIM4, 16, 20000); TIM(TIM4, 0x20) = 1;        /* servo, PB6: 50 Hz */
    timer_pwm(TIM3, 16, 1000); TIM(TIM3, 0x20) = 0x100;     /* motor, PB0: 1 kHz */
    timer_pwm(TIM2, 16, 1000); TIM(TIM2, 0x20) = 1;         /* buzzer, PA15 */
    timer_pwm(TIM1, 16, 1000); TIM(TIM1, 0x20) = 0x111; TIM(TIM1, 0x44) = 0x8000;   /* RGB LED, PA8..10 */
    pin_mode(PB, 6, 2, 2); pin_mode(PB, 0, 2, 2); pin_mode(PA, 15, 2, 1);
    for (int k = 8; k <= 10; k++) pin_mode(PA, k, 2, 1);

    R(0xE000E014) = 4000 - 1; R(0xE000E018) = 0; R(0xE000E010) = 7;      /* SysTick: 4 kHz */
    oled_begin();
    for (int k = 0; k < 8; k++) oled_text(k, "");
    beep(1200, 60); beep(1800, 60);

    int running = 0, reverse = 0, speed = 50, fan = 0, was_push = 0, was_start = 0, turn_seen = 0;
    for (uint32_t round = 0;; round++) {
        int degrees = analog(1) * 180 / 4095, dark = 100 - analog(4) * 100 / 4095, tenths = temperature();
        int start = !pin_get(PA, 0), stop = !pin_get(PB, 10), automatic = pin_get(PC, 14), push = !pin_get(PB, 5);
        int detents = turned / 4 - turn_seen;
        turn_seen += detents;
        speed += 5 * detents;
        speed = speed < 0 ? 0 : speed > 100 ? 100 : speed;
        if (push && !was_push) { reverse = !reverse; beep(900, 30); }
        if (start && !was_start) { running = 1; beep(1500, 50); print("motor on\r\n"); }
        if (stop && running) { running = 0; beep(700, 80); print("motor off\r\n"); }
        was_push = push; was_start = start;
        fan = automatic && (tenths > 300 || (fan && tenths > 280));

        TIM(TIM4, 0x34) = 544 + degrees * 1856 / 180;       /* 0.544 .. 2.4 ms */
        TIM(TIM3, 0x3C) = running ? speed * 10 : 0;
        pin_set(PB, 1, running && !reverse); pin_set(PB, 2, running && reverse);
        pin_set(PA, 7, fan);
        pin_set(PC, 13, !(running ? 1 : round & 4));        /* steady while it runs, blinking while it waits */
        TIM(TIM1, 0x34) = fan ? dark * 10 : 0;
        TIM(TIM1, 0x38) = running ? dark * 10 : dark * 2;
        TIM(TIM1, 0x3C) = running ? 0 : dark * 10;

        char text[32], *end;
        tm_show(running ? (reverse ? -speed : speed) : 0);
        switch (round % 4) {                                /* one line at a time: the knob stays quick */
        case 0: number(word(text, "SERVO"), degrees, 5); oled_text(0, text); oled_bar(1, degrees * 100 / 180); break;
        case 1: end = number(word(text, "SPEED"), reverse ? -speed : speed, 5); *end++ = '%'; *end = 0; oled_text(2, text); oled_bar(3, speed); break;
        case 2: oled_text(5, running ? reverse ? "MOTOR BACK" : "MOTOR ON" : "MOTOR OFF"); oled_text(6, fan ? "FAN ON" : "FAN OFF"); break;
        default: end = number(word(text, "TEMP"), tenths / 10, 6); *end++ = '.'; *end++ = (char)('0' + (tenths < 0 ? -tenths : tenths) % 10); *end = 0; oled_text(7, text); break;
        }
        if (round % 40 == 0) {
            number(text, degrees, 0); print("servo "); print(text); number(text, speed, 0); print(" deg, speed "); print(text);
            number(text, tenths, 0); print(" %, temperature "); print(text); print("/10 C\r\n");
        }
        wait_ms(20);
    }
}

void Reset_Handler(void);
void Reset_Handler(void)
{
    uint32_t *from = &_sidata, *to = &_sdata;
    while (to < &_edata) *to++ = *from++;
    for (to = &_sbss; to < &_ebss;) *to++ = 0;
    main();
    for (;;) {}
}
static void Fault_Handler(void) { for (;;) {} }
__attribute__((section(".vectors"), used)) static void (*const vectors[16])(void) = {
    (void (*)(void))(uintptr_t)&_estack, Reset_Handler, Fault_Handler, Fault_Handler, Fault_Handler, Fault_Handler, Fault_Handler, 0, 0, 0, 0,
    Fault_Handler, Fault_Handler, 0, Fault_Handler, SysTick_Handler,
};
