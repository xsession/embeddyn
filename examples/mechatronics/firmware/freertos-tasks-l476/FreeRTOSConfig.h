#pragma once
#include <stdint.h>
/* The Renode platform counts its timers at 80 MHz. On a real board without a clock setup it is 4 MHz:
 * make CLOCK=4000000 */
#ifndef CORE_CLOCK_HZ
#define CORE_CLOCK_HZ                   80000000u
#endif
#define configCPU_CLOCK_HZ              CORE_CLOCK_HZ
#define configTICK_RATE_HZ              1000
#define configUSE_PREEMPTION            1
#define configUSE_IDLE_HOOK             1
#define configUSE_TICK_HOOK             0
#define configMAX_PRIORITIES            4
#define configMINIMAL_STACK_SIZE        128
#define configTOTAL_HEAP_SIZE           (8 * 1024)
#define configMAX_TASK_NAME_LEN         16
#define configUSE_16_BIT_TICKS          0
#define configUSE_TRACE_FACILITY        0
#define configSUPPORT_DYNAMIC_ALLOCATION 1
#define configPRIO_BITS                 4
#define configKERNEL_INTERRUPT_PRIORITY         (15 << 4)
#define configMAX_SYSCALL_INTERRUPT_PRIORITY    (5 << 4)
#define INCLUDE_vTaskDelay              1
#define INCLUDE_vTaskDelayUntil         1
#define vPortSVCHandler     SVC_Handler
#define xPortPendSVHandler  PendSV_Handler
#define xPortSysTickHandler SysTick_Handler
