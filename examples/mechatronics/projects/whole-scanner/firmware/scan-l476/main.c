/*
 * The CT's scan controller on an STM32L476 (embeddyn example examples/mechatronics/projects/ct-scan).
 * What it decides is in scan.c; here are only its pins.
 *
 *   PC4  in            the enable chain is closed: door, emergency stop, the table's safety node
 *   PC5  in            the generator is ready
 *   PC6, PC7  in       stop, reset
 *   PC8  in            copy of the X-ray enable line
 *   PB0  out           to the generator: prepare
 *   PB1, PB2 out       to the FPGA: arm, start
 *   PB3  out           to the FPGA: the table moves as planned
 *   PB4  out           to the table: stop where you are
 *   PA2/PA3            console, 115200 baud: "k120 m200 r2 p1.375 f700 l40" and Enter scans; "x" stops; "?" tells where it is
 *
 * The FPGA's registers, the table's bus and the drive of the rotor are at fixed addresses (struct mail, struct says), as the
 * messages of an SPI link and of a CAN bus would leave them there.
 */
#include "../common/chip.h"
#include "scan.h"

__attribute__((section(".cal"), used)) volatile struct scan_settings set = {0x4E414353u, 0xFu, 0x3FFu, 480.0f, 1.0f, 40.0f, 800.0f};

struct says {                    /* 0x20000100 */
    float torque;                /* +0x00 N m of the rotor */
    float speed_set;             /* +0x04 FPGA: turns/s */
    uint32_t views;              /* +0x08 FPGA */
    float longest;               /* +0x0C FPGA: s */
    uint32_t guards, clear;      /* +0x10 FPGA */
    float kv, ma;                /* +0x18 generator */
    uint32_t table_order;        /* +0x20 table */
    float table_height, table_travel, table_speed;               /* +0x24 */
    uint32_t state, fault, refused;                              /* +0x30 */
    float off;                   /* +0x3C mm: table against its plan */
};
__attribute__((section(".telemetry"), used)) volatile struct says tm;
struct mail {                    /* 0x20000180 */
    uint32_t order;              /* +0x00 a new number is a new scan */
    struct protocol wanted;      /* +0x04 kV, mA, turns/s, pitch, from, length */
    float speed;                 /* +0x1C FPGA */
    uint32_t homed, locked, speed_ok, done, trip, taken;         /* +0x20 FPGA */
    uint32_t generator_fault;    /* +0x38 */
    float travel;                /* +0x3C table */
    uint32_t table_state, table_fault;                           /* +0x40 */
};
__attribute__((section(".mail"), used)) volatile struct mail mail;

static struct scan_settings settings;
static struct scan_in in;
static struct scan_out now;
static struct protocol asked = {120, 200, 2, 1.375f, 700, 40};
static uint32_t orders, sent, typed, digits, point, began, counted;       /* counted: views of this scan, or of the last one */
static float value, place;
static char letter;
static const char *const STATE[] = {"idle", "prepares", "waits for rotor, table and tube", "ready", "table runs up", "X-RAYS ON", "runs down", "FAULT"};
static const char *const WHY[] = {"rotor speed", "table", "generator", "X-ray enable of the FPGA", "stop or open chain", "no X-rays came", "protocol out of range", "too long", "busy"};
static const char *const TRIP[] = {"rotor speed", "encoder", "table", "safety chain", "data link", "generator", "backup timer", "miscounted turn"};

