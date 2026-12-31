/*
 * The controller of a 4 K cryostat on an STM32L476: pumps it, cools it, holds the sample at a temperature, warms it up again.
 *
 *   PC0  ADC1_IN1  silicon diode on the shield, 10 uA, amplifier x1.9
 *   PC1  ADC1_IN2  silicon diode on the 4 K plate, the same
 *   PC2  ADC1_IN3  silicon diode on the sample, the same
 *   PC3  ADC1_IN4  vacuum gauge, 0 to 10 V through a divider to 0 to 3 V: 5 V + 1 V for each factor of ten of mbar
 *   PB4  in   switch: 1 make it cold, 0 make it warm
 *   PB5  in   fault contact of the compressor
 *   PB0  out  fore pump and turbo pump                   PB1  out  compressor of the cooler
 *   PB2  out  alarm
 *   PA0  TIM2_CH1  PWM of the sample's heater             PA1  TIM2_CH2  PWM of the heaters that warm both stages up
 *   PA2  USART2_TX log, 115200 baud
 *
 * It goes through these states:
 *   IDLE -> PUMP -> COOL -> HOLD -> WARM -> IDLE, and from each of them to FAULT.
 * The cooler starts only in a good vacuum, the heaters stop at a broken thermometer, at a lost vacuum and above 320 K.
 * A fault stays until the switch goes to 0.
 *
 * `cry_cal` (0x20000000) can be changed while it runs; `cry_tm` tells what it does. `cry_cal.speed` is 1 on a real cryostat. The simulated one
 * is `hurry` times faster than a real one, and so must its controller be.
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
#define IDR(p)       REG(0x48000000u + 0x400u * (p) + 0x10u)
#define BSRR(p)      REG(0x48000000u + 0x400u * (p) + 0x18u)
#define AFRL(p)      REG(0x48000000u + 0x400u * (p) + 0x20u)
#define ASCR(p)      REG(0x48000000u + 0x400u * (p) + 0x2Cu)
#define TIM2 0x40000000u
#define TIM_CR1   REG(TIM2 + 0x00u)
#define TIM_EGR   REG(TIM2 + 0x14u)
#define TIM_CCMR1 REG(TIM2 + 0x18u)
#define TIM_CCER  REG(TIM2 + 0x20u)
#define TIM_ARR   REG(TIM2 + 0x2Cu)
#define TIM_CCR1  REG(TIM2 + 0x34u)
#define TIM_CCR2  REG(TIM2 + 0x38u)
#define USART_CR1 REG(0x40004400u)
#define USART_BRR REG(0x4000440Cu)
#define USART_ISR REG(0x4000441Cu)
#define USART_TDR REG(0x40004428u)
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
#define PERIOD 16000u             /* of the heaters' PWM: 1 kHz, in 16000 steps */
#define LOOP 0.02f                /* s */
#define ZONES 4

enum { IDLE, PUMP, COOL, HOLD, WARM, FAULT };
enum { FINE, SENSOR_FAULT, VACUUM_FAULT, COMPRESSOR_FAULT, TOO_SLOW, TOO_HOT };

struct zone { float upto, p, i; };                           /* K, W/K, W/(K s) */

struct cal {
    uint32_t magic;               /* +0x00 'CRYO' */
    float target;                 /* +0x04 K of the sample */
    float speed;                  /* +0x08 how much faster than a real cryostat */
    float heater;                 /* +0x0C W of the sample's heater at full power */
    float ramp;                   /* +0x10 K/min, 0: at once */
    float good;                   /* +0x14 mbar: the cooler may start */
    float lost;                   /* +0x18 mbar: too much gas while it is cold */
    float slowest;                /* +0x1C h that pumping, and that cooling, may take */
    struct zone zone[ZONES];      /* +0x20 the sample's heat capacity grows a thousandfold from 4 K to 100 K, so one setting cannot do */
};

__attribute__((section(".cal"), used))
volatile struct cal cry_cal = {
    0x4352594Fu, 10.0f, 300.0f, 10.0f, 0.0f, 1e-3f, 3e-3f, 24.0f,
    {{12.0f, 0.03f, 0.0015f}, {25.0f, 0.06f, 0.0012f}, {50.0f, 0.12f, 0.0008f}, {400.0f, 0.2f, 0.0004f}},
};

