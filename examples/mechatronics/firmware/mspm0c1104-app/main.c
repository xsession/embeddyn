/*
 * main.c - LP-MSPM0C1104 application (MSPM0 SDK DriverLib).
 *
 * Started from the Pin Configurator's bare-metal project export (board lp_mspm0c1104). This file is the
 * application: when the pinout changes, export again with the "init" scope, which rewrites only
 * pin_config.[ch], ti_msp_dl_config.[ch] and the .syscfg, not this file (see TUTORIAL in docs/tutorials).
 *
 * Pins (ti_msp_dl_config.h):  LED1 PA22 | S1 PA16 (to GND, pull-up) | UART0 TX PA17 / RX PA18 (115200 8N1)
 *                             PWM TIMA0 CCP0 PA2 | ADC0 channel 2 PA25 | I2C0 SDA PA0 / SCL PA11
 *
 * What it does: LED1 blinks (fast while S1 is held), the PWM duty on PA2 sweeps 0..100 %, and every
 * half second the console prints the tick count, S1, the duty and the ADC reading of PA25.
 */
#include "pin_config.h"
#include "ti_msp_dl_config.h"

#define TICK_MS 50u

static volatile uint32_t ticks;           /* 50 ms steps since reset: watch it in the debugger */
static uint16_t adc_last;
static uint16_t pwm_duty_permille;

static void uart_putc(char c)
{
    DL_UART_Main_transmitDataBlocking(UART_0_INST, (uint8_t) c);
}

static void uart_puts(const char *text)
{
    while (*text) {
        uart_putc(*text++);
    }
}

static void uart_putu(uint32_t value)
{
    char digits[10];
    int n = 0;
    do {
        digits[n++] = (char) ('0' + value % 10u);
        value /= 10u;
    } while (value);
    while (n) {
        uart_putc(digits[--n]);
    }
}

static bool s1_pressed(void)
{
    return DL_GPIO_readPins(GPIO_A_PORT, GPIO_A_S1_PIN) == 0;   /* to GND, pulled up */
}

/* One ADC0 conversion of channel 2 (PA25): 10 bits, 0..1023 for 0..VDDA. */
static uint16_t adc_read(void)
{
    DL_ADC12_clearInterruptStatus(ADC12_0_INST, DL_ADC12_INTERRUPT_MEM0_RESULT_LOADED);
    DL_ADC12_startConversion(ADC12_0_INST);
    for (uint32_t spin = 0; spin < 100000u; spin++) {
        if (DL_ADC12_getRawInterruptStatus(ADC12_0_INST, DL_ADC12_INTERRUPT_MEM0_RESULT_LOADED)) {
            break;
        }
    }
    uint16_t value = DL_ADC12_getMemResult(ADC12_0_INST, ADC12_0_ADCMEM_0);
    DL_ADC12_enableConversions(ADC12_0_INST);        /* single-shot mode: arm the next conversion */
    return value;
}

/* PWM duty in 1/1000 of the 1000-count TIMA0 period (24 kHz at 24 MHz). */
static void pwm_set(uint16_t permille)
{
    pwm_duty_permille = permille;
    DL_TimerA_setCaptureCompareValue(PWM_TIMA0_INST, 1000u - permille, DL_TIMER_CC_0_INDEX);
}

int main(void)
{
    pin_config_apply();                               /* SYSCFG_DL_init(): clocks, pins, peripherals */
    DL_TimerA_startCounter(PWM_TIMA0_INST);
    uart_puts("\r\nmspm0c1104-app: LED1 PA22, S1 PA16, PWM PA2, ADC PA25, I2C PA0/PA11\r\n");

    for (;;) {
        delay_cycles(CPUCLK_FREQ / 1000u * TICK_MS);
        ticks++;

        uint32_t blink = s1_pressed() ? 1u : 5u;      /* 50 ms or 250 ms per LED change */
        if (ticks % blink == 0u) {
            DL_GPIO_togglePins(GPIO_A_PORT, GPIO_A_LED1_PIN);
        }
        pwm_set((uint16_t) ((ticks * 10u) % 1001u));

        if (ticks % 10u == 0u) {
            adc_last = adc_read();
            uart_puts("tick ");
            uart_putu(ticks);
            uart_puts(s1_pressed() ? " S1=down" : " S1=up");
            uart_puts(" pwm=");
            uart_putu(pwm_duty_permille / 10u);
            uart_puts("% adc=");
            uart_putu(adc_last);
            uart_puts("\r\n");
        }
    }
}
