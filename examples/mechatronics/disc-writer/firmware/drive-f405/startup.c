/* Cortex-M4 start-up of the disc writer: vectors up to USART1's, the floating-point unit, .data and .bss. */
#include <stdint.h>

extern uint32_t _estack, _sidata, _sdata, _edata, _sbss, _ebss;
int main(void);
void USART1_IRQHandler(void);
void TIM2_IRQHandler(void);

void Reset_Handler(void)
{
    *(volatile uint32_t *)0xE000ED88 |= 0xFu << 20;       /* CPACR: the FPU is ours */
    __asm volatile("dsb\n isb");
    uint32_t *src = &_sidata, *dst = &_sdata;
    while (dst < &_edata)
        *dst++ = *src++;
    for (dst = &_sbss; dst < &_ebss;)
        *dst++ = 0;
    main();
    for (;;) { }
}

void Fault_Handler(void)                                  /* motor and laser off, whatever happened */
{
    for (uint32_t k = 0; k < 4; k++)
        ((volatile uint32_t *)0x40000434)[k] = 0;
    for (;;) { }
}

#define FIRST_IRQ 16
__attribute__((section(".vectors"), used)) void (*const vectors[FIRST_IRQ + 38])(void) = {
    (void (*)(void))(uintptr_t)&_estack, Reset_Handler,
    Fault_Handler, Fault_Handler, Fault_Handler, Fault_Handler, Fault_Handler, 0, 0, 0, 0,
    Fault_Handler, Fault_Handler, 0, Fault_Handler, Fault_Handler,
    [FIRST_IRQ + 28] = TIM2_IRQHandler,
    [FIRST_IRQ + 37] = USART1_IRQHandler,
};