static void where(void)
{
    text(STATE[now.state]);
    text(", ");
    tenths(in.speed);
    text(" turns/s, table ");
    tenths(in.travel);
    text(" mm");
    if (counted && now.state != C_PREPARE) {
        char number[7] = {0};
        uint32_t left = counted, n = 6;
        do {
            number[--n] = (char)('0' + left % 10u);
            left /= 10u;
        } while (left && n);
        text(", views ");
        text(number + n);
    }
    text("\r\n");
}
static void word_ends(void)
{
    static const char name[] = "kmrpfl";
    float *const at[] = {&asked.kv, &asked.ma, &asked.turns, &asked.pitch, &asked.from, &asked.length};
    for (uint32_t n = 0; digits && n < 6u; n++) {
        if (letter == name[n]) {
            *at[n] = value;
            typed = 1;
        }
    }
    digits = point = 0;
    value = 0;
}
static void hear(char c)
{
    if (c >= '0' && c <= '9') {
        if (point) {
            value += (float)(c - '0') * place;
            place *= 0.1f;
        } else {
            value = value * 10.0f + (float)(c - '0');
        }
        digits++;
        return;
    }
    if (c == '.') {
        point = 1;
        place = 0.1f;
        return;
    }
    word_ends();
    if (c == '?') {
        where();
    } else if (c == 'x') {
        in.stop = 1;
    } else if (c == '\r' || c == '\n') {
        if (typed) {
            in.wanted = asked;
            orders++;
            typed = 0;
        }
    } else if (c != ' ') {
        letter = c;
    }
}

static void tell(uint32_t state, uint32_t fault, uint32_t refused)       /* what it was before */
{
    if (now.fault & ~fault) {
        text("FAULT:");
        names(now.fault & ~fault, WHY);
        if (in.trip) {
            text("  the FPGA switched off:");
            names(in.trip, TRIP);
        }
    }
    if (now.refused && now.refused != refused) {
        text("refused:");
        names(now.refused, WHY);
    }
    if (now.state != state && now.state != C_FAULT) {
        where();
    }
}

void TIM2_IRQHandler(void)
{
    REG(TIM2 + 0x10u) = 0;
    if (began++ < 5u) {                          /* the inputs are not there yet */
        sent = mail.order;
        return;
    }
    settings = *(const struct scan_settings *)&set;
    in.chain = pin(GPIOC, 4);
    in.generator = pin(GPIOC, 5);
    in.stop = pin(GPIOC, 6);
    in.reset = pin(GPIOC, 7);
    in.xray = pin(GPIOC, 8);
    in.speed = mail.speed;
    in.homed = mail.homed;
    in.locked = mail.locked;
    in.speed_ok = mail.speed_ok;
    in.done = mail.done;
    in.trip = mail.trip;
    in.taken = mail.taken;
    counted = in.taken ? in.taken : now.state == C_PREPARE ? 0u : counted;
    in.generator_fault = mail.generator_fault;
    in.travel = mail.travel;
    in.table_state = mail.table_state;
    in.table_fault = mail.table_fault;
    if (USART(0x1C) & (1u << 5)) {
        hear((char)USART(0x24));
    }
    if (mail.order != sent) {
        sent = mail.order;
        in.wanted = *(const struct protocol *)&mail.wanted;
        orders++;
    }
    in.order = orders;
    const uint32_t state = now.state, fault = now.fault, refused = now.refused;
    scan_step(&in, &now);
    drive(GPIOB, 0, now.prepare);
    drive(GPIOB, 3, now.table_ok);
    drive(GPIOB, 4, now.halt);
    drive(GPIOB, 2, now.start);
    drive(GPIOB, 1, now.arm);
    tm.torque = now.torque;
    tm.speed_set = now.speed_set;
    tm.views = now.views;
    tm.longest = now.longest;
    tm.guards = now.guards;
    tm.clear = now.clear;
    tm.kv = now.kv;
    tm.ma = now.ma;
    tm.table_height = now.table_height;
    tm.table_travel = now.table_travel;
    tm.table_speed = now.table_speed;
    tm.table_order = now.table_order;
    tm.state = now.state;
    tm.fault = now.fault;
    tm.refused = now.refused;
    tm.off = now.off;
    tell(state, fault, refused);
    console_send();
}

int main(void)
{
    clock_80mhz();
    console_start();
    for (uint32_t n = 0; n < 5u; n++) {
        drive(GPIOB, n, 0);
        pin_mode(GPIOB, n, 1, 0);
    }
    for (uint32_t n = 4; n < 9u; n++) {
        pin_mode(GPIOC, n, 0, 0);
    }
    settings = *(const struct scan_settings *)&set;
    scan_init(&settings);
    text("CT scan controller ready\r\n");
    run_1khz();
}
