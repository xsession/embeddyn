/* CH32V003 (QingKe V2A, RV32EC) start-up: the vector table at 0 (entry 0 jumps to the reset code, the others hold
 * handler addresses: mtvec mode 3), stack and global pointer, .data and .bss, then main(). Interrupt n uses entry
 * n: 12 is SysTick. */
    .section .vectors, "ax"
    .option push
    .option norvc
    .globl vectors
vectors:
    j reset
    .word 0
    .word default_handler               /* 2 NMI */
    .word default_handler               /* 3 HardFault */
    .rept 8
    .word 0
    .endr
    .word SysTick_Handler               /* 12 */
    .word 0
    .word default_handler               /* 14 SW */
    .word 0
    .rept 23
    .word default_handler               /* 16-38 the peripherals */
    .endr
    .option pop

    .text
    .weak SysTick_Handler
    .set SysTick_Handler, default_handler
default_handler:
    j default_handler

reset:
    .option push
    .option norelax
    la gp, __global_pointer$
    .option pop
    la sp, _estack
    la a0, _sidata
    la a1, _sdata
    la a2, _edata
1:  bgeu a1, a2, 2f
    lw t0, 0(a0)
    sw t0, 0(a1)
    addi a0, a0, 4
    addi a1, a1, 4
    j 1b
2:  la a1, _sbss
    la a2, _ebss
3:  bgeu a1, a2, 4f
    sw zero, 0(a1)
    addi a1, a1, 4
    j 3b
4:  la t0, vectors
    ori t0, t0, 3                       /* vectored, table of addresses */
    csrw mtvec, t0
    li t0, 0x88                         /* MIE and MPIE */
    csrs mstatus, t0
    call main
5:  j 5b
