#ifndef STRING_H
#define STRING_H
#include <stddef.h>
/* This program needs no C library: what its sources use of one is in board.c. */
void *memcpy(void *to, const void *from, size_t n);
void *memmove(void *to, const void *from, size_t n);
void *memset(void *to, int value, size_t n);
void *memchr(const void *from, int value, size_t n);
int   memcmp(const void *a, const void *b, size_t n);
size_t strlen(const char *text);
#endif
