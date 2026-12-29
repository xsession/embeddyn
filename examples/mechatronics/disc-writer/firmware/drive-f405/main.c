/* The controller of a disc writer on an STM32F405, 16 MHz from its own oscillator.
 *
 *   USART1 RX (PA10), 460800 bit/s        <- the front-end chip: 500 frames a second with all that it sees
 *   TIM3 CH1 (PC6), 16 kHz PWM            -> motor of the disc
 *   TIM3 CH2 (PC7)                        -> write level of the laser
 *   TIM3 CH3 (PC8), half = still          -> motor of the sled
 *   PB0 laser, PB1 focus, PB2 tracking, PB3 write gate, PB4 test marks, PB5 one track back at every change, PB6 brake
 *   USART2 TX (PA2), 115200 bit/s         -> what it does
 *
 * Every millisecond: hold the disc's speed, the sled under the lens and the laser's power, and take the next step of the job. The
 * disc says on its groove which power its kind needs; this one's own power is found with test marks: short and long marks have the
 * same middle (asymmetry 0) when it is right. Whatever takes too long or goes wrong ends with the laser off and the disc braked. */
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
#define NVIC_ISER0 REG(0xE000E100u)
#define NVIC_ISER1 REG(0xE000E104u)
#define ARR 999u
#define LENGTH 28u

enum { LASER = 1, FOCUS = 2, TRACK = 4, GATE = 8, TEST = 16, JUMP = 32, BRAKE = 64 };
enum { FOCUSED = 1, TRACKING = 2, ADDRESS = 4, WRITING = 8, SENT = 16, FINISHED = 32, HOME = 64, PROTECT = 128, RUINED = 256, START = 512 };
enum { WAITS, HOMES, SPINS, FOCUSES, TRACKS, CALIBRATES, APPROACHES, WRITES, REFILLS, STOPS, DONE, FAILED };

struct tell { uint32_t magic, state, loops, frames, bad, links; float target, power; };
__attribute__((section(".tell"), used)) volatile struct tell tell;           /* 0x20000000, read by the simulation */

/* -- the console: bytes leave one by one in the loop, so that printing never holds up a turn of it -- */
static char line[160];
static uint32_t line_at, line_end;
static void put(char c) { if (line_end < sizeof line) line[line_end++] = c; }
static void text(const char *s) { while (*s) put(*s++); }
static void number(int32_t v) { if (v < 0) { put('-'); v = -v; } if (v > 9) number(v / 10); put((char)('0' + v % 10)); }
static void tenths(float v) { int32_t n = (int32_t)(v * 10 + (v < 0 ? -0.5f : 0.5f)); if (n < 0) { put('-'); n = -n; } number(n / 10); put('.'); put((char)('0' + n % 10)); }
static void end(void) { text("\r\n"); }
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
        __asm volatile("cpsid i" ::: "memory");
        if (turns != done) break;
        __asm volatile("wfi\n cpsie i\n isb" ::: "memory");
    }
    done = turns;
    __asm volatile("cpsie i" ::: "memory");
}

/* -- what the front end says -- */
static volatile uint8_t frame[LENGTH], taken[LENGTH];
static volatile uint32_t have, fresh;
static struct { uint32_t flags, rpm, buffer, tests; int32_t address, end; float speed, mw, reference, asymmetry, lens, rpm1, order; } chip;

void USART1_IRQHandler(void)
{
    uint32_t status = REG(USART1), byte = REG(USART1 + 4) & 0xFF;
    if (!(status & (1u << 5)) || (have == 0 && byte != 0xA5))
        return;
    frame[have++] = (uint8_t)byte;
    if (have == LENGTH) {
        if (!fresh) {
            for (uint32_t k = 0; k < LENGTH; k++) taken[k] = frame[k];
            fresh = 1;
        }
        have = 0;
    }
}

static uint32_t two(uint32_t at) { return taken[at] | (uint32_t)taken[at + 1] << 8; }
static int32_t three(uint32_t at) { return (int32_t)((uint32_t)taken[at] << 8 | (uint32_t)taken[at + 1] << 16 | (uint32_t)taken[at + 2] << 24) >> 8; }
static int listen(void)                                  /* 1: a good frame came */
{
    if (!fresh)
        return 0;
    uint8_t crc = 0;
    for (uint32_t k = 0; k < LENGTH - 1; k++) {
        crc ^= taken[k];
        for (int bit = 0; bit < 8; bit++) crc = (uint8_t)(crc & 0x80 ? crc << 1 ^ 0x07 : crc << 1);
    }
    int good = crc == taken[LENGTH - 1];
    if (good) {
        chip.flags = two(1); chip.rpm = two(3); chip.speed = (float)two(5) * 0.01f; chip.address = three(7); chip.end = three(10);
        chip.mw = (float)two(13) * 0.01f; chip.reference = (float)two(15) * 0.01f; chip.asymmetry = (float)(int16_t)two(17) * 0.1f; chip.lens = (float)(int16_t)two(19);
        chip.buffer = taken[21]; chip.tests = taken[22]; chip.rpm1 = (float)two(23) * 0.1f; chip.order = (float)two(25) * 0.01f;
        tell.frames++;
    } else {
        tell.bad++;
        have = 0;
    }
    fresh = 0;
    return good;
}

