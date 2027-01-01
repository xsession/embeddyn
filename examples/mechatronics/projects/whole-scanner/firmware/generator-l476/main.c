/*
 * The controller of the CT's X-ray generator on an STM32L476 (embeddyn example examples/mechatronics/projects/ct-scan).
 * What it decides is in generator.c; here are only its pins.
 *
 *   PC0, PC1, PC2      meters: 3 V are 150 kV, 600 mA, 200 turns/s of the anode
 *   PC4  in            prepare, from the scan controller
 *   PC5  in            copy of the X-ray enable line (the line itself goes to the inverter, not through this chip)
 *   PC7  in            reset
 *   PB0  out           turn the anode
 *   PB1  out           ready
 *   PA2                console, 115200 baud
 *
 * The wanted voltage and current, and the set-points of inverter and filament, are at fixed addresses (struct mail, struct says), as
 * the messages of a bus and of two converters would leave them there.
 */
#include "../common/chip.h"
#include "generator.h"

__attribute__((section(".cal"), used)) volatile struct generator_settings set = {0x20564820u, 0xFFu, 0.05f, 0.2f, 3u, 90.0f, 60.0f};

struct says {                    /* 0x20000100 */
    float kv, heating;           /* +0x00 set-points: kV, A */
    uint32_t state, fault, arcs; /* +0x08 */
    float heat;                  /* +0x14 % */
};
__attribute__((section(".telemetry"), used)) volatile struct says tm;
struct mail {                    /* 0x20000180 */
    float kv, ma;                /* +0x00 wanted */
    float heat;                  /* +0x08 % of the anode at the beginning, as the last run left it */
};
__attribute__((section(".mail"), used)) volatile struct mail mail;

static struct generator_settings settings;
static struct generator_in in;
static struct generator_out now;
static uint32_t began;
static const char *const STATE[] = {"standby", "warms up", "ready", "X-RAYS ON", "FAULT"};
static const char *const WHY[] = {"voltage wrong", "current wrong", "too many arcs", "anode too slow", "anode too hot", "VOLTAGE WITHOUT BEING ASKED", "not allowed", "too long"};

void TIM2_IRQHandler(void)
{
    REG(TIM2 + 0x10u) = 0;
    if (began++ < 5u) {                          /* the inputs are not there yet */
        generator_init(&settings, mail.heat);
        return;
    }
    settings = *(const struct generator_settings *)&set;
    in.kv = volts(1) * 50.0f;
    in.ma = volts(2) * 200.0f;
    in.anode = volts(3) * (200.0f / 3.0f);
    in.prepare = pin(GPIOC, 4);
    in.xray = pin(GPIOC, 5);
    in.reset = pin(GPIOC, 7);
    in.kv_wanted = mail.kv;
    in.ma_wanted = mail.ma;
    const uint32_t state = now.state, fault = now.fault, arcs = now.arcs;
    generator_step(&in, &now);
    drive(GPIOB, 0, now.anode);
    drive(GPIOB, 1, now.ready);
    tm.kv = now.kv;
    tm.heating = now.heating;
    tm.state = now.state;
    tm.fault = now.fault;
    tm.arcs = now.arcs;
    tm.heat = now.heat;
    if (now.arcs > arcs) {
        text("the tube has arced\r\n");
    }
    if (now.fault & ~fault) {
        text("FAULT:");
        names(now.fault & ~fault, WHY);
    } else if (now.state != state) {
        text(STATE[now.state]);
        text(", anode heat ");
        tenths(now.heat);
        text(" %\r\n");
    }
    console_send();
}

int main(void)
{
    clock_80mhz();
    console_start();
    for (uint32_t n = 0; n < 2u; n++) {
        drive(GPIOB, n, 0);
        pin_mode(GPIOB, n, 1, 0);
    }
    for (uint32_t n = 0; n < 3u; n++) {
        pin_mode(GPIOC, n, 3, 0);
    }
    for (uint32_t n = 4; n < 8u; n++) {
        pin_mode(GPIOC, n, 0, 0);
    }
    adc_start();
    settings = *(const struct generator_settings *)&set;
    generator_init(&settings, 0.0f);
    text("X-ray generator ready\r\n");
    run_1khz();
}
