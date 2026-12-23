/* Test firmware of the variable watch (test_variable_watch.py), for a Cortex-M3 with flash at 0x08000000 and RAM at 0x20000000:
 * arm-none-eabi-gcc -mcpu=cortex-m3 -mthumb -O1 -g -ffile-prefix-map=$PWD=. -ffreestanding -nostdlib -T watched.ld watched.c -o watched.elf */
#include <stdbool.h>
#include <stdint.h>

typedef enum { IDLE, RAMP = 2, HOLD } phase_t;
typedef struct { float kp, ki; int16_t limit[3]; struct { uint8_t a : 3, b : 5; } bits; } gains_t;

volatile uint32_t ticks;
volatile int32_t position = -5;
volatile float speed;
volatile double precise = 1.5;
volatile phase_t phase = RAMP;
volatile bool on = true;
volatile gains_t pid = {1.25f, 0.5f, {1, -2, 3}, {5, 17}};
volatile int64_t big = -3;
volatile uint16_t grid[2][3] = {{1, 2, 3}, {4, 5, 6}};
static volatile uint8_t hidden = 7;
volatile uint8_t *volatile where = &hidden;
const uint32_t version = 0x102;
const float steps[4] = {0.0f, 1.25f, -2.5f, 100.0f};

extern uint32_t _estack, _sidata, _sdata, _edata, _sbss, _ebss;

static void count(void) { static volatile uint32_t calls; calls++; hidden++; }

void reset(void) {
    for (uint32_t *from = &_sidata, *to = &_sdata; to < &_edata;) *to++ = *from++;
    for (uint32_t *to = &_sbss; to < &_ebss;) *to++ = 0;
    for (;;)
        if ((++ticks & 0xffff) == 0) { position++; speed = steps[position & 3]; count(); }
}

__attribute__((section(".vectors"), used)) const void *vectors[] = {&_estack, (void *)reset};
