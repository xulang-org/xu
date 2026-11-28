#pragma once

#include <stdbool.h>

#ifdef __cplusplus
extern "C" {
#endif

bool bsp_battery_init(void);
bool bsp_battery_available(void);
/* Reads cached or fresh battery voltage (mV) and SoC (0..100, or -1 if unknown). */
bool bsp_battery_read(int *mv_out, int *pct_out);
int bsp_battery_mv(void);
int bsp_battery_pct(void);

#ifdef __cplusplus
}
#endif
