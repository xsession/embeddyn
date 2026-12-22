/* Servo control on the C28x: two axes, 20 kHz, once for every request of the Cortex-M3 (IPC flag 1).
 * Profile, position and speed controller with feed-forward; everything in counts and ticks, so no constant depends on
 * how fast the FPGA's clock really runs. */
#include <math.h>
#include <stdlib.h>
#include "../shared.h"

#define REG16(a) (*(volatile uint16_t *)(a))
#define REG32(a) (*(volatile uint32_t *)(a))
#define MTOCIPCACK REG32(0x4E06)
#define PIECTRL REG16(0x0CE0)
#define PIEACK REG16(0x0CE1)
#define PIEIER11 REG16(0x0CF6)
#define VECTOR_11_1 REG32(0x0DE0)
#define WDCR REG16(0x7029)
#define GPADIR REG32(0x5F8A)
#define GPATOGGLE REG32(0x5FC6)
#define WATCHDOG_PIN (1UL << 11)
extern __cregister volatile unsigned int IER;

/* The motor: full voltage gives 25 counts a tick after a while, time constant 200 ticks (500 mm/s, 10 ms, 1 um). */
#define FULL_SPEED 25.0f
#define TIME_CONSTANT 200.0f
#define KP_POSITION 0.004f
#define KP_SPEED 0.2f
#define KI_SPEED 0.001f
#define SPEED_FILTER 0.1f

typedef struct {
    int32_t demand, last;       /* counts */
    float fraction, velocity;   /* of the demand */
    float measured, integral;
    int16_t running, tripped;
} Axis;

static Axis axes[2];
volatile uint32_t cycles;

static float limit(float value, float bound)
{
    return value > bound ? bound : value < -bound ? -bound : value;
}

/* One tick of a profile with limited speed and acceleration; returns the change of speed. */
static float profile(Axis *axis, int32_t target, float speed, float acceleration)
{
    float distance = (float)(target - axis->demand) - axis->fraction;
    float before = axis->velocity;
    float wanted = sqrtf(2.0f * acceleration * fabsf(distance));
    if(fabsf(distance) < 1.0f && fabsf(before) <= 0.25f) {
        axis->demand = target;
        axis->fraction = axis->velocity = 0.0f;
        return 0.0f;
    }
    if(wanted > speed) {
        wanted = speed;
    }
    axis->velocity += limit((distance < 0.0f ? -wanted : wanted) - before, acceleration);
    axis->fraction += axis->velocity;
    distance = floorf(axis->fraction);
    axis->demand += (int32_t)distance;
    axis->fraction -= distance;
    return axis->velocity - before;
}

static float control(Axis *axis, int32_t position, int32_t target, float speed, float acceleration, int enabled)
{
    float moved = (float)(position - axis->last), change, error, u;
    axis->last = position;
    axis->measured += SPEED_FILTER * (moved - axis->measured);
    if(!enabled || !axis->running) {            /* follow the shaft, so that switching on does not jerk */
        axis->running = enabled;
        axis->tripped = 0;
        axis->demand = position;
        axis->fraction = axis->velocity = axis->integral = 0.0f;
        return 0.0f;
    }
    change = profile(axis, target, speed, acceleration);
    if(axis->demand - position > FOLLOWING_LIMIT || position - axis->demand > FOLLOWING_LIMIT) {
        axis->tripped = 1;
    }
    error = (float)(axis->demand - position) + axis->fraction;
    error = axis->velocity + KP_POSITION * error - axis->measured;
    u = (axis->velocity + TIME_CONSTANT * change) / FULL_SPEED + KP_SPEED * error + axis->integral;
    if(fabsf(u) < 0.9f) {                       /* no wind-up while the bridge is at its limit */
        axis->integral += KI_SPEED * error;
    }
    return limit(u, 0.95f);
}

__interrupt void request_isr(void)
{
    static uint16_t divider;
    uint32_t begin = REQUEST->begin, status = 0;
    uint16_t i;
    if(begin == REQUEST->end) {
        float speed = (float)REQUEST->speed / TICK_HZ;
        float acceleration = (float)REQUEST->acceleration / ((float)TICK_HZ * TICK_HZ);
        REPLY->begin = begin;
        for(i = 0; i < 2; i++) {
            int32_t position = REQUEST->position[i], target = REQUEST->target[i];
            float u = control(&axes[i], position, target, speed, acceleration, (REQUEST->enabled >> i) & 1);
            REPLY->voltage[i] = axes[i].tripped ? 0 : (int32_t)(u * 32767.0f);
            REPLY->demand[i] = axes[i].demand;
            REPLY->error[i] = axes[i].demand - position;
            if(axes[i].running && axes[i].demand == target && labs(target - position) < 20) {
                status |= 1UL << i;
            }
            if(axes[i].tripped) {
                status |= 0x100UL << i;
            }
        }
        REPLY->status = status;
        REPLY->end = begin;
        cycles++;
        if(++divider == 8) {                    /* the FPGA watches this line */
            divider = 0;
            GPATOGGLE = WATCHDOG_PIN;
        }
    }
    MTOCIPCACK = 1;
    PIEACK = 1U << 10;
}

void main(void)
{
    __asm(" SETC INTM");
    __asm(" EALLOW");
    WDCR = 0x68;
    GPADIR |= WATCHDOG_PIN;
    VECTOR_11_1 = (uint32_t)&request_isr;
    __asm(" EDIS");
    PIEIER11 = 1;
    PIECTRL |= 1;
    IER |= 1U << 10;
    __asm(" CLRC INTM");
    for(;;) {
        __asm(" NOP");
    }
}
