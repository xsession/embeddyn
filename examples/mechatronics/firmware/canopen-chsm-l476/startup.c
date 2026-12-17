#include <stdint.h>

extern uint32_t _sidata, _sdata, _edata, _sbss, _ebss, _estack;
int main(void);

void Reset_Handler(void)
{
    *(volatile uint32_t *)0xE000ED88 |= 0xFU << 20;             /* CPACR: the floating-point unit on */
    __asm__ volatile("dsb\n\tisb");
    uint32_t *src = &_sidata;
    for (uint32_t *dst = &_sdata; dst < &_edata;) {
        *dst++ = *src++;
    }
    for (uint32_t *dst = &_sbss; dst < &_ebss;) {
        *dst++ = 0;
    }
    main();
    for (;;) {
    }
}

static void Default_Handler(void)
{
    for (;;) {
    }
}

void SysTick_Handler(void);

__attribute__((section(".isr_vector"), used))
const void *const vectors[16] = {
    [0] = &_estack,
    [1] = Reset_Handler,
    [2 ... 14] = Default_Handler,
    [15] = SysTick_Handler,
};
