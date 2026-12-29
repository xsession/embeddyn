/* A flight controller on an STM32F405, 16 MHz from its own oscillator.
 *
 *   MPU-6050 on I2C1 (PB6, PB7), x forward, y left, z up      -> how it turns and which way is down
 *   CRSF receiver on USART1 RX (PA10), 420000 bit/s           -> sticks and switches
 *   TIM3 CH1..CH4 (PC6..PC9), 16 kHz PWM                      -> motors 1 rear right, 2 front right, 3 rear left, 4 front left
 *   USART2 TX (PA2), 115200 bit/s                             -> two lines a second
 *
 * Every millisecond: read the chip, turn the attitude on, ask the rates of the sticks, three PIDs, mix. The gains count as in
 * Betaflight and are those of drones/control.py. Without frames for 300 ms the motors stop. */
#include <stdint.h>

#define REG(a) (*(volatile uint32_t *)(a))
#define RCC 0x40023800u
#define GPIOA 0x40020000u
#define GPIOB 0x40020400u
#define GPIOC 0x40020800u
#define TIM2 0x40000000u
#define TIM3 0x40000400u
#define USART1 0x40011000u
#define USART2 0x40004400u
#define I2C1 0x40005400u
#define NVIC_ISER0 REG(0xE000E100u)
#define NVIC_ISER1 REG(0xE000E104u)
#define ARR 999u
#define DT 0.001f
#define DEG 57.29578f

struct tell { uint32_t magic, armed, state, loops, frames, bad, i2c_errors; float roll, pitch, throttle; };
__attribute__((section(".tell"), used)) volatile struct tell tell;           /* 0x20000000, read by the simulation */
enum { WAITS_FOR_CHIP, WAITS_FOR_RADIO, READY, FLIES, NO_RADIO };

/* -- the console: bytes leave one by one in the loop, so that printing never holds up a turn of it -- */
static char line[96];
static uint32_t line_at, line_end;
static void put(char c) { if (line_end < sizeof line) line[line_end++] = c; }
static void text(const char *s) { while (*s) put(*s++); }
static void number(int32_t v) { if (v < 0) { put('-'); v = -v; } if (v > 9) number(v / 10); put((char)('0' + v % 10)); }
static void console(void)
{
    if (line_at < line_end && REG(USART2) & (1u << 7))
        REG(USART2 + 4) = (uint32_t)line[line_at++];
    if (line_at == line_end)
        line_at = line_end = 0;
}

/* -- the turn of the loop: the core sleeps until the next millisecond, or until a byte comes -- */
static volatile uint32_t turns;
void TIM2_IRQHandler(void) { REG(TIM2 + 0x10) = 0; turns = turns + 1; }
static void next_turn(void)
{
    static uint32_t done;
    for (;;) {
        __asm volatile("cpsid i" ::: "memory");          /* looked at and slept on without a gap: an interrupt still wakes it */
        if (turns != done) break;
        __asm volatile("wfi\n cpsie i\n isb" ::: "memory");
    }
    done = turns;
    __asm volatile("cpsie i" ::: "memory");
}

/* -- the receiver -- */
static volatile uint8_t frame[64];
static volatile uint32_t have, fresh;
static uint8_t taken[26];
static float stick[6] = {0, 0, -1, 0, -1, -1};           /* roll, pitch, throttle, yaw, arm, level; -1 to 1 */

void USART1_IRQHandler(void)
{
    uint32_t status = REG(USART1), byte = REG(USART1 + 4) & 0xFF;
    if (!(status & (1u << 5)))
        return;
    if (have == 0 && byte != 0xC8)
        return;                                          /* a frame begins with its address */
    if (have == 1 && (byte < 2 || byte > 62)) { have = 0; return; }
    frame[have++] = (uint8_t)byte;
    if (have > 2 && have == frame[1] + 2u) {
        if (have == 26 && frame[2] == 0x16 && !fresh) {
            for (uint32_t k = 0; k < 26; k++) taken[k] = frame[k];
            fresh = 1;
        }
        have = 0;
    }
}

