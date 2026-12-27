/* The shortest one, in C: the output follows the input with a time constant of 0.5 s.   cc lag.c -o lag -lm */
#include <math.h>
#include <stdio.h>
#include <string.h>

int main(void) {
    char word[16];
    double now = 0, until, in, out = 0;
    while (scanf("%15s", word) == 1 && strcmp(word, "stop")) {
        if (!strcmp(word, "step")) {
            if (scanf("%lf %lf", &until, &in) != 2) return 1;
            out = in + (out - in) * exp(-(until - now) / 0.5);
            now = until;
        } else if (scanf("%lf", &in) != 1) return 1;
        printf("%.17g\n", out);
        fflush(stdout);
    }
    return 0;
}
