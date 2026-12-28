/*
 * The fan controller of a laptop (embedded controller) on an STM32L476.
 *
 *   PC0  ADC1_IN1  thermistor beside the CPU, 10 kohm to ground with a 10 kohm pull-up
 *   PC1  ADC1_IN2  thermistor beside the GPU
 *   PA0  TIM2_CH1  PWM of the left fan, 25 kHz          PA1  TIM2_CH2  of the right fan
 *   PA6  TIM3_CH1  tacho of the left fan, 2 pulses/turn PB6  TIM4_CH1  of the right fan (external clock mode)
 *
 * SysTick wakes the chip every 10 ms. Every 0.5 s it reads the tachos and corrects each fan's duty until the fan has the
 * speed that it is told. Two ways to choose that speed:
 *   mode 0  a table of steps with hysteresis, the hotter processor decides, both fans alike (drawn through two published measurements of a Y530, not Lenovo's own)
 *   mode 1  quiet: the slowest speed that holds the processors at their targets, changed slowly, and the two fans a little
 *           apart, so that their tones do not beat
 * At `critical` degC both fans go to full speed in every mode; the quiet one then slows down again as slowly as ever.
 *
 * `ec_cal` (0x20000000) can be changed while it runs; `ec_tm` tells what it does.
 */
#include <stdint.h>

#define REG(a) (*(volatile uint32_t *)(a))
#define RCC_CR       REG(0x40021000u)
#define RCC_CFGR     REG(0x40021008u)
#define RCC_AHB2ENR  REG(0x4002104Cu)
#define RCC_APB1ENR1 REG(0x40021058u)
#define RCC_CCIPR    REG(0x40021088u)
#define MODER(p)     REG(0x48000000u + 0x400u * (p) + 0x00u)
#define PUPDR(p)     REG(0x48000000u + 0x400u * (p) + 0x0Cu)
#define AFRL(p)      REG(0x48000000u + 0x400u * (p) + 0x20u)
#define ASCR(p)      REG(0x48000000u + 0x400u * (p) + 0x2Cu)
#define TIM2 0x40000000u
#define TIM3 0x40000400u
#define TIM4 0x40000800u
#define CR1(t)   REG((t) + 0x00u)
#define SMCR(t)  REG((t) + 0x08u)
#define EGR(t)   REG((t) + 0x14u)
#define CCMR1(t) REG((t) + 0x18u)
#define CCER(t)  REG((t) + 0x20u)
#define CNT(t)   REG((t) + 0x24u)
#define ARR(t)   REG((t) + 0x2Cu)
#define CCR1(t)  REG((t) + 0x34u)
#define CCR2(t)  REG((t) + 0x38u)
#define ADC 0x50040000u
#define ADC_ISR  REG(ADC + 0x00u)
#define ADC_CR   REG(ADC + 0x08u)
#define ADC_SMPR REG(ADC + 0x14u)
#define ADC_SQR1 REG(ADC + 0x30u)
#define ADC_DR   REG(ADC + 0x40u)
#define ADC_CCR  REG(ADC + 0x308u)
#define SYST_CSR REG(0xE000E010u)
#define SYST_RVR REG(0xE000E014u)
#define SYST_CVR REG(0xE000E018u)

#define CLOCK 16000000u
#define PERIOD (CLOCK / 25000u)
#define LOOP 0.5f                 /* s */
#define STEPS 6

struct cal {
    uint32_t magic;               /* +0x00 'ECFN' */
    uint32_t mode;                /* +0x04 0 table, 1 quiet */
    float cpu_target;             /* +0x08 degC at the thermistor, quiet */
    float gpu_target;             /* +0x0C */
    float kp;                     /* +0x10 rpm per K */
    float ki;                     /* +0x14 rpm per K and s */
    float slowest;                /* +0x18 rpm: a fan does not turn steadily below */
    float fastest;                /* +0x1C */
    float apart;                  /* +0x20 rpm between the two fans, quiet */
    float slew;                   /* +0x24 rpm/s, quiet */
    float critical;               /* +0x28 degC */
    float table[STEPS][2];        /* +0x2C degC, rpm: table */
    float hysteresis;             /* +0x5C K */
    float calm;                   /* +0x60 s: the quiet mode looks at temperatures averaged over about this time */
};

__attribute__((section(".cal"), used))
volatile struct cal ec_cal = {
    0x4543464Eu, 1u, 90.0f, 80.0f, 150.0f, 0.5f, 1200.0f, 3450.0f, 150.0f, 150.0f, 97.0f,
    {{45.0f, 1400.0f}, {55.0f, 1600.0f}, {65.0f, 1850.0f}, {73.0f, 2200.0f}, {82.0f, 2800.0f}, {88.0f, 3450.0f}}, 5.0f, 5.0f,
};