static int radio(void)                                   /* 1: a good frame of sticks came */
{
    if (!fresh)
        return 0;
    uint8_t crc = 0;
    for (uint32_t k = 2; k < 25; k++) {
        crc ^= taken[k];
        for (int bit = 0; bit < 8; bit++) crc = (uint8_t)(crc & 0x80 ? crc << 1 ^ 0xD5 : crc << 1);
    }
    int good = crc == taken[25];
    if (good) {
        uint32_t bits = 0, many = 0, byte = 3;
        for (int k = 0; k < 6; k++) {
            while (many < 11) { bits |= (uint32_t)taken[byte++] << many; many += 8; }
            float v = ((float)(bits & 0x7FF) - 992.0f) / 819.5f;
            stick[k] = v > 1 ? 1 : v < -1 ? -1 : v;
            bits >>= 11; many -= 11;
        }
        tell.frames++;
    } else
        tell.bad++;
    fresh = 0;
    return good;
}

/* -- the gyro and accelerometer. Every wait has an end: a chip that hangs must not hang the drone -- */
static int until(uint32_t bit) { for (uint32_t n = 0; n < 4000; n++) if (REG(I2C1 + 0x14) & bit) return 1; return 0; }
static int begin(uint32_t address) { REG(I2C1) |= 1u << 8; if (!until(1)) return 0; REG(I2C1 + 0x10) = address; if (!until(2)) return 0; (void)REG(I2C1 + 0x18); return 1; }
static int chip_write(uint8_t reg, uint8_t value)
{
    int fine = begin(0xD0);
    if (fine) { REG(I2C1 + 0x10) = reg; fine = until(1u << 7); REG(I2C1 + 0x10) = value; fine = fine && until(1u << 2); }
    REG(I2C1) |= 1u << 9;
    return fine;
}
static int chip_read(uint8_t reg, uint8_t *to, uint32_t count)
{
    int fine = begin(0xD0);
    if (fine) { REG(I2C1 + 0x10) = reg; fine = until(1u << 2); }
    REG(I2C1) |= 1u << 10;                               /* acknowledge what comes */
    fine = fine && begin(0xD1);
    for (uint32_t k = 0; fine && k < count; k++) {
        if (k == count - 1) { REG(I2C1) &= ~(1u << 10); REG(I2C1) |= 1u << 9; }
        fine = until(1u << 6);
        to[k] = (uint8_t)REG(I2C1 + 0x10);
    }
    if (!fine) REG(I2C1) |= 1u << 9;
    return fine;
}

/* -- arithmetic -- */
static float root(float v) { __asm("vsqrt.f32 %0, %0" : "+t"(v)); return v; }
static float size(float v) { return v < 0 ? -v : v; }
static float within(float v, float most) { return v > most ? most : v < -most ? -most : v; }
static float turned(float y, float x)                    /* atan2 in degrees, right to 0.3 */
{
    float a = size(x), b = size(y), big = a > b ? a : b, small = a > b ? b : a;
    if (big < 1e-9f) return 0;
    float r = small / big, d = r * (45.0f + 15.64f * (1 - r));
    if (b > a) d = 90 - d;
    if (x < 0) d = 180 - d;
    return y < 0 ? -d : d;
}

static float down[3] = {0, 0, 1};                        /* which way is up, in the chip's axes */
static void attitude(const float *w, const float *a)     /* w in rad/s, a in g */
{
    float d[3] = {down[0] + (down[1] * w[2] - down[2] * w[1]) * DT, down[1] + (down[2] * w[0] - down[0] * w[2]) * DT, down[2] + (down[0] * w[1] - down[1] * w[0]) * DT};
    float g = root(a[0] * a[0] + a[1] * a[1] + a[2] * a[2]);
    if (g > 0.85f && g < 1.15f)                          /* only while it is not thrown about */
        for (int k = 0; k < 3; k++) d[k] += 0.0006f * (a[k] / g - d[k]);
    float s = 1 / root(d[0] * d[0] + d[1] * d[1] + d[2] * d[2]);
    for (int k = 0; k < 3; k++) down[k] = d[k] * s;
}

/* -- the controller: roll to the right, nose down, yaw to the right -- */
static const float P[3] = {45, 47, 45}, I[3] = {80, 84, 80}, D[3] = {30, 34, 0};
static const float CENTRE = 70, MOST = 670, EXPO = 0.5f, LEVEL = 5, LIMIT = 60, IDLE = 0.055f;
static float sum[3], seen[3], slope[3];
static int flying;

