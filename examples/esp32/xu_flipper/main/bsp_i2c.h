#pragma once

#include <stdbool.h>
#include <stdint.h>
#include "driver/i2c_master.h"

#ifdef __cplusplus
extern "C" {
#endif

bool bsp_i2c_init(void);
i2c_master_bus_handle_t bsp_i2c_bus(void);
int bsp_i2c_scan(uint8_t *addrs_out, int max_addrs);
int bsp_i2c_device_count(void);
bool bsp_i2c_has_addr(uint8_t addr7);

#ifdef __cplusplus
}
#endif
