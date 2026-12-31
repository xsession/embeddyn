/*
 * Gantry controller of a dual-head SPECT camera, bare metal on an STM32L476
 * (embeddyn example examples/mechatronics/projects/spect-scanner).
 *
 * It turns the two heads round the patient, tells the detectors when to count,
 * and measures the centre of rotation with a point source.
 *
 *   PA6/PA7   TIM3 CH1/2 <- encoder on the drive motor, 655360 counts a turn of the gantry
 *   PC0, PC1  ADC1 IN1/2 <- radius of head A and B: 5 V/m, 0 V at the axis
 *   PC4       GPIO in    <- home switch: 1 on the positive side of angle 0
 *   PC5       GPIO in    <- emergency stop chain: 1 = closed
 *   PB0       GPIO out   -> detector gate: 1 = count
 *   PB1       GPIO out   -> brake: 1 = released
 *   PA5       GPIO out   -> fault LED
 *   PA2/PA3   USART2     -> 115200 8N1 console; 'S' start, 'X' stop, '?' status
 *
 * The torque set-point goes to the drive amplifier and the numbers from the
 * detectors come in by registers at fixed addresses (struct link, struct
 * detector), as the messages of a drive and a detector link would.
 *
 * TIM2 runs the control loop at 1 kHz:
 *   counts -> angle, filtered speed -> trapezoid profile -> P position,
 *   PI speed, inertia feed-forward -> torque
 *
 * Step and shoot: turn, settle, open the gate for dwell_ms, close it, wait for
 * the detectors to have the view, next. Continuous: one slow turn with the
 * gate open; the view number changes at equal angles.
 *
 * Centre of rotation: a point at (y, z) is seen by a head at
 *   m(a) = y cos a + z sin a + c
 * c is where the axis falls on the detector. Least squares over the views of a
 * calibration scan gives y, z, c for each head.
 */
#include <stdint.h>

#define REG(addr) (*(volatile uint32_t *)(addr))
#define RCC_BASE      0x40021000u
#define RCC_CR        REG(RCC_BASE + 0x00u)
#define RCC_CFGR      REG(RCC_BASE + 0x08u)
#define RCC_PLLCFGR   REG(RCC_BASE + 0x0Cu)
#define RCC_AHB2ENR   REG(RCC_BASE + 0x4Cu)
#define RCC_APB1ENR1  REG(RCC_BASE + 0x58u)
#define RCC_CCIPR     REG(RCC_BASE + 0x88u)
#define FLASH_ACR     REG(0x40022000u)
#define GPIOA_BASE    0x48000000u
#define GPIOB_BASE    0x48000400u
#define GPIOC_BASE    0x48000800u
#define GPIO_MODER(b) REG((b) + 0x00u)
#define GPIO_IDR(b)   REG((b) + 0x10u)
#define GPIO_BSRR(b)  REG((b) + 0x18u)
#define GPIO_AFRL(b)  REG((b) + 0x20u)
#define GPIO_ASCR(b)  REG((b) + 0x2Cu)
#define TIM2_BASE     0x40000000u
#define TIM3_BASE     0x40000400u
#define TIM_CR1(b)    REG((b) + 0x00u)
#define TIM_SMCR(b)   REG((b) + 0x08u)
#define TIM_DIER(b)   REG((b) + 0x0Cu)
#define TIM_SR(b)     REG((b) + 0x10u)
#define TIM_EGR(b)    REG((b) + 0x14u)
#define TIM_CCMR1(b)  REG((b) + 0x18u)
#define TIM_CNT(b)    REG((b) + 0x24u)
#define TIM_PSC(b)    REG((b) + 0x28u)
#define TIM_ARR(b)    REG((b) + 0x2Cu)
#define ADC1_BASE     0x50040000u
#define ADC1_ISR      REG(ADC1_BASE + 0x00u)
#define ADC1_CR       REG(ADC1_BASE + 0x08u)
#define ADC1_SMPR1    REG(ADC1_BASE + 0x14u)
#define ADC1_SQR1     REG(ADC1_BASE + 0x30u)
#define ADC1_DR       REG(ADC1_BASE + 0x40u)
#define ADC_CCR       REG(ADC1_BASE + 0x308u)
#define USART2_BASE   0x40004400u
#define USART2_CR1    REG(USART2_BASE + 0x00u)
#define USART2_BRR    REG(USART2_BASE + 0x0Cu)
#define USART2_ISR    REG(USART2_BASE + 0x1Cu)
#define USART2_RDR    REG(USART2_BASE + 0x24u)
#define USART2_TDR    REG(USART2_BASE + 0x28u)
#define NVIC_ISER0    REG(0xE000E100u)
#define SCB_VTOR      REG(0xE000ED08u)
#define TIM2_IRQ      28u