static float rate(float s)
{
    float b = size(s), five = s * s * s * s * s;
    return s * CENTRE + (MOST - CENTRE) * b * (five * EXPO + s * (1 - EXPO));
}

static void calm(void) { for (int k = 0; k < 3; k++) sum[k] = slope[k] = 0; flying = 0; }

static void motors(const float *w, float throttle, int level)
{
    static const signed char MIX[4][3] = {{-1, 1, -1}, {-1, -1, 1}, {1, 1, 1}, {1, -1, -1}};
    float ask[3] = {rate(stick[0]), rate(stick[1]), rate(stick[3])}, now[3] = {w[0] * DEG, w[1] * DEG, -w[2] * DEG}, out[3], mix[4];
    if (level) {
        ask[0] = (stick[0] * LIMIT - tell.roll) * LEVEL;
        ask[1] = (stick[1] * LIMIT - tell.pitch) * LEVEL;
    }
    if (throttle > 0.12f) flying = 1;
    for (int k = 0; k < 3; k++) {
        float before = seen[k];
        seen[k] += 0.79f * (now[k] - seen[k]);           /* 250 Hz */
        slope[k] += 0.47f * ((seen[k] - before) / DT - slope[k]);
        float off = ask[k] - seen[k];
        if (flying) sum[k] = within(sum[k] + 0.244381e-3f * I[k] * off * DT, 0.4f);
        out[k] = within(0.032029e-3f * P[k] * off + sum[k] - 0.000529e-3f * D[k] * slope[k], k == 2 ? 0.4f : 0.5f);
    }
    float low = 9, high = -9;
    for (int k = 0; k < 4; k++) {
        mix[k] = MIX[k][0] * out[0] + MIX[k][1] * out[1] + MIX[k][2] * out[2];
        if (mix[k] < low) low = mix[k];
        if (mix[k] > high) high = mix[k];
    }
    float span = high - low > 1 ? 1 / (high - low) : 1;
    if (flying) {                                        /* airmode: the throttle makes room for the axes */
        if (throttle > 1 - high * span) throttle = 1 - high * span;
        if (throttle < -low * span) throttle = -low * span;
    } else if (low * span < -throttle)
        span *= throttle / (-low * span);
    for (uint32_t k = 0; k < 4; k++) {
        float v = throttle + mix[k] * span;
        v = IDLE + (1 - IDLE) * (v < 0 ? 0 : v > 1 ? 1 : v);
        REG(TIM3 + 0x34 + 4 * k) = (uint32_t)(v * (float)(ARR + 1) + 0.5f);
    }
}

static void stop(void) { for (uint32_t k = 0; k < 4; k++) REG(TIM3 + 0x34 + 4 * k) = 0; }

static void hardware(void)
{
    REG(RCC + 0x30) |= 7;                                /* ports A, B, C */
    REG(RCC + 0x40) |= 1u | 1u << 1 | 1u << 17 | 1u << 21;                   /* TIM2, TIM3, USART2, I2C1 */
    REG(RCC + 0x44) |= 1u << 4;                          /* USART1 */
    REG(GPIOA) = (REG(GPIOA) & ~(3u << 4 | 3u << 20)) | 2u << 4 | 2u << 20;  /* PA2, PA10 */
    REG(GPIOA + 0x20) = (REG(GPIOA + 0x20) & ~(15u << 8)) | 7u << 8;
    REG(GPIOA + 0x24) = (REG(GPIOA + 0x24) & ~(15u << 8)) | 7u << 8;
    REG(GPIOB) = (REG(GPIOB) & ~(15u << 12)) | 10u << 12;                    /* PB6, PB7: open drain */
    REG(GPIOB + 4) |= 3u << 6;
    REG(GPIOB + 0x20) = (REG(GPIOB + 0x20) & ~(255u << 24)) | 0x44u << 24;
    REG(GPIOC) = (REG(GPIOC) & ~(255u << 12)) | 0xAAu << 12;                 /* PC6 to PC9 */
    REG(GPIOC + 0x20) = (REG(GPIOC + 0x20) & ~(255u << 24)) | 0x22u << 24;
    REG(GPIOC + 0x24) = (REG(GPIOC + 0x24) & ~255u) | 0x22u;
    REG(TIM3 + 0x2C) = ARR;
    REG(TIM3 + 0x18) = REG(TIM3 + 0x1C) = 0x6868;        /* PWM mode 1, preloaded */
    stop();
    REG(TIM3 + 0x20) = 0x1111;
    REG(TIM3) = 1u << 7 | 1;
    REG(TIM2 + 0x2C) = 15999;                            /* the turn of the loop: 1 ms */
    REG(TIM2 + 0x0C) = 1;
    REG(TIM2) = 1;
    REG(USART1 + 8) = 38;                                /* 421053 bit/s: 0.25 % from what CRSF wants */
    REG(USART1 + 0x0C) = 1u << 13 | 1u << 5 | 1u << 2;
    NVIC_ISER0 = 1u << 28;
    NVIC_ISER1 = 1u << 5;
    REG(USART2 + 8) = 139;
    REG(USART2 + 0x0C) = 1u << 13 | 1u << 3;
    REG(I2C1 + 4) = 16;                                  /* 400 kHz */
    REG(I2C1 + 0x1C) = 1u << 15 | 14;
    REG(I2C1 + 0x20) = 5;
    REG(I2C1) = 1;
}

