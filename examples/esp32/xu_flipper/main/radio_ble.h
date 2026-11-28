#pragma once

#include <stdbool.h>
#include <stdint.h>
#include "esp_gap_ble_api.h"

#ifdef __cplusplus
extern "C" {
#endif

#define RADIO_BLE_MAX_DEVS 24

typedef struct {
    esp_bd_addr_t bda;
    char bda_str[18];
    char name[28];
    char vendor[12];
    int8_t rssi;
    uint32_t last_seen_ms;
} radio_ble_dev_t;

void radio_ble_on_gap_event(esp_gap_ble_cb_event_t event, esp_ble_gap_cb_param_t *param);

bool radio_ble_scan_start(int duration_sec);
void radio_ble_scan_stop(void);
bool radio_ble_scan_active(void);
int radio_ble_dev_count(void);
bool radio_ble_get_dev(int idx, radio_ble_dev_t *out);
void radio_ble_sort_rssi(void);

bool radio_ble_beacon_start(const char *name);
void radio_ble_beacon_stop(void);
bool radio_ble_beacon_active(void);

#ifdef __cplusplus
}
#endif