#define DT            0.001f
#define PI            3.14159265f
#define MAX_VIEWS     128u

enum { IDLE, HOMING, MOVE, SETTLE, ACQUIRE, WAIT_DETECTOR, DONE, FAULT };
enum { FAULT_NONE, FAULT_ESTOP, FAULT_FOLLOWING, FAULT_HOMING, FAULT_DETECTOR, FAULT_CALIBRATION };
enum { DO_CALIBRATE = 1, DO_SCAN = 2, DO_CONTINUOUS = 4, DO_WAIT = 8 };     /* DO_WAIT: a scan begins only with an order */

/* Parameters: at 0x20000000, written by the project (its service settings). */
struct settings {
    uint32_t magic;          /* +0x00 0x59525447 "GTRY" */
    float counts_per_rad;    /* +0x04 */
    float centre_a;          /* +0x08 stored centre of rotation, mm */
    float centre_b;          /* +0x0C */
    uint32_t sequence;       /* +0x10 bits DO_... */
    uint32_t views;          /* +0x14 stops in a scan */
    float start_angle;       /* +0x18 rad */
    float arc;               /* +0x1C rad, the way of a scan */
    float v_move;            /* +0x20 rad/s between stops */
    float v_scan;            /* +0x24 rad/s in continuous motion */
    float a_max;             /* +0x28 rad/s2 */
    uint32_t dwell_ms;       /* +0x2C gate open at a stop */
    uint32_t settle_ms;      /* +0x30 */
    float kp;                /* +0x34 1/s */
    float kv;                /* +0x38 N m s/rad */
    float ki;                /* +0x3C N m/rad */
    float inertia;           /* +0x40 kg m2 */
    float torque_max;        /* +0x44 N m */
    float v_home;            /* +0x48 rad/s */
    float follow_limit;      /* +0x4C rad */
    float metre_per_volt;    /* +0x50 */
    uint32_t start_delay_ms; /* +0x54 for the heads to come near the patient */
};
__attribute__((section(".cal"), used)) volatile struct settings set = {
    0x59525447u, 104303.783f, 0.0f, 0.0f, DO_SCAN, 60u, 0.0f, PI, 0.5236f, 0.30f, 2.0f, 40u, 40u,
    12.0f, 4000.0f, 150000.0f, 45.0f, 900.0f, 0.15f, 0.035f, 0.2f, 0u,
};

/* What the controller says about itself: at 0x20000100. */
struct link {
    uint32_t ticks;          /* +0x00 */
    uint32_t state;          /* +0x04 */
    uint32_t scan;           /* +0x08 1 = first scan */
    uint32_t view;           /* +0x0C */
    uint32_t gate;           /* +0x10 */
    float angle;             /* +0x14 rad */
    float speed;             /* +0x18 rad/s */
    float torque;            /* +0x1C N m set-point */
    float radius_a;          /* +0x20 m */
    float radius_b;          /* +0x24 m */
    float centre_a;          /* +0x28 mm, the one in use */
    float centre_b;          /* +0x2C mm */
    uint32_t fault;          /* +0x30 */
    float target;            /* +0x34 rad */
    float fit_a;             /* +0x38 mm, rms of the calibration's fit */
    float fit_b;             /* +0x3C mm */
};
__attribute__((section(".telemetry"), used)) volatile struct link tm;

/* From the detectors: at 0x20000180. */
struct detector {
    uint32_t views;          /* +0x00 views it has counted in this scan */
    float middle_a;          /* +0x04 mm, middle of the counts */
    float middle_b;          /* +0x08 mm */
    uint32_t order;          /* +0x0C with DO_WAIT, from the scanner's coordinator: a new number is a new scan */
};
__attribute__((section(".detector"), used)) volatile struct detector det;

static int32_t counts;                   /* since power-up */
static uint16_t last_count;
static float zero;                       /* counts at angle 0 */
static float speed_filter, integral, ref, ref_speed, goal;
static uint32_t timer, homed, home_phase, calibrating, orders;
static float cos_v[MAX_VIEWS], sin_v[MAX_VIEWS], seen[2][MAX_VIEWS];

