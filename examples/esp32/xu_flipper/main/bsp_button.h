#pragma once

#include <stdbool.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef enum {
    BSP_KEY_NONE       = 0,
    BSP_KEY_UP_SHORT   = 1,
    BSP_KEY_DOWN_SHORT = 2,
    BSP_KEY_OK_SHORT   = 3,
    BSP_KEY_UP_LONG    = 4,
    BSP_KEY_DOWN_LONG  = 5,
    BSP_KEY_OK_LONG    = 6, /* BACK / HOME */
    BSP_KEY_OK_DOUBLE  = 7, /* Quick action */
} bsp_key_event_t;

bool bsp_button_init(void);
int bsp_button_poll(void);
void bsp_button_inject(int key_event);
int bsp_button_raw_mv(void);
int bsp_button_raw_state(void);

#ifdef __cplusplus
}
#endif
