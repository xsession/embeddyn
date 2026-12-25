/* Two tasks and an interrupt under FreeRTOS, for the timeline of the Lab's Performance workspace.
 * "sample" wakes every 10 ms, makes a block of numbers and sends it; "filter" waits for blocks and works on them;
 * TIM2 interrupts every 2.5 ms; the idle task sleeps. */
#include "FreeRTOS.h"
#include "task.h"
#include "queue.h"

#define RCC_APB1ENR1 (*(volatile uint32_t *)0x40021058)
#define TIM2_CR1     (*(volatile uint32_t *)0x40000000)
#define TIM2_DIER    (*(volatile uint32_t *)0x4000000C)
#define TIM2_SR      (*(volatile uint32_t *)0x40000010)
#define TIM2_PSC     (*(volatile uint32_t *)0x40000028)
#define TIM2_ARR     (*(volatile uint32_t *)0x4000002C)
#define NVIC_ISER0   (*(volatile uint32_t *)0xE000E100)
#define NVIC_IPR7    (*(volatile uint32_t *)0xE000E41C)

#define TAPS 16

static QueueHandle_t blocks;
static int32_t window[TAPS];
volatile int32_t filtered;
volatile uint32_t interrupts_seen;

__attribute__((noinline)) static uint32_t noise(uint32_t seed)
{
    return seed * 1103515245u + 12345u;
}

__attribute__((noinline)) static int32_t convolve(const int32_t *values)
{
    int32_t sum = 0;
    for (int i = 0; i < TAPS; i++) {
        sum += values[i] * (i + 1);
    }
    return sum / TAPS;
}

static void sample_task(void *unused)
{
    (void)unused;
    TickType_t woken = xTaskGetTickCount();
    uint32_t seed = 1;
    for (;;) {
        for (int i = 0; i < 4; i++) {
            seed = noise(seed);
            xQueueSend(blocks, &seed, portMAX_DELAY);
        }
        vTaskDelayUntil(&woken, 10);
    }
}

static void filter_task(void *unused)
{
    (void)unused;
    uint32_t value;
    for (unsigned n = 0;; n++) {
        xQueueReceive(blocks, &value, portMAX_DELAY);
        window[n % TAPS] = (int32_t)(value >> 16);
        for (int i = 0; i < 20; i++) {
            filtered = convolve(window);
        }
    }
}

void TIM2_IRQHandler(void)
{
    TIM2_SR = 0;
    interrupts_seen++;
}

void vApplicationIdleHook(void)
{
    __asm volatile ("wfi");
}

int main(void)
{
    RCC_APB1ENR1 |= 1;
    TIM2_PSC = 0;
    TIM2_ARR = CORE_CLOCK_HZ / 400 - 1;
    TIM2_DIER = 1;
    NVIC_IPR7 = 6u << 4;
    NVIC_ISER0 = 1u << 28;
    TIM2_CR1 = 1;
    blocks = xQueueCreate(4, sizeof(uint32_t));
    xTaskCreate(sample_task, "sample", 128, 0, 2, 0);
    xTaskCreate(filter_task, "filter", 128, 0, 1, 0);
    vTaskStartScheduler();
    for (;;) {
    }
}