static float absf(float v) { return v < 0 ? -v : v; }
static float clampf(float v, float limit) { return v > limit ? limit : v < -limit ? -limit : v; }
static float rootf(float v)
{
    float r;
    __asm volatile ("vsqrt.f32 %0, %1" : "=t"(r) : "t"(v));
    return r;
}

/* sine to 1e-6 by a series, after bringing the angle to -pi/2 .. pi/2 */
static float sine(float x)
{
    while (x > PI) {
        x -= 2.0f * PI;
    }
    while (x < -PI) {
        x += 2.0f * PI;
    }
    if (x > PI / 2) {
        x = PI - x;
    } else if (x < -PI / 2) {
        x = -PI - x;
    }
    float s = x * x;
    return x * (1.0f + s * (-1.6666667e-1f + s * (8.3333333e-3f + s * (-1.9841270e-4f + s * (2.7557319e-6f - s * 2.5052108e-8f)))));
}

/* -- console: a buffer that the loop sends from, so that text never holds the control up -- */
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
static void text(const char *s) { while (*s) { put(*s++); } }
static void number(int32_t value)
{
    char digits[12];
    int n = 0;
    uint32_t left = value < 0 ? (uint32_t)(-value) : (uint32_t)value;
    if (value < 0) {
        put('-');
    }
    do {
        digits[n++] = (char)('0' + left % 10u);
        left /= 10u;
    } while (left);
    while (n) {
        put(digits[--n]);
    }
}
static void hundredths(float v)
{
    int32_t h = (int32_t)(absf(v) * 100.0f + 0.5f);
    if (v < 0 && h) {
        put('-');
    }
    number(h / 100);
    put('.');
    put((char)('0' + h / 10 % 10));
    put((char)('0' + h % 10));
}

static uint32_t adc_read(uint32_t channel)
{
    while (ADC1_CR & (1u << 2)) {
    }
    ADC1_SQR1 = channel << 6;
    ADC1_ISR = (1u << 2) | (1u << 3);
    ADC1_CR |= (1u << 2);
    while ((ADC1_ISR & (1u << 2)) == 0) {
    }
    return ADC1_DR & 0xFFFu;
}

static void gate(uint32_t open)
{
    tm.gate = open;
    GPIO_BSRR(GPIOB_BASE) = open ? 1u : (1u << 16);
}

static void fail(uint32_t why)
{
    static const char *const words[] = {"", "emergency stop", "following error", "no home switch", "no answer from the detectors", "calibration failed"};
    if (tm.state == FAULT) {
        return;
    }
    gate(0);
    tm.torque = 0.0f;
    tm.fault = why;
    tm.state = FAULT;
    GPIO_BSRR(GPIOB_BASE) = 1u << (1 + 16);     /* brake on */
    GPIO_BSRR(GPIOA_BASE) = 1u << 5;
    text("FAULT: ");
    text(words[why]);
    text("\r\n");
}

/* a calibration always stops for its views */
static uint32_t sweeping(void) { return (set.sequence & DO_CONTINUOUS) && !calibrating; }

static float stop_angle(uint32_t view)
{
    return set.start_angle + set.arc * ((float)view + (sweeping() ? 0.0f : 0.5f)) / (float)set.views;
}

static void go_to(float angle) { goal = angle; tm.state = MOVE; }

static void start_scan(void)
{
    tm.scan++;
    tm.view = 0;
    calibrating = (set.sequence & DO_CALIBRATE) && tm.scan == 1u;
    text(calibrating ? "calibration scan " : "scan ");
    number((int32_t)tm.scan);
    text("\r\n");
    /* in continuous motion it starts before the first view, to have its speed there */
    float lead = sweeping() ? set.v_scan * set.v_scan / set.a_max + 0.02f : 0.0f;
    go_to(stop_angle(0) - lead);
}