struct telemetry {
    uint32_t loops;               /* +0x00 */
    uint32_t state;               /* +0x04 */
    uint32_t fault;               /* +0x08 */
    float shield, plate, sample;  /* +0x0C +0x10 +0x14 K */
    float pressure;               /* +0x18 mbar */
    float setpoint;               /* +0x1C K */
    float heater;                 /* +0x20 W */
    float hours;                  /* +0x24 in this state */
};

__attribute__((section(".telemetry"), used))
volatile struct telemetry cry_tm;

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

/* The usual curve of a silicon diode at 10 uA. A bought one comes with its own: put it here. */
static const float curve[][2] = {
    {1.4f, 1.644f}, {4.2f, 1.578f}, {10.0f, 1.420f}, {20.0f, 1.214f}, {30.0f, 1.107f}, {50.0f, 1.071f},
    {77.35f, 1.020f}, {100.0f, 0.9755f}, {150.0f, 0.868f}, {200.0f, 0.756f}, {250.0f, 0.640f}, {300.0f, 0.519f}, {330.0f, 0.446f},
};
#define POINTS (sizeof curve / sizeof curve[0])

/* K, or 0 if the wire is broken (full scale) or shorted. */
static float kelvin(uint32_t raw)
{
    float v = (float)raw * (3.3f / 4095.0f / 1.9f);
    if (v > 1.70f || v < 0.30f) {
        return 0.0f;
    }
    for (uint32_t k = 1; k < POINTS; k++) {
        if (v >= curve[k][1]) {
            float part = (curve[k - 1][1] - v) / (curve[k - 1][1] - curve[k][1]);
            return curve[k - 1][0] + clamp(part, 0.0f, 1.0f) * (curve[k][0] - curve[k - 1][0]);
        }
    }
    return 330.0f;
}

/* 10 to the power of x, to about 1e-3. */
static float power10(float x)
{
    float e = x * 3.3219281f;
    int32_t whole = (int32_t)(e < 0.0f ? e - 1.0f : e);
    float f = (e - (float)whole) * 0.69314718f;
    union { uint32_t u; float f; } two = {(uint32_t)(clamp((float)whole, -120.0f, 120.0f) + 127.0f) << 23};
    return two.f * (1.0f + f * (1.0f + f * (0.5f + f * (1.0f / 6.0f + f / 24.0f))));
}

/* -- the log ------------------------------------------------------------------------------------------------------------ */
static char line[160];
static uint32_t length, sent;

static void put(const char *text)
{
    while (*text && length < sizeof line) line[length++] = *text++;
}

static void number(float v, uint32_t places)
{
    char digits[12];
    uint32_t n = 0, scale = places == 2u ? 100u : places == 1u ? 10u : 1u;
    uint32_t whole = (uint32_t)(clamp(v, 0.0f, 4e6f) * (float)scale + 0.5f);
    do {
        if (places && n == places) digits[n++] = '.';
        digits[n++] = (char)('0' + whole % 10u);
        whole /= 10u;
    } while (whole || n < places + 2u - (places ? 0u : 1u));
    while (n && length < sizeof line) line[length++] = digits[--n];
}

static void report(void)
{
    static const char *const states[] = {"IDLE ", "PUMP ", "COOL ", "HOLD ", "WARM ", "FAULT"};
    static const char *const faults[] = {"", " thermometer broken", " vacuum lost", " compressor stopped", " takes too long", " too hot"};
    if (sent < length) {
        return;                                              /* the last one is not out yet */
    }
    length = sent = 0;
    put(states[cry_tm.state]);
    put(faults[cry_tm.fault]);
    put("  shield "); number(cry_tm.shield, 1);
    put(" K  plate "); number(cry_tm.plate, 2);
    put(" K  sample "); number(cry_tm.sample, 2);
    put(" K  heater "); number(cry_tm.heater * 1000.0f, 0);
    put(" mW  vacuum ");
    int32_t e = 0;
    float p = cry_tm.pressure;
    if (p < 1.2e-5f) {
        put("below 1e-5");                                   /* where the gauge ends */
    } else {
        while (p < 0.995f && e > -12) { p *= 10.0f; e--; }
        number(p, 1);
        if (e) { put("e-"); number((float)-e, 0); }
    }
    put(" mbar\r\n");
}

static void send(void)
{
    if (sent < length && (USART_ISR & (1u << 7))) USART_TDR = (uint8_t)line[sent++];
}

