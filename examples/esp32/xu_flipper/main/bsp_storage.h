#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

bool bsp_storage_init(void);
bool bsp_storage_ready(void);
void bsp_storage_stats(size_t *total_out, size_t *used_out);

/* Lists files under /storage (relative names without "/storage/" prefix, separated by '\n'). */
int bsp_storage_list(const char *prefix, char *out, size_t cap);
int bsp_storage_read(const char *rel_path, char *out, size_t cap);
bool bsp_storage_write(const char *rel_path, const char *data, size_t len);
bool bsp_storage_delete(const char *rel_path);

/* NVS persistent OS settings */
int bsp_nvs_get_int(const char *key, int def_val);
void bsp_nvs_set_int(const char *key, int val);

#ifdef __cplusplus
}
#endif