/* The 3 x 3 normal equations of m = y cos a + z sin a + c. Returns the rms of what is left, -1 when it cannot be solved. */
static float fit_centre(const float *m, uint32_t n, float *centre)
{
    static float a[3][4];
    for (int k = 0; k < 12; k++) {
        a[k / 4][k % 4] = 0.0f;
    }
    for (uint32_t i = 0; i < n; i++) {
        const float row[4] = {cos_v[i], sin_v[i], 1.0f, m[i]};
        for (int r = 0; r < 3; r++) {
            for (int c = 0; c < 4; c++) {
                a[r][c] += row[r] * row[c];
            }
        }
    }
    for (int k = 0; k < 3; k++) {
        if (a[k][k] < 1e-3f) {
            return -1.0f;
        }
        for (int r = 0; r < 3; r++) {
            if (r != k) {
                float f = a[r][k] / a[k][k];
                for (int c = k; c < 4; c++) {
                    a[r][c] -= f * a[k][c];
                }
            }
        }
    }
    float y = a[0][3] / a[0][0], z = a[1][3] / a[1][1], c = a[2][3] / a[2][2], sum = 0.0f;
    for (uint32_t i = 0; i < n; i++) {
        float e = m[i] - y * cos_v[i] - z * sin_v[i] - c;
        sum += e * e;
    }
    *centre = c;
    return rootf(sum / (float)n);
}

static void end_scan(void)
{
    gate(0);
    if (calibrating) {
        float a = 0.0f, b = 0.0f;
        tm.fit_a = fit_centre(seen[0], set.views, &a);
        tm.fit_b = fit_centre(seen[1], set.views, &b);
        /* a point is seen as a clean sine; anything else on the table is not a calibration */
        if (tm.fit_a < 0.0f || tm.fit_b < 0.0f || tm.fit_a > 1.0f || tm.fit_b > 1.0f || absf(a) > 30.0f || absf(b) > 30.0f) {
            fail(FAULT_CALIBRATION);
            return;
        }
        tm.centre_a = a;
        tm.centre_b = b;
        text("centre of rotation: A ");
        hundredths(a);
        text(" mm, B ");
        hundredths(b);
        text(" mm\r\n");
        if (set.sequence & DO_SCAN) {
            start_scan();
            return;
        }
    }
    text("done\r\n");
    tm.state = DONE;
}

static void next_view(void)
{
    if (tm.view + 1u >= set.views) {
        end_scan();
    } else {
        tm.view++;
        go_to(stop_angle(tm.view));
    }
}

static void sequence(void)
{
    uint32_t home = (GPIO_IDR(GPIOC_BASE) >> 4) & 1u;
    switch (tm.state) {
    case HOMING:            /* off the switch backwards, then slowly on to its edge */
        if (++timer > 20000u) {
            fail(FAULT_HOMING);
        } else if (home_phase == 0u) {
            goal = ref - 0.1f;
            if (!home) {
                home_phase = 1u;
            }
        } else if (home_phase == 1u) {
            goal = ref + 0.1f;
            if (home) {
                zero = (float)counts;
                homed = 1u;
                ref = tm.angle = 0.0f;
                goal = 0.0f;
                home_phase = 2u;
                timer = 0;
                text("home\r\n");
            }
        } else if (timer > set.start_delay_ms && absf(ref_speed) < 1e-4f) {
            if (set.sequence & DO_WAIT) {
                tm.state = DONE;
            } else {
                start_scan();
            }
        }
        break;
    case MOVE:
        if (ref == goal && ref_speed == 0.0f) {
            if (sweeping()) {
                float lead = set.v_scan * set.v_scan / set.a_max + 0.02f;
                goal = set.start_angle + set.arc + lead;
                tm.state = ACQUIRE;
            } else {
                timer = 0;
                tm.state = SETTLE;
            }
        }
        break;
    case SETTLE:
        if (++timer >= set.settle_ms && absf(tm.angle - goal) < 0.0005f) {
            timer = 0;
            cos_v[tm.view] = sine(tm.angle + PI / 2);
            sin_v[tm.view] = sine(tm.angle);
            gate(1);
            tm.state = ACQUIRE;
        } else if (timer > 3000u) {
            fail(FAULT_FOLLOWING);
        }
        break;
    case ACQUIRE:
        if (sweeping()) {
            float way = (tm.angle - set.start_angle) / set.arc * (float)set.views;
            if (way >= (float)set.views) {
                end_scan();
            } else if (way >= 0.0f) {
                tm.view = (uint32_t)way;
                gate(1);
            }
        } else if (++timer >= set.dwell_ms) {
            timer = 0;
            gate(0);
            tm.state = WAIT_DETECTOR;
        }
        break;
    case WAIT_DETECTOR:
        if (det.views == tm.view + 1u) {
            seen[0][tm.view] = det.middle_a;
            seen[1][tm.view] = det.middle_b;
            next_view();
        } else if (++timer > 2000u) {
            fail(FAULT_DETECTOR);
        }
        break;
    default:
        break;
    }
}

