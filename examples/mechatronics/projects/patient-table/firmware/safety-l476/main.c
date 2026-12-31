/*
 * The safety node on a second STM32L476 (embeddyn example examples/mechatronics/projects/patient-table).
 * What it decides is in safety.c; here are only its pins. It gets nothing from the table controller but two lines and a beat.
 *
 *   PA6/PA7, PB6/PB7   the same motor encoders, on inputs of its own
 *   PC0, PC1           its own potentiometers on the load side: height, travel (0.3 to 3 V over the whole way)
 *   PC4  in            emergency stop chain, 1 = closed: a broken wire stops too
 *   PC5  in            the gantry's heads are out of the way
 *   PC6  in            pad at the front of the tabletop, 1 = pressed
 *   PC7  in            reset
 *   PC8..PC11 in       end switches: low, high, in, out
 *   PC12, PC13 in      the table controller is about to move the lift, the travel
 *   PA8  in            the table controller's sign of life
 *   PB0  out           power for the drives, and current for all brakes
 *   PB1  out           second brake of the lift, 1 opens
 *   PB2  out           X-rays may be switched on
 *   PA2                console, 115200 baud
 */
#include "../common/chip.h"
#include "safety.h"

__attribute__((section(".cal"), used)) volatile struct safety_settings set = {0x45464153u, 0x1FFu, {45.0f, 230.0f}, {1.5f, 4.0f}, {5.0f, 8.0f}};

struct says {                    /* 0x20000100 */
    uint32_t enable, trip;       /* +0x00 */
    float place[2];              /* +0x08 mm: height, travel */
};
__attribute__((section(".telemetry"), used)) volatile struct says tm;

static struct safety_settings settings;
static struct safety_in in;
static struct safety_out now;
static uint32_t began;
static const char *const WHY[] = {"emergency stop", "pad pressed", "too fast", "moves without being told", "motor and table disagree", "end of the way", "table controller is dead", "sensor broken", "gantry in the way"};

void TIM2_IRQHandler(void)
{
    REG(TIM2 + 0x10u) = 0;
    if (began++ < 5u) {                          /* the inputs are not there yet */
        return;
    }
    settings = *(const struct safety_settings *)&set;
    for (int a = 0; a < 2; a++) {
        in.volts[a] = volts((uint32_t)a + 1u);
        in.encoder[a] = encoder(a);
        in.moving[a] = pin(GPIOC, 12u + (uint32_t)a);
    }
    for (uint32_t k = 0; k < 4; k++) {
        in.end[k] = pin(GPIOC, 8u + k);
    }
    in.chain = pin(GPIOC, 4);
    in.clear = pin(GPIOC, 5);
    in.pad = pin(GPIOC, 6);
    in.reset = pin(GPIOC, 7);
    in.beat = pin(GPIOA, 8);
    const uint32_t was = now.trip, on = now.enable;
    safety_step(&in, &now);
    drive(GPIOB, 0, now.enable);
    drive(GPIOB, 1, now.screw_brake);
    drive(GPIOB, 2, now.xray);
    tm.enable = now.enable;
    tm.trip = now.trip;
    tm.place[0] = now.place[0];
    tm.place[1] = now.place[1];
    if (now.trip & ~was) {
        text("STOPPED:");
        names(now.trip & ~was, WHY);
    }
    if (now.enable && !on) {
        text("drives have power\r\n");
    }
    console_send();
}

int main(void)
{
    clock_80mhz();
    console_start();
    for (uint32_t n = 0; n < 3u; n++) {          /* everything off */
        drive(GPIOB, n, 0);
        pin_mode(GPIOB, n, 1, 0);
    }
    pin_mode(GPIOC, 0, 3, 0);
    pin_mode(GPIOC, 1, 3, 0);
    for (uint32_t n = 4; n < 14u; n++) {
        pin_mode(GPIOC, n, 0, 0);
    }
    pin_mode(GPIOA, 8, 0, 0);
    adc_start();
    encoders_start();
    settings = *(const struct safety_settings *)&set;
    safety_init(&settings);
    text("safety node ready\r\n");
    run_1khz();
}