static int chip_start(void)
{
    uint8_t who = 0;
    return chip_read(0x75, &who, 1) && who == 0x68 && chip_write(0x6B, 0x01) && chip_write(0x1A, 0x00) && chip_write(0x1B, 0x18) && chip_write(0x1C, 0x18);
}

int main(void)
{
    hardware();
    for (uint32_t k = 0; k < sizeof tell / 4; k++)
        ((volatile uint32_t *)&tell)[k] = 0;
    tell.magic = 0x46433031;
    uint32_t silent = 0, lost = 0, armed = 0, may = 0, heard = 0;
    int chip = 0;
    float w[3] = {0, 0, 0}, a[3] = {0, 0, 1};
    text("flight controller\r\n");
    for (;;) {
        next_turn();
        tell.loops++;
        console();
        if (!chip) {
            chip = chip_start();
            stop();
            continue;
        }
        uint8_t raw[14];
        if (chip_read(0x3B, raw, 14)) {
            lost = 0;
            for (int k = 0; k < 3; k++) {
                a[k] = (float)(int16_t)(raw[2 * k] << 8 | raw[2 * k + 1]) / 2048.0f;             /* 16 g */
                w[k] = (float)(int16_t)(raw[8 + 2 * k] << 8 | raw[9 + 2 * k]) / 16.4f / DEG;     /* 2000 deg/s */
            }
        } else {
            tell.i2c_errors++;
            if (++lost > 20) { chip = 0; armed = 0; calm(); stop(); continue; }                  /* blind: better down than away */
        }
        attitude(w, a);
        tell.roll = turned(down[1], down[2]);            /* to the right: the left side points up */
        tell.pitch = turned(-down[0], root(down[1] * down[1] + down[2] * down[2]));              /* nose down */
        silent++;
        if (radio()) { silent = 0; heard = 1; }
        float throttle = (stick[2] + 1) / 2;
        if (silent > 300 || stick[4] < 0) armed = 0;
        if (stick[4] < 0) may = 1;                       /* the switch has to be seen off once: no start by plugging in */
        if (!armed && may && silent < 100 && stick[4] > 0 && throttle < 0.05f) armed = 1;
        if (armed) motors(w, throttle, stick[5] > 0); else { calm(); stop(); }
        tell.armed = armed;
        tell.throttle = throttle;
        uint32_t state = !heard ? WAITS_FOR_RADIO : silent > 300 ? NO_RADIO : armed ? FLIES : READY;
        if (state != tell.state || tell.loops % 500 == 0) {
            static const char *const SAYS[] = {"waits for the chip", "waits for the radio", "ready", "flies", "no radio"};
            tell.state = state;
            if (line_end == 0) {
                text(SAYS[state]); text(" roll "); number((int32_t)tell.roll); text(" pitch "); number((int32_t)tell.pitch); text(" throttle "); number((int32_t)(throttle * 100)); text("\r\n");
            }
        }
    }
}
