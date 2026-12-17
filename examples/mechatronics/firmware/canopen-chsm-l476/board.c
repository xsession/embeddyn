#include <string.h>
#include "board.h"
#include "atomic_ops.h"

#define REG(a)          (*(volatile uint32_t *)(a))
#define RCC_AHB2ENR     REG(0x4002104C)
#define RCC_APB1ENR1    REG(0x40021058)
#define GPIOA_MODER     REG(0x48000000)
#define GPIOA_AFRL      REG(0x48000020)
#define GPIOA_AFRH      REG(0x48000024)
#define USART2_CR1      REG(0x40004400)
#define USART2_BRR      REG(0x4000440C)
#define USART2_ISR      REG(0x4000441C)
#define USART2_TDR      REG(0x40004428)
#define SYST_CSR        REG(0xE000E010)
#define SYST_RVR        REG(0xE000E014)

/* bxCAN1 (RM0351 section 55.9) */
#define CAN_MCR         REG(0x40006400)
#define CAN_MSR         REG(0x40006404)
#define CAN_TSR         REG(0x40006408)
#define CAN_RF0R        REG(0x4000640C)
#define CAN_BTR         REG(0x4000641C)
#define CAN_TIR(n)      REG(0x40006580 + 0x10 * (n))
#define CAN_TDTR(n)     REG(0x40006584 + 0x10 * (n))
#define CAN_TDLR(n)     REG(0x40006588 + 0x10 * (n))
#define CAN_TDHR(n)     REG(0x4000658C + 0x10 * (n))
#define CAN_RI0R        REG(0x400065B0)
#define CAN_RDT0R       REG(0x400065B4)
#define CAN_RDL0R       REG(0x400065B8)
#define CAN_RDH0R       REG(0x400065BC)
#define CAN_FMR         REG(0x40006600)
#define CAN_FM1R        REG(0x40006604)
#define CAN_FS1R        REG(0x4000660C)
#define CAN_FFA1R       REG(0x40006614)
#define CAN_FA1R        REG(0x4000661C)
#define CAN_F0R1        REG(0x40006640)
#define CAN_F0R2        REG(0x40006644)

volatile uint32_t board_ms_u32;

void SysTick_Handler(void)
{
    board_ms_u32++;
}

/* ---- the C library's part ---- */

void *memcpy(void *to, const void *from, size_t n)
{
    uint8_t *t = to;
    const uint8_t *f = from;

    while (n--) *t++ = *f++;
    return to;
}

void *memmove(void *to, const void *from, size_t n)
{
    uint8_t *t = to;
    const uint8_t *f = from;

    if (t < f) while (n--) *t++ = *f++;
    else while (n--) t[n] = f[n];
    return to;
}

void *memset(void *to, int value, size_t n)
{
    uint8_t *t = to;

    while (n--) *t++ = (uint8_t)value;
    return to;
}

int memcmp(const void *a, const void *b, size_t n)
{
    const uint8_t *x = a, *y = b;

    for (; n; n--, x++, y++) if (*x != *y) return *x - *y;
    return 0;
}

void *memchr(const void *from, int value, size_t n)
{
    const uint8_t *f = from;

    for (; n; n--, f++) if (*f == (uint8_t)value) return (void *)f;
    return NULL;
}

/* CRF's pools and queues: an interrupt must not come in between. */
bool atomic_compare_exchange_u16(atomic_uint16_t *obj, uint16_t *expected, uint16_t desired)
{
    __asm__ volatile("cpsid i");
    bool same = *obj == *expected;

    if (same) *obj = desired;
    else *expected = *obj;
    __asm__ volatile("cpsie i");
    return same;
}

uint16_t atomic_fetch_add_u16(atomic_uint16_t *obj, uint16_t value)
{
    __asm__ volatile("cpsid i");
    uint16_t old = *obj;

    *obj = (uint16_t)(old + value);
    __asm__ volatile("cpsie i");
    return old;
}

size_t strlen(const char *text)
{
    size_t n = 0;

    while (text[n]) n++;
    return n;
}

/* ---- text ---- */

void board_put(const char *text)
{
    while (*text)
    {
        while (!(USART2_ISR & (1u << 7))) {}
        USART2_TDR = (uint8_t)*text++;
    }
}

void board_number(int32_t n)
{
    char text[12], *p = text + sizeof text - 1;
    uint32_t u = (n < 0) ? (uint32_t)-n : (uint32_t)n;

    *p = 0;
    do { *--p = (char)('0' + u % 10); u /= 10; } while (u);
    if (n < 0) *--p = '-';
    board_put(p);
}

void board_hex(uint32_t n, uint8_t digits)
{
    char text[9];

    text[digits] = 0;
    while (digits--) { text[digits] = "0123456789ABCDEF"[n & 0xF]; n >>= 4; }
    board_put(text);
}

/* ---- CAN ---- */