/* -- control -------------------------------------------------------------------------------------------------------------- */
static float total;                                          /* the integral, W */

static void enter(uint32_t state)
{
    cry_tm.state = state;
    cry_tm.hours = 0.0f;
    total = 0.0f;
    cry_tm.setpoint = cry_tm.sample;
}

static void fail(uint32_t why)
{
    if (cry_tm.state != FAULT) {
        enter(FAULT);
        cry_tm.fault = why;
    }
}

static float hold(float dt)
{
    float target = clamp(cry_cal.target, 0.0f, 300.0f);
    float most = cry_cal.ramp > 0.0f ? cry_cal.ramp / 60.0f * dt : 1000.0f;
    cry_tm.setpoint += clamp(target - cry_tm.setpoint, -most, most);
    uint32_t k = 0;
    while (k < ZONES - 1u && cry_tm.setpoint > cry_cal.zone[k].upto) k++;
    float error = cry_tm.setpoint - cry_tm.sample;
    float wish = cry_cal.zone[k].p * error + total;
    float watts = clamp(wish, 0.0f, cry_cal.heater);
    if (watts == wish || (wish - watts) * error < 0.0f) {     /* no winding up at the limits */
        total = clamp(total + cry_cal.zone[k].i * error * dt, 0.0f, cry_cal.heater);
    }
    return watts;
}

static void measure(void)
{
    static float level[4];
    static uint32_t known;
    for (uint32_t k = 0; k < 4u; k++) {
        float raw = (float)adc_read(k + 1u);
        level[k] = known ? level[k] + 0.25f * (raw - level[k]) : raw;
    }
    known = 1;
    cry_tm.shield = kelvin((uint32_t)(level[0] + 0.5f));
    cry_tm.plate = kelvin((uint32_t)(level[1] + 0.5f));
    /* between two steps of the ADC the average knows more than one reading */
    float low = kelvin((uint32_t)level[2]), high = kelvin((uint32_t)level[2] + 1u), part = level[2] - (float)(uint32_t)level[2];
    cry_tm.sample = low > 0.0f && high > 0.0f ? low + part * (high - low) : 0.0f;
    cry_tm.pressure = power10(level[3] * (3.3f / 4095.0f / 0.3f) - 5.0f);
}

static void control(void)
{
    static uint32_t steady, wrong;
    float dt = LOOP * cry_cal.speed;                         /* s of the cryostat */
    uint32_t run = (IDR(1) >> 4) & 1u;
    measure();
    cry_tm.hours += dt / 3600.0f;
    float warmest = cry_tm.shield > cry_tm.plate ? cry_tm.shield : cry_tm.plate;
    float coldest = cry_tm.plate < cry_tm.sample ? cry_tm.plate : cry_tm.sample;
    float watts = 0.0f, warming = 0.0f;

    uint32_t cooling = cry_tm.state == COOL || cry_tm.state == HOLD, why = FINE;
    if (cry_tm.shield <= 0.0f || cry_tm.plate <= 0.0f || cry_tm.sample <= 0.0f) why = SENSOR_FAULT;
    else if (warmest > 320.0f || cry_tm.sample > 320.0f) why = TOO_HOT;
    else if (cooling && ((IDR(1) >> 5) & 1u)) why = COMPRESSOR_FAULT;
    else if (cooling && cry_tm.pressure > cry_cal.lost) why = VACUUM_FAULT;
    else if ((cry_tm.state == PUMP || cry_tm.state == COOL) && cry_tm.hours > cry_cal.slowest) why = TOO_SLOW;
    wrong = why ? wrong + 1u : 0u;
    if (wrong > 15u) fail(why);                              /* 0.3 s: one bad reading is no fault, but the heaters wait */

    switch (cry_tm.state) {
    case IDLE:
        if (run) enter(PUMP);
        break;
    case PUMP:
        steady = cry_tm.pressure < cry_cal.good ? steady + 1u : 0u;
        if (!run) enter(IDLE);
        else if (steady > 25u) enter(COOL);
        break;
    case COOL:
        if (!run) enter(WARM);
        else if (cry_tm.plate < 6.0f && cry_tm.sample < (cry_cal.target > 6.0f ? cry_cal.target : 6.0f)) enter(HOLD);
        break;
    case HOLD:
        watts = hold(dt);
        if (!run) enter(WARM);
        break;
    case WARM:                                               /* it takes about as much heat as the cooler took away */
        warming = clamp((292.0f - warmest) * 0.1f, 0.0f, 1.0f);
        watts = cry_cal.heater * clamp((292.0f - cry_tm.sample) * 0.1f, 0.0f, 1.0f);
        if (run) enter(PUMP);
        else if (coldest > 285.0f && cry_tm.shield > 285.0f) enter(IDLE);
        break;
    default:
        if (!run && cry_tm.shield > 0.0f && cry_tm.plate > 0.0f && cry_tm.sample > 0.0f) {
            cry_tm.fault = FINE;
            enter(coldest < 285.0f ? WARM : IDLE);
        }
    }
    if (why || cry_tm.state == FAULT || cry_tm.state == IDLE) watts = warming = 0.0f;
    cry_tm.heater = watts;
    TIM_CCR1 = (uint32_t)(watts / cry_cal.heater * (float)PERIOD + 0.5f);
    TIM_CCR2 = (uint32_t)(warming * (float)PERIOD + 0.5f);
    /* While it is cold the pumps go on in every state: what the cold walls caught comes off when they get warm. */
    uint32_t pumps = cry_tm.state != IDLE, cooler = cry_tm.state == COOL || cry_tm.state == HOLD;
    BSRR(1) = pumps ? 1u << 0 : 1u << 16;
    BSRR(1) = cooler ? 1u << 1 : 1u << 17;
    BSRR(1) = cry_tm.state == FAULT ? 1u << 2 : 1u << 18;
    cry_tm.loops++;
}