struct telemetry {
    uint32_t loops;               /* +0x00 */
    float cpu, gpu;               /* +0x04 +0x08 degC */
    float told[2];                /* +0x0C +0x10 rpm */
    float rpm[2];                 /* +0x14 +0x18 */
    float duty[2];                /* +0x1C +0x20 */
    float demand;                 /* +0x24 rpm */
    uint32_t step;                /* +0x28 of the table */
    uint32_t stalled;             /* +0x2C bit 0 left, bit 1 right */
};

__attribute__((section(".telemetry"), used))
volatile struct telemetry ec_tm;

static volatile uint32_t ticks;

void SysTick_Handler(void)
{
    ticks++;
}

static float clamp(float v, float low, float high)
{
    return v < low ? low : v > high ? high : v;
}

static uint32_t adc_read(uint32_t channel)
{
    while (ADC_CR & (1u << 2)) { }
    ADC_SQR1 = channel << 6;
    ADC_ISR = (1u << 2) | (1u << 3);
    ADC_CR |= 1u << 2;
    while ((ADC_ISR & (1u << 2)) == 0) { }
    return ADC_DR & 0xFFFu;
}

/* Natural logarithm to about 1e-5: exponent and mantissa, then a series of (m - 1) / (m + 1). */
static float ln(float v)
{
    union { float f; uint32_t u; } bits = {v};
    int32_t exponent = (int32_t)(bits.u >> 23) - 127;
    bits.u = (bits.u & 0x007FFFFFu) | 0x3F800000u;
    float s = (bits.f - 1.0f) / (bits.f + 1.0f), q = s * s;
    return (float)exponent * 0.69314718f + 2.0f * s * (1.0f + q * (1.0f / 3.0f + q * (0.2f + q * (1.0f / 7.0f + q / 9.0f))));
}

/* A broken wire reads full scale and a short reads 0: both count as hot, so the fans run. */
static float celsius(uint32_t raw)
{
    if (raw < 20u || raw > 4080u) {
        return 125.0f;
    }
    float r = (float)raw / (4095.0f - (float)raw);          /* thermistor / pull-up, both 10 kohm at 25 degC */
    return 1.0f / (1.0f / 298.15f + ln(r) / 3435.0f) - 273.15f;
}

static float from_table(float hot)
{
    uint32_t k = ec_tm.step;
    while (k < STEPS && hot >= ec_cal.table[k][0]) k++;
    while (k > 0 && hot < ec_cal.table[k - 1][0] - ec_cal.hysteresis) k--;
    ec_tm.step = k;
    return k ? ec_cal.table[k - 1][1] : 0.0f;
}

static float quiet(float error, uint32_t emergency)
{
    static float calm, before;
    static uint32_t running, known;
    if (!known) {
        calm = before = error;
        known = 1;
    }
    calm += clamp(LOOP / ec_cal.calm, 0.0f, 1.0f) * (error - calm);
    float most = ec_cal.slew * LOOP;
    float change = clamp(ec_cal.kp * (calm - before) + ec_cal.ki * calm * LOOP, -most, most);
    before = calm;
    float d = clamp(ec_tm.demand + change, 0.0f, ec_cal.fastest);
    /* On at the slowest speed, off again only when well below the targets: no starting and stopping. */
    if (!running && calm > -12.0f) {
        running = 1;
        d = ec_cal.slowest;
    }
    if (d < ec_cal.slowest) {
        d = ec_cal.slowest;
        if (calm < -35.0f) {
            running = 0;
        }
    }
    if (emergency) {
        running = 1;
        d = ec_cal.fastest;
    }
    ec_tm.demand = d;
    return running ? d : 0.0f;
}

static void fan(int k, uint32_t timer, volatile uint32_t *level)
{
    static uint16_t last[2];
    static float integral[2];
    static uint32_t slow[2];
    uint16_t now = (uint16_t)CNT(timer);
    ec_tm.rpm[k] = (float)(uint16_t)(now - last[k]) * (60.0f / 2.0f / LOOP);
    last[k] = now;
    float told = ec_tm.told[k];
    float duty = 0.0f;
    if (told > 0.0f) {
        float error = told - ec_tm.rpm[k];
        float base = told / 5000.0f;                         /* about what it needs; the integral finds the rest */
        integral[k] = clamp(integral[k] + error * 4.0e-5f, -0.6f, 0.6f);
        duty = clamp(base + integral[k] + error * 2.0e-5f, 0.12f, 1.0f);
        slow[k] = ec_tm.rpm[k] < 300.0f ? slow[k] + 1u : 0u;
    } else {
        integral[k] = 0.0f;
        slow[k] = 0u;
    }
    if (slow[k] > 6u) {
        ec_tm.stalled |= 1u << k;
        duty = 1.0f;
    } else {
        ec_tm.stalled &= ~(1u << k);
    }
    ec_tm.duty[k] = duty;
    *level = (uint32_t)(duty * (float)PERIOD + 0.5f);
}

