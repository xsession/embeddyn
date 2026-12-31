/* The Nucleo-F446RE with a CNC shield (uno_map.h of grblHAL), and one or two drivers more for the axes that turn the table: they are
   wired to the morpho connector. The end switches stay those of x, y and z: the turning axes stand at their zero when they are switched on. */
#pragma push_macro("N_ABC_MOTORS")
#undef N_ABC_MOTORS
#define N_ABC_MOTORS 0                 /* the shield has three; the others follow here */
#include "uno_map.h"
#pragma pop_macro("N_ABC_MOTORS")

#if N_ABC_MOTORS > 2
#error "Axis configuration is not supported!"
#endif

#if N_ABC_MOTORS > 0
#define M3_AVAILABLE
#define M3_STEP_PORT            GPIOC
#define M3_STEP_PIN             8
#define M3_DIRECTION_PORT       GPIOC
#define M3_DIRECTION_PIN        9
#endif

#if N_ABC_MOTORS == 2
#define M4_AVAILABLE
#define M4_STEP_PORT            GPIOC
#define M4_STEP_PIN             10
#define M4_DIRECTION_PORT       GPIOC
#define M4_DIRECTION_PIN        11
#endif
