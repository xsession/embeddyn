/* A made-up test firmware: counts quadrature A/B (PA0, PA1) in the EXTI0/EXTI1 interrupts (test_encoders.py). */
#include <stdint.h>
#define R(a) (*(volatile uint32_t *)(a))
volatile int32_t enc_count;
volatile uint32_t enc_edges, enc_errors;
static uint32_t last;
static const uint8_t ORDER[4] = {3, 2, 0, 1};      /* (A<<1|B) -> place in the forward sequence (1,0)(1,1)(0,1)(0,0) */

static void edge(void)
{
	R(0x40013C14) = 3;                               /* EXTI PR: clear lines 0 and 1 */
	uint32_t idr = R(0x40020010);
	uint32_t now = ((idr & 1) << 1) | ((idr >> 1) & 1);
	uint32_t diff = (ORDER[now] - ORDER[last]) & 3;
	if (diff == 1) enc_count++;
	else if (diff == 3) enc_count--;
	else if (diff == 2) enc_errors++;
	last = now;
	enc_edges++;
}
void EXTI0_IRQHandler(void) { edge(); }
void EXTI1_IRQHandler(void) { edge(); }

int main(void)
{
	R(0x40013808) = 0;                               /* SYSCFG EXTICR1: lines 0, 1 from port A */
	R(0x40013C08) = 3; R(0x40013C0C) = 3;            /* rising and falling */
	R(0x40013C00) = 3;                               /* unmask */
	uint32_t idr = R(0x40020010);
	last = ((idr & 1) << 1) | ((idr >> 1) & 1);
	R(0xE000E100) = (1u << 6) | (1u << 7);           /* NVIC: EXTI0, EXTI1 */
	for (;;) { }
}

extern uint32_t _estack;
void Reset_Handler(void) { main(); }
void Default_Handler(void) { for (;;) { } }
__attribute__((section(".vectors"))) const void *vectors[16 + 8] = {
	&_estack, Reset_Handler, Default_Handler, Default_Handler,
	[16 + 6] = EXTI0_IRQHandler, [16 + 7] = EXTI1_IRQHandler,
};