static void control(void)
{
    ec_tm.cpu = celsius(adc_read(1));
    ec_tm.gpu = celsius(adc_read(2));
    float hot = ec_tm.cpu > ec_tm.gpu ? ec_tm.cpu : ec_tm.gpu;
    float over_cpu = ec_tm.cpu - ec_cal.cpu_target, over_gpu = ec_tm.gpu - ec_cal.gpu_target;
    float half = 0.0f, speed;
    uint32_t emergency = hot >= ec_cal.critical || ec_tm.stalled;
    if (ec_cal.mode == 1u) {
        speed = quiet(over_cpu > over_gpu ? over_cpu : over_gpu, emergency);
        half = 0.5f * ec_cal.apart;
    } else {
        speed = emergency ? ec_cal.fastest : from_table(hot);
        ec_tm.demand = speed;
    }
    if (speed > 0.0f) {
        speed = clamp(speed, ec_cal.slowest + half, ec_cal.fastest - half);
    }
    ec_tm.told[0] = speed > 0.0f ? speed + half : 0.0f;
    ec_tm.told[1] = speed > 0.0f ? speed - half : 0.0f;
    fan(0, TIM3, &CCR1(TIM2));
    fan(1, TIM4, &CCR2(TIM2));
    ec_tm.loops++;
}

/* Counts the rising edges of the timer's channel 1. */
static void counter(uint32_t timer)
{
    ARR(timer) = 0xFFFFu;
    CCMR1(timer) = 1u | (0xFu << 4);                          /* TI1, longest filter */
    SMCR(timer) = (5u << 4) | 7u;                            /* TI1FP1, external clock mode 1 */
    CR1(timer) = 1u;
}

int main(void)
{
    RCC_CR |= 1u << 8;                                       /* HSI, 16 MHz */
    while ((RCC_CR & (1u << 10)) == 0) { }
    RCC_CFGR = (RCC_CFGR & ~3u) | 1u;
    while (((RCC_CFGR >> 2) & 3u) != 1u) { }
    RCC_AHB2ENR |= 7u | (1u << 13);                          /* GPIOA to C, ADC */
    RCC_APB1ENR1 |= 7u;                                      /* TIM2 to TIM4 */
    RCC_CCIPR |= 3u << 28;

    MODER(0) = (MODER(0) & ~(0xFu | (3u << 12))) | 0xAu | (2u << 12);
    AFRL(0) = (AFRL(0) & ~(0xFFu | (0xFu << 24))) | 0x11u | (2u << 24);
    PUPDR(0) |= 1u << 12;                                    /* a tacho is an open collector */
    MODER(1) = (MODER(1) & ~(3u << 12)) | (2u << 12);
    AFRL(1) = (AFRL(1) & ~(0xFu << 24)) | (2u << 24);
    PUPDR(1) |= 1u << 12;
    MODER(2) |= 0xFu;
    ASCR(2) |= 3u;

    ADC_CCR = 1u << 16;
    ADC_CR &= ~(1u << 29);
    ADC_CR |= 1u << 28;
    for (volatile uint32_t i = 0; i < 400u; i++) { }
    ADC_CR |= 1u << 31;
    while (ADC_CR & (1u << 31)) { }
    ADC_SMPR = (5u << 3) | (5u << 6);
    ADC_ISR = 1u;
    ADC_CR |= 1u;
    while ((ADC_ISR & 1u) == 0) { }

    ARR(TIM2) = PERIOD - 1u;
    CCR1(TIM2) = 0u;
    CCR2(TIM2) = 0u;
    CCMR1(TIM2) = (6u << 4) | (1u << 3) | (6u << 12) | (1u << 11);
    CCER(TIM2) = 1u | (1u << 4);
    EGR(TIM2) = 1u;
    CR1(TIM2) = 1u | (1u << 7);
    counter(TIM3);
    counter(TIM4);

    SYST_RVR = CLOCK / 100u - 1u;
    SYST_CVR = 0u;
    SYST_CSR = 7u;
    uint32_t next = 50u;
    for (;;) {
        __asm volatile ("wfi");
        if ((int32_t)(ticks - next) >= 0) {
            next += 50u;
            control();
        }
    }
}
