/* What the two processors tell each other, in the message RAMs: 32-bit words only, a char of the C28x has 16 bits.
 * `begin` and `end` are written first and last: a reader that finds them different takes the values of the time before. */
#ifndef SHARED_H
#define SHARED_H
#include <stdint.h>

typedef struct {                /* Cortex-M3 to C28x, then IPC flag 1 */
    uint32_t begin;
    int32_t  position[2];       /* counts */
    int32_t  target[2];
    uint32_t speed;             /* profile, counts/s */
    uint32_t acceleration;      /* counts/s^2 */
    uint32_t enabled;           /* bit per axis: the bridge is on */
    uint32_t end;
} Request;

typedef struct {                /* C28x to Cortex-M3 */
    uint32_t begin;             /* the request this answers */
    int32_t  voltage[2];        /* 32767 = full */
    int32_t  demand[2];         /* where the profile is */
    int32_t  error[2];          /* demand - position */
    uint32_t status;            /* bit per axis: target reached; bits 8, 9: following error too large */
    uint32_t end;
} Reply;

#define TICK_HZ 20000
#define FOLLOWING_LIMIT 3000    /* counts */
#ifdef __TMS320C28XX__
#define REQUEST ((volatile Request *)0x3FC00)
#define REPLY ((volatile Reply *)0x3F800)
#else
#define REQUEST ((volatile Request *)0x2007F800)
#define REPLY ((volatile Reply *)0x2007F000)
#endif
#endif