int main(void)
{
    RCC_CR |= 1u << 8;                                       /* HSI, 16 MHz */
    while ((RCC_CR & (1u << 10)) == 0) { }
    RCC_CFGR = (RCC_CFGR & ~3u) | 1u;
    while (((RCC_CFGR >> 2) & 3u) != 1u) { }
    RCC_AHB2ENR |= 7u | (1u << 13);                          /* GPIOA to C, ADC */
    RCC_APB1ENR1 |= 1u | (1u << 17);                         /* TIM2, USART2 */
    RCC_CCIPR = (RCC_CCIPR | (3u << 28)) & ~(3u << 2);

    MODER(0) = (MODER(0) & ~0x3Fu) | 0x2Au;                  /* PA0 to PA2: alternate functions */
    AFRL(0) = (AFRL(0) & ~0xFFFu) | 0x711u;
    MODER(1) = (MODER(1) & ~0xF3Fu) | 0x15u;                 /* PB0 to PB2 out, PB4 and PB5 in */
    PUPDR(1) = (PUPDR(1) & ~0xF00u) | 0xA00u;                /* a switch that is not connected is off */
    MODER(2) |= 0xFFu;
    ASCR(2) |= 0xFu;

    ADC_CCR = 1u << 16;
    ADC_CR &= ~(1u << 29);
    ADC_CR |= 1u << 28;
    for (volatile uint32_t i = 0; i < 400u; i++) { }
    ADC_CR |= 1u << 31;
    while (ADC_CR & (1u << 31)) { }
    ADC_SMPR = (5u << 3) | (5u << 6) | (5u << 9) | (5u << 12);
    ADC_ISR = 1u;
    ADC_CR |= 1u;
    while ((ADC_ISR & 1u) == 0) { }

    TIM_ARR = PERIOD - 1u;
    TIM_CCR1 = 0u;
    TIM_CCR2 = 0u;
    TIM_CCMR1 = (6u << 4) | (1u << 3) | (6u << 12) | (1u << 11);
    TIM_CCER = 1u | (1u << 4);
    TIM_EGR = 1u;
    TIM_CR1 = 1u | (1u << 7);
    USART_BRR = CLOCK / 115200u;
    USART_CR1 = 1u | (1u << 3);

    SYST_RVR = CLOCK / 1000u - 1u;
    SYST_CVR = 0u;
    SYST_CSR = 7u;
    uint32_t next = 20u, spoken = 0u, before = IDLE;
    for (;;) {
        __asm volatile ("wfi");
        send();
        if ((int32_t)(ticks - next) >= 0) {
            next += 20u;
            control();
            if (++spoken >= 50u || cry_tm.state != before) { /* once a second, and at every change */
                spoken = 0u;
                before = cry_tm.state;
                report();
            }
        }
    }
}
