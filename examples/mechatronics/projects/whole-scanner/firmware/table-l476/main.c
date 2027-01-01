/*
 * The patient table's controller on an STM32L476 (embeddyn example examples/mechatronics/projects/patient-table).
 * What it decides is in table.c; here are only its pins.
 *
 *   PA6/PA7, PB6/PB7   encoders of the lift's and the travel's motor
 *   PC0                load cell, 0.3 V empty, 2.7 V at 300 kg
 *   PC4  in            the safety node lets the drives run
 *   PC5  in            the gantry's heads are out of the way
 *   PC6, PC7  in       stop, reset
 *   PB0, PB1  out      brakes of the lift's motor and of the travel: 1 opens
 *   PB10, PB11 out     to the safety node: the lift, the travel is about to move
 *   PB12 out           sign of life, changes every 5 ms
 *   PA2/PA3            console, 115200 baud: "h650 t1200 v150" and Enter; "x" stops; "?" tells where it is
 *
 * The two scales on the load side, the orders of the scanner and the torque set-points go through registers at fixed
 * addresses (struct mail, struct says), as the messages of a scale, of the scanner and of the drives would.
 */
#include "../common/chip.h"
#include "table.h"

#define ALL 0x3FFu
__attribute__((section(".cal"), used)) volatile struct table_settings set = {0x4C424154u, ALL, 1u, 5.0f, 800.0f, 232.0f};

struct says {                    /* 0x20000100 */
    float torque[2];             /* +0x00 N m: lift, travel */
    float place[2];              /* +0x08 mm: height, travel */
    uint32_t state, fault, refused;      /* +0x10 */
    float drift;                 /* +0x1C mm since the brakes closed */
};
__attribute__((section(".telemetry"), used)) volatile struct says tm;
struct mail {                    /* 0x20000180 */
    uint32_t order;              /* +0x00 a new number is a new order */
    float target[2];             /* +0x04 mm: height, travel */
    float speed;                 /* +0x0C mm/s of the travel */
    float place[2];              /* +0x10 mm: the scales */
};
__attribute__((section(".mail"), used)) volatile struct mail mail;

static struct table_settings settings;
static struct table_in in;
static struct table_out now;
static uint32_t orders, typed, sent, digits, began;
static float asked[3], value;
static char letter;
static const char *const STATE[] = {"start", "at rest", "tests its brake", "opens the brakes", "moves", "settles", "closes the brakes", "checks the brakes", "FAULT"};
static const char *const WHY[] = {"does not follow", "scale and motor disagree", "BRAKE DOES NOT HOLD, the motor does", "SECOND BRAKE DOES NOT HOLD", "too heavy", "beyond the end", "motor stalls",
                                  "safety node or stop", "does not arrive", "gantry in the way", "not at rest"};

static void where(void)
{
    text("height ");
    tenths(now.place[0]);
    text(" travel ");
    tenths(now.place[1]);
    text(" mm, ");
    text(STATE[now.state]);
    text("\r\n");
}

static void word_ends(void)
{
    if (digits && letter == 'h') {
        asked[0] = value;
        typed = 1;
    } else if (digits && letter == 't') {
        asked[1] = value;
        typed = 1;
    } else if (digits && letter == 'v') {
        asked[2] = value;
    }
    digits = 0;
    value = 0;
}

static void hear(char c)
{
    if (c >= '0' && c <= '9') {
        value = value * 10.0f + (float)(c - '0');
        digits++;
        return;
    }
    if (c != ' ' && c != '\r' && c != '\n') {
        word_ends();
        letter = c;
        if (c == 'x') {
            in.stop = 1;
        } else if (c == '?') {
            where();
        }
        return;
    }
    word_ends();
    if (c != ' ' && typed) {
        in.target[0] = asked[0];
        in.target[1] = asked[1];
        in.speed = asked[2];
        orders++;
        typed = 0;
    }
}

static void tell(uint32_t state, uint32_t fault, uint32_t refused)       /* what it was before */
{
    if (now.fault & ~fault) {
        text("FAULT:");
        names(now.fault & ~fault, WHY);
    }
    if (now.refused && now.refused != refused) {
        text("refused:");
        names(now.refused, WHY);
    }
    if (now.state != state && (now.state == T_HOLD || now.state == T_MOVE)) {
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
    settings = *(const struct table_settings *)&set;
    for (int a = 0; a < AXES; a++) {
        in.encoder[a] = encoder(a);
        in.place[a] = mail.place[a];
    }
    in.load = (volts(1) - 0.3f) * (300.0f / 2.4f);
    in.safe = pin(GPIOC, 4);
    in.clear = pin(GPIOC, 5);
    in.stop = pin(GPIOC, 6);
    in.reset = pin(GPIOC, 7);
    if (USART(0x1C) & (1u << 5)) {
        hear((char)USART(0x24));
    }
    if (!typed && now.state <= T_HOLD) {         /* what is not typed stays as it is */
        asked[0] = now.place[0];
        asked[1] = now.place[1];
    }
    if (mail.order != sent) {
        sent = mail.order;
        in.target[0] = mail.target[0];
        in.target[1] = mail.target[1];
        in.speed = mail.speed;
        orders++;
    }
    in.order = orders;
    const uint32_t state = now.state, fault = now.fault, refused = now.refused;
    table_step(&in, &now);
    drive(GPIOB, 0, now.brake[0]);
    drive(GPIOB, 1, now.brake[1]);
    drive(GPIOB, 10, now.moving[0]);
    drive(GPIOB, 11, now.moving[1]);
    drive(GPIOB, 12, now.beat);
    tm.torque[0] = now.torque[0];
    tm.torque[1] = now.torque[1];
    tm.place[0] = now.place[0];
    tm.place[1] = now.place[1];
    tm.state = now.state;
    tm.fault = now.fault;
    tm.refused = now.refused;
    tm.drift = now.drift;
    tell(state, fault, refused);
    console_send();
}

int main(void)
{
    clock_80mhz();
    console_start();
    for (uint32_t n = 0; n < 13u; n++) {
        if (n < 2u || n > 9u) {
            drive(GPIOB, n, 0);
            pin_mode(GPIOB, n, 1, 0);
        }
    }
    pin_mode(GPIOC, 0, 3, 0);
    for (uint32_t n = 4; n < 8u; n++) {
        pin_mode(GPIOC, n, 0, 0);
    }
    adc_start();
    encoders_start();
    settings = *(const struct table_settings *)&set;
    table_init(&settings);
    asked[2] = 100.0f;
    text("patient table ready\r\n");
    run_1khz();
}
