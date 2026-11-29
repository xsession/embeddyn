/* RL78/G13 start-up: the reset vector, the option bytes (watchdog off, LVD off, 32 MHz high-speed on-chip
 * oscillator, on-chip debugging allowed), .data from flash (through ES = 0), .bss cleared, then main(). */
    .section .vec,"a"
    .short  _start

    .section .option_bytes,"a"
    .byte   0xEF, 0xFF, 0xE8, 0x85              /* 0xC0 WDT off; 0xC1 LVD off; 0xC2 HOCO 32 MHz; 0xC3 OCD on */
    .byte   0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00    /* 0xC4 security ID */

    .text
    .global _start
_start:
    movw    sp, #%lo16(__stack)
    mov     es, #0
    movw    de, #%lo16(__data_load)
    movw    hl, #%lo16(__data_start)
1:  movw    ax, hl
    cmpw    ax, #%lo16(__data_end)
    bz      $2f
    mov     a, es:[de]
    mov     [hl], a
    incw    de
    incw    hl
    br      $1b
2:  movw    hl, #%lo16(__bss_start)
3:  movw    ax, hl
    cmpw    ax, #%lo16(__bss_end)
    bz      $4f
    clrb    a
    mov     [hl], a
    incw    hl
    br      $3b
4:  call    !!_main
5:  br      $5b