/* The reference moves to the goal with limited speed and acceleration, and is exactly there at the end. */
static float profile(void)
{
    float top = tm.state == HOMING && home_phase < 2u ? (home_phase ? 0.3f * set.v_home : set.v_home)
              : tm.state == ACQUIRE ? set.v_scan : set.v_move;
    float left = goal - ref, step = set.a_max * DT, before = ref_speed;
    float want = rootf(2.0f * set.a_max * absf(left));
    if (want > top) {
        want = top;
    }
    if (left < 0) {
        want = -want;
    }
    ref_speed += clampf(want - ref_speed, step);
    if (absf(left) <= absf(ref_speed) * DT || (absf(left) < 2e-6f && absf(ref_speed) <= 2.0f * step)) {
        ref = goal;
        ref_speed = 0.0f;
    } else {
        ref += ref_speed * DT;
    }
    return clampf((ref_speed - before) / DT, set.a_max);
}

/* An order after a fault is the operator's word that it may go on: from where the gantry stands now, when the stop chain is closed.
 * If the chain was open when the machine was switched on, it looks for its home switch first and then follows the order. */
static void listen(void)
{
    if (det.order == orders || !(set.sequence & DO_WAIT) || (tm.state != DONE && tm.state != FAULT)) {
        return;
    }
    if ((GPIO_IDR(GPIOC_BASE) >> 5) & 1u) {
        ref = goal = tm.angle;
        ref_speed = integral = 0.0f;
        tm.fault = FAULT_NONE;
        GPIO_BSRR(GPIOB_BASE) = 1u << 1;
        GPIO_BSRR(GPIOA_BASE) = 1u << (5 + 16);
        if (homed) {
            orders = det.order;
            start_scan();
        } else {
            home_phase = timer = 0;
            tm.state = HOMING;
        }
    }
}

static void console(void)
{
    if (out_tail != out_head && (USART2_ISR & (1u << 7))) {
        USART2_TDR = (uint32_t)(unsigned char)out[out_tail];
        out_tail = (out_tail + 1u) % sizeof out;
    }
    if (USART2_ISR & (1u << 5)) {
        char c = (char)USART2_RDR;
        if (c == 'S' && homed && tm.state == DONE) {
            start_scan();
        } else if (c == 'X') {
            fail(FAULT_ESTOP);
        } else if (c == '?') {
            text("state ");
            number((int32_t)tm.state);
            text(" view ");
            number((int32_t)tm.view);
            text(" angle ");
            hundredths(tm.angle * 180.0f / PI);
            text(" deg\r\n");
        }
    }
}

void TIM2_IRQHandler(void)
{
    TIM_SR(TIM2_BASE) = 0;
    uint16_t now = (uint16_t)TIM_CNT(TIM3_BASE);
    int16_t moved = (int16_t)(uint16_t)(now - last_count);
    last_count = now;
    if (tm.ticks++ < 5u) {                      /* the inputs are not there yet */
        if (tm.ticks == 5u) {
            tm.centre_a = set.centre_a;
            tm.centre_b = set.centre_b;
            tm.state = HOMING;
            orders = det.order;
            GPIO_BSRR(GPIOB_BASE) = 1u << 1;    /* brake off */
        }
        return;
    }
    counts += moved;
    tm.angle = ((float)counts - zero) / set.counts_per_rad;
    speed_filter += 0.25f * ((float)moved / set.counts_per_rad / DT - speed_filter);
    tm.speed = speed_filter;
    tm.radius_a = (float)adc_read(1) * (3.3f / 4095.0f) * set.metre_per_volt;
    tm.radius_b = (float)adc_read(2) * (3.3f / 4095.0f) * set.metre_per_volt;
    if (((GPIO_IDR(GPIOC_BASE) >> 5) & 1u) == 0u) {
        fail(FAULT_ESTOP);
    }
    listen();
    if (tm.state != FAULT) {
        sequence();
    }
    if (tm.state != FAULT) {
        float push = profile();
        float error = ref - tm.angle;
        if (absf(error) > set.follow_limit) {
            fail(FAULT_FOLLOWING);
        } else {
            integral = clampf(integral + set.ki * error * DT, 0.5f * set.torque_max);
            tm.torque = clampf(set.inertia * push + set.kv * (ref_speed + set.kp * error - speed_filter) + integral, set.torque_max);
        }
        tm.target = ref;
    }
    console();
}