typedef struct {uint32_t tir, tdtr, tdlr, tdhr;} out_tst;

static out_tst      waiting_ast[64];
static uint8_t      head_u8, tail_u8;
static bool         can_b;
static void         (*tell_pft)(const cevent_tst *e_pst);

static void flush(void)
{
    while (can_b && (head_u8 != tail_u8))
    {
        uint32_t tsr = CAN_TSR;
        int box = (tsr & (1u << 26)) ? 0 : (tsr & (1u << 27)) ? 1 : (tsr & (1u << 28)) ? 2 : -1;
        out_tst *o = &waiting_ast[tail_u8];

        if (box < 0) return;
        CAN_TDTR(box) = o->tdtr;
        CAN_TDLR(box) = o->tdlr;
        CAN_TDHR(box) = o->tdhr;
        CAN_TIR(box) = o->tir;
        tail_u8 = (uint8_t)((tail_u8 + 1) % 64);
    }
}

static void node_send(chsm_tst *self, const cevent_tst *e_pst)
{
    (void)self;
    if (SIG_CAN_FRAME == e_pst->sig)
    {
        const can_frame_tst *f = (const can_frame_tst *)e_pst;
        uint8_t next = (uint8_t)((head_u8 + 1) % 64);

        if (next != tail_u8)        /* full: the frame is lost, as on a bus that is too busy */
        {
            waiting_ast[head_u8] = (out_tst){(uint32_t)co_frame_id(f) << 21 | (co_frame_rtr(f) ? 2u : 0) | 1u, co_frame_dlc(f),
                                             f->mdl_un.all_u32, f->mdh_un.all_u32};
            head_u8 = next;
        }
        CRF_GC(e_pst);
        flush();
        return;
    }
    if (tell_pft) tell_pft(e_pst);
}

void board_attach(co_node_tst *node, void (*tell)(const cevent_tst *e_pst))
{
    node->super.send = node_send;
    tell_pft = tell;
}

static void can_init(void)
{
    CAN_MCR = 1u;                                           /* INRQ, out of sleep */
    for (uint32_t i = 0; !(CAN_MSR & 1u); i++) if (i > 100000) return;
    CAN_BTR = (0u << 24) | (0u << 20) | (5u << 16) | 0u;    /* 4 MHz: 8 time quanta, 500 kbit/s */
    CAN_FMR |= 1u;
    CAN_FM1R &= ~1u;                                        /* bank 0: mask, all frames into FIFO 0 */
    CAN_FS1R |= 1u;
    CAN_FFA1R &= ~1u;
    CAN_F0R1 = 0;
    CAN_F0R2 = 0;
    CAN_FA1R |= 1u;
    CAN_FMR &= ~1u;
    CAN_MCR &= ~1u;
    for (uint32_t i = 0; CAN_MSR & 1u; i++) if (i > 100000) return;
    can_b = true;
}

void board_init(void)
{
    RCC_AHB2ENR |= 1u;                                      /* GPIOA */
    RCC_APB1ENR1 |= (1u << 17) | (1u << 25);                /* USART2, CAN1 */
    GPIOA_MODER = (GPIOA_MODER & ~((3u << 4) | (3u << 22) | (3u << 24))) | (2u << 4) | (2u << 22) | (2u << 24);
    GPIOA_AFRL = (GPIOA_AFRL & ~(0xFu << 8)) | (7u << 8);   /* PA2 USART2 TX */
    GPIOA_AFRH = (GPIOA_AFRH & ~(0xFFu << 12)) | (0x99u << 12);     /* PA11, PA12 CAN1 */
    USART2_BRR = 35;                                        /* 4 MHz / 115200 */
    USART2_CR1 = (1u << 3) | 1u;
    SYST_RVR = 4000 - 1;                                    /* 1 ms */
    SYST_CSR = 7;
    can_init();
}

void board_run(co_node_tst *node, void (*every_ms)(void))
{
    static const cevent_tst tick_st = {.sig = SIG_SYS_TICK_1ms};
    uint32_t                done_u32 = board_ms_u32;

    for (;;)
    {
        while (can_b && (CAN_RF0R & 3u))
        {
            can_frame_tst f = {.super.sig = SIG_CAN_FRAME};
            uint32_t      rir = CAN_RI0R;

            f.header_un = CAN_HDR((uint16_t)(rir >> 21), (rir >> 1) & 1u, (uint8_t)(CAN_RDT0R & 0xFu));
            f.mdl_un.all_u32 = CAN_RDL0R;
            f.mdh_un.all_u32 = CAN_RDH0R;
            CAN_RF0R |= 1u << 5;                            /* release */
            if (!(rir & 4u)) chsm_dispatch(&node->super, &f.super);     /* 29 bit frames are not CANopen */
        }
        while (done_u32 != board_ms_u32)
        {
            done_u32++;
            chsm_dispatch(&node->super, &tick_st);
            if (every_ms) every_ms();
        }
        flush();
    }
}