/* -- arithmetic and outputs -- */
static float within(float v, float low, float high) { return v < low ? low : v > high ? high : v; }
static void pwm(uint32_t channel, float duty) { REG(TIM3 + 0x34 + 4 * channel) = (uint32_t)(within(duty, 0, 1) * (float)(ARR + 1) + 0.5f); }
static uint32_t pins;

/* -- the loops -- */
static float spin_sum, level = 0.15f, power;             /* power in mW: what the laser is to give when it writes */
static int turning;

static void spindle(void)                                /* by the motor's own count, and by the wobble of the groove as soon as that is read */
{
    if (!turning) { pwm(0, 0); spin_sum = 0; return; }
    float now = chip.flags & ADDRESS ? chip.speed : (float)chip.rpm / chip.rpm1, off = (chip.order - now) / chip.order;
    if (off < 0.15f && off > -0.15f) spin_sum = within(spin_sum + 0.006f * off, -0.3f, 0.3f);
    pwm(0, chip.order * chip.rpm1 / 11500.0f + 6 * off + spin_sum);
}
static void sled(void)                                   /* the lens follows the groove; the sled follows the lens */
{
    if (tell.state == HOMES) pwm(2, 0.4f);
    else if (!(pins & TRACK)) pwm(2, 0.5f);
    else pwm(2, 0.5f + within(chip.lens > 25 || chip.lens < -25 ? chip.lens * 0.0004f : 0, -0.2f, 0.2f));
}
static void laser(int heard)                             /* the monitor diode sees the light; the warmer the laser, the more current it takes */
{
    if (heard && (pins & TEST || chip.flags & WRITING) && chip.mw > 0.8f) level = within(level + (power - chip.mw) * 0.004f, 0, 0.95f);
    pwm(1, pins & (TEST | GATE) ? level : 0);
}

static uint32_t since;                                   /* ms in this state */
static void enter(uint32_t state) { tell.state = state; since = 0; }
static void fail(const char *why) { pins = BRAKE; turning = 0; pwm(1, 0); text("STOP: "); text(why); end(); enter(FAILED); }

/* -- finding the power -- */
#define TRIES 7u
static const float part[TRIES] = {0.80f, 0.88f, 0.94f, 1.00f, 1.06f, 1.14f, 1.24f};
static float result[TRIES];
static uint32_t tries, tests_before;
static void calibrate(void)
{
    if (since == 1) { power = chip.reference * part[tries]; pins |= TEST; tests_before = chip.tests; level = within(0.12f + power / 60, 0, 0.95f); }
    if (since == 90) pins &= ~(uint32_t)TEST;
    if (since > 90 && chip.tests != tests_before) {
        result[tries] = chip.asymmetry;
        text("  "); tenths(power); text(" mW: asymmetry "); tenths(chip.asymmetry); text(" %"); end();
        since = 0;
        if (++tries < TRIES)
            return;
        float best = 1;
        int found = 0;
        for (uint32_t k = 0; k + 1 < TRIES && !found; k++)
            if ((result[k] >= 0) != (result[k + 1] >= 0)) {
                best = part[k] + (part[k + 1] - part[k]) * result[k] / (result[k] - result[k + 1]);
                found = 1;
            }
        if (!found) { fail("no power suits this disc"); return; }
        power = chip.reference * best;
        text("Laser "); tenths(power); text(" mW, "); number((int32_t)(best * 100 + 0.5f)); text(" % of what its kind needs"); end();
        enter(APPROACHES);
    }
}

static void back(uint32_t every) { if (since % every == 0) pins ^= JUMP; }