static void clock_80mhz(void)
{
    FLASH_ACR = (FLASH_ACR & ~7u) | 4u;
    RCC_CR |= (1u << 8);
    while ((RCC_CR & (1u << 10)) == 0) {
    }
    RCC_CR &= ~(1u << 24);
    while (RCC_CR & (1u << 25)) {
    }
    RCC_PLLCFGR = (2u << 0) | (0u << 4) | (10u << 8) | (1u << 24);
    RCC_CR |= (1u << 24);
    while ((RCC_CR & (1u << 25)) == 0) {
    }
    RCC_CFGR = (RCC_CFGR & ~3u) | 3u;
    while (((RCC_CFGR >> 2) & 3u) != 3u) {
    }
}

static void adc_init(void)
{
    RCC_CCIPR |= (3u << 28);
    ADC_CCR = (1u << 16);
    ADC1_CR &= ~(1u << 29);
    ADC1_CR |= (1u << 28);
    for (volatile uint32_t i = 0; i < 2000u; i++) {
    }
    ADC1_CR |= (1u << 31);
    while (ADC1_CR & (1u << 31)) {
    }
    ADC1_SMPR1 = (2u << 3) | (2u << 6);
    ADC1_ISR = 1u;
    ADC1_CR |= 1u;
    while ((ADC1_ISR & 1u) == 0) {
    }
}

extern const void *const vectors[];

int main(void)
{
    SCB_VTOR = (uint32_t)vectors;
    clock_80mhz();
    RCC_AHB2ENR |= (1u << 0) | (1u << 1) | (1u << 2) | (1u << 13);
    RCC_APB1ENR1 |= 1u | (1u << 1) | (1u << 17);           /* TIM2, TIM3, USART2 */
    /* PA2/PA3 USART2 (AF7), PA5 LED, PA6/PA7 TIM3 (AF2) */
    GPIO_MODER(GPIOA_BASE) = (GPIO_MODER(GPIOA_BASE) & ~((0xFu << 4) | (0x3Fu << 10))) | (2u << 4) | (2u << 6) | (1u << 10) | (2u << 12) | (2u << 14);
    GPIO_AFRL(GPIOA_BASE) = (GPIO_AFRL(GPIOA_BASE) & ~((0xFFu << 8) | (0xFFu << 24))) | (7u << 8) | (7u << 12) | (2u << 24) | (2u << 28);
    USART2_BRR = 80000000u / 115200u;
    USART2_CR1 = (1u << 3) | (1u << 2) | 1u;
    text("gantry-l476 ready\r\n");
    /* PB0 gate, PB1 brake: low */
    GPIO_BSRR(GPIOB_BASE) = (3u << 16);
    GPIO_MODER(GPIOB_BASE) = (GPIO_MODER(GPIOB_BASE) & ~0xFu) | 0x5u;
    /* PC0, PC1 analog; PC4, PC5 inputs */
    GPIO_MODER(GPIOC_BASE) = (GPIO_MODER(GPIOC_BASE) & ~((3u << 8) | (3u << 10))) | 0xFu;
    GPIO_ASCR(GPIOC_BASE) |= 3u;
    adc_init();
    TIM_ARR(TIM3_BASE) = 0xFFFFu;
    TIM_CCMR1(TIM3_BASE) = (1u << 0) | (1u << 8);
    TIM_SMCR(TIM3_BASE) = 3u;
    TIM_CR1(TIM3_BASE) = 1u;
    TIM_PSC(TIM2_BASE) = 79u;
    TIM_ARR(TIM2_BASE) = 999u;
    TIM_DIER(TIM2_BASE) = 1u;
    TIM_EGR(TIM2_BASE) = 1u;
    TIM_SR(TIM2_BASE) = 0;
    NVIC_ISER0 = (1u << TIM2_IRQ);
    TIM_CR1(TIM2_BASE) = 1u;
    __asm volatile ("dsb\n\tisb" ::: "memory");
    for (;;) {
        __asm volatile ("wfi");
    }
}