static void job(void)
{
    since++;
    if (tell.state > WAITS && tell.state < STOPS && chip.flags & RUINED) { fail("the disc is spoilt"); return; }
    switch (tell.state) {
    case WAITS:
        if (chip.flags & START) { text("Burn at "); tenths(chip.order); text("x"); end(); enter(HOMES); }
        break;
    case HOMES:                                          /* to the inner end, whose switch the chip reads */
        if (chip.flags & HOME) { turning = 1; enter(SPINS); }
        else if (since > 4000) fail("the sled does not come home");
        break;
    case SPINS: {
        float now = (float)chip.rpm / chip.rpm1;
        if (now > chip.order * 0.97f && now < chip.order * 1.03f) { text("Turns at "); number((int32_t)chip.rpm); text(" rpm"); end(); pins |= LASER | FOCUS; enter(FOCUSES); }
        else if (since > 8000) fail("the motor does not reach its speed");
        break; }
    case FOCUSES:
        if (chip.flags & FOCUSED) { pins |= TRACK; enter(TRACKS); }
        else if (since > 1000) fail("no focus");
        break;
    case TRACKS:
        if (chip.flags & ADDRESS && since > 100) { text("On the groove at "); number(chip.address); end(); tries = 0; enter(CALIBRATES); }
        else if (since > 1000) fail("no track");
        break;
    case CALIBRATES:
        calibrate();
        if (since > 1000) fail("no answer to the test marks");
        break;
    case APPROACHES:                                     /* back before the place, then let it come */
        if (chip.address > chip.end - 12) back(4);
        else if (chip.buffer >= 80 || chip.flags & SENT) { pins |= GATE; level = within(0.12f + power / 60, 0, 0.95f); enter(WRITES); }
        else back(20);
        break;
    case WRITES:
        if (chip.flags & FINISHED) { pins = BRAKE; turning = 0; text("All written"); end(); enter(STOPS); }
        else if (chip.flags & PROTECT && chip.buffer < 12 && !(chip.flags & SENT) && chip.flags & WRITING) {
            pins &= ~(uint32_t)GATE;                     /* it stops by itself, before there is nothing left to write */
            tell.links++;
            text("Buffer nearly empty at sector "); number(chip.end); end();
            enter(REFILLS);
        } else if (!(chip.flags & WRITING) && since > 20 && chip.address > chip.end + 2) { pins &= ~(uint32_t)GATE; enter(APPROACHES); }
        break;
    case REFILLS:                                        /* the lens stays near the end of what is written */
        if (chip.address > chip.end - 12) back(4);
        if (chip.buffer >= 80 || chip.flags & SENT) { text("Goes on"); end(); enter(APPROACHES); }
        break;
    case STOPS:
        if (chip.rpm < 60) { pins = 0; text("Done"); end(); enter(DONE); }
        break;
    default:
        if (chip.rpm < 60) pins = 0;
    }
}

int main(void)
{
    REG(RCC + 0x30) |= 7u;                               /* ports A, B, C */
    REG(RCC + 0x40) |= 1u | 1u << 1 | 1u << 17;          /* TIM2, TIM3, USART2 */
    REG(RCC + 0x44) |= 1u << 4;                          /* USART1 */
    REG(GPIOA) = (REG(GPIOA) & ~(3u << 4 | 3u << 20)) | 2u << 4 | 2u << 20;
    REG(GPIOA + 0x20) |= 7u << 8;
    REG(GPIOA + 0x24) |= 7u << 8;
    REG(GPIOB + 0x14) = 0;
    REG(GPIOB) = (REG(GPIOB) & ~0x3FFFu) | 0x1555u;
    REG(GPIOC) = (REG(GPIOC) & ~(0x3Fu << 12)) | 0x2Au << 12;
    REG(GPIOC + 0x20) |= 2u << 24 | 2u << 28;
    REG(GPIOC + 0x24) |= 2u;
    REG(TIM3 + 0x28) = 0; REG(TIM3 + 0x2C) = ARR;        /* 16 kHz */
    REG(TIM3 + 0x18) = 0x6868; REG(TIM3 + 0x1C) = 0x0068;
    REG(TIM3 + 0x20) = 0x0111;
    REG(TIM3 + 0x3C) = (ARR + 1) / 2;
    REG(TIM3) = 0x81;
    REG(USART2 + 8) = 0x8B; REG(USART2 + 12) = 1u << 13 | 1u << 3;                  /* 115200 */
    REG(USART1 + 8) = 0x23; REG(USART1 + 12) = 1u << 13 | 1u << 2 | 1u << 5;        /* 460800, 0.8 % off */
    NVIC_ISER1 = 1u << 5;
    REG(TIM2 + 0x28) = 15; REG(TIM2 + 0x2C) = 999; REG(TIM2 + 0xC) = 1; REG(TIM2 + 0x10) = 0; REG(TIM2) = 1;
    NVIC_ISER0 = 1u << 28;
    tell.magic = 0x44495343u;
    enter(WAITS);
    uint32_t silent = 0;
    for (;;) {
        next_turn();
        tell.loops++;
        int heard = listen();
        silent = heard ? 0 : silent + 1;
        if (silent > 50 && tell.state > WAITS && tell.state < STOPS) fail("the front end is silent");
        if (tell.frames) { job(); spindle(); sled(); laser(heard); }
        tell.target = chip.order; tell.power = power;
        REG(GPIOB + 0x14) = pins;
        console();
        console();
    }
}
