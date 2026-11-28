#include "radio_ble.h"
#include "hid_abs.h"

#include <stdio.h>
#include <string.h>

#include "esp_log.h"
#include "esp_timer.h"

static const char *TAG = "radio_ble";

static radio_ble_dev_t s_devs[RADIO_BLE_MAX_DEVS];
static int s_dev_count = 0;
static volatile bool s_scanning = false;
static volatile bool s_beacon_on = false;
static char s_beacon_name[28] = "XU-BEACON-01";
static uint8_t s_pending_scan_sec = 0;

static void company_name(uint16_t cid, char out[12]) {
    switch (cid) {
    case 0x004C: snprintf(out, 12, "Apple"); break;
    case 0x0006: snprintf(out, 12, "Microsoft"); break;
    case 0x00E0: snprintf(out, 12, "Google"); break;
    case 0x0075: snprintf(out, 12, "Samsung"); break;
    case 0x02E5: snprintf(out, 12, "Espressif"); break;
    case 0x038F: snprintf(out, 12, "Xiaomi"); break;
    case 0x0157: snprintf(out, 12, "Huami"); break;
    default:     snprintf(out, 12, "0x%04X", cid); break;
    }
}

static void parse_ad_fields(const uint8_t *adv, uint8_t adv_len, char name[28], char vendor[12]) {
    uint8_t pos = 0;
    while (pos + 1 < adv_len) {
        uint8_t flen = adv[pos];
        if (flen == 0 || pos + 1 + flen > adv_len) break;
        uint8_t ftype = adv[pos + 1];
        const uint8_t *fval = adv + pos + 2;
        uint8_t vlen = flen - 1;
        if ((ftype == 0x09 || ftype == 0x08) && vlen > 0 && name[0] == '\0') {
            int n = vlen < 27 ? vlen : 27;
            for (int i = 0; i < n; i++) {
                uint8_t c = fval[i];
                name[i] = (c >= 0x20 && c <= 0x7E) ? (char)c : '.';
            }
            name[n] = '\0';
        } else if (ftype == 0xFF && vlen >= 2 && vendor[0] == '\0') {
            uint16_t cid = (uint16_t)fval[0] | ((uint16_t)fval[1] << 8);
            company_name(cid, vendor);
        }
        pos += 1 + flen;
    }
}

void radio_ble_on_gap_event(esp_gap_ble_cb_event_t event, esp_ble_gap_cb_param_t *param) {
    switch (event) {
    case ESP_GAP_BLE_SCAN_PARAM_SET_COMPLETE_EVT:
        if (param->scan_param_cmpl.status == ESP_BT_STATUS_SUCCESS && s_pending_scan_sec > 0) {
            esp_ble_gap_start_scanning(s_pending_scan_sec);
        }
        break;
    case ESP_GAP_BLE_SCAN_START_COMPLETE_EVT:
        s_scanning = (param->scan_start_cmpl.status == ESP_BT_STATUS_SUCCESS);
        break;
    case ESP_GAP_BLE_SCAN_STOP_COMPLETE_EVT:
        s_scanning = false;
        break;
    case ESP_GAP_BLE_SCAN_RESULT_EVT: {
        if (param->scan_rst.search_evt == ESP_GAP_SEARCH_INQ_RES_EVT) {
            const uint8_t *bda = param->scan_rst.bda;
            int idx = -1;
            for (int i = 0; i < s_dev_count; i++) {
                if (memcmp(s_devs[i].bda, bda, ESP_BD_ADDR_LEN) == 0) {
                    idx = i;
                    break;
                }
            }
            if (idx < 0) {
                if (s_dev_count < RADIO_BLE_MAX_DEVS) {
                    idx = s_dev_count++;
                } else {
                    /* Replace weakest RSSI slot if stronger */
                    int weak = 0;
                    for (int i = 1; i < RADIO_BLE_MAX_DEVS; i++) {
                        if (s_devs[i].rssi < s_devs[weak].rssi) weak = i;
                    }
                    if (param->scan_rst.rssi > s_devs[weak].rssi) idx = weak;
                }
                if (idx >= 0) {
                    memset(&s_devs[idx], 0, sizeof(s_devs[idx]));
                    memcpy(s_devs[idx].bda, bda, ESP_BD_ADDR_LEN);
                    snprintf(s_devs[idx].bda_str, 18, "%02X:%02X:%02X:%02X:%02X:%02X",
                             bda[0], bda[1], bda[2], bda[3], bda[4], bda[5]);
                }
            }
            if (idx >= 0) {
                s_devs[idx].rssi = (int8_t)param->scan_rst.rssi;
                s_devs[idx].last_seen_ms = (uint32_t)(esp_timer_get_time() / 1000);
                parse_ad_fields(param->scan_rst.ble_adv,
                                param->scan_rst.adv_data_len + param->scan_rst.scan_rsp_len,
                                s_devs[idx].name, s_devs[idx].vendor);
                if (s_devs[idx].vendor[0] == '\0') snprintf(s_devs[idx].vendor, 12, "BLE");
            }
        } else if (param->scan_rst.search_evt == ESP_GAP_SEARCH_INQ_CMPL_EVT) {
            s_scanning = false;
        }
        break;
    }
    default:
        break;
    }
}

bool radio_ble_scan_start(int duration_sec) {
    if (!hid_abs_ensure_bt_stack()) return false;
    if (duration_sec < 2) duration_sec = 2;
    if (duration_sec > 30) duration_sec = 30;
    s_dev_count = 0;
    s_pending_scan_sec = (uint8_t)duration_sec;
    static esp_ble_scan_params_t scan_params = {
        .scan_type = BLE_SCAN_TYPE_ACTIVE,
        .own_addr_type = BLE_ADDR_TYPE_PUBLIC,
        .scan_filter_policy = BLE_SCAN_FILTER_ALLOW_ALL,
        .scan_interval = 0x50,
        .scan_window = 0x30,
        .scan_duplicate = BLE_SCAN_DUPLICATE_DISABLE,
    };
    s_scanning = true;
    return esp_ble_gap_set_scan_params(&scan_params) == ESP_OK;
}

void radio_ble_scan_stop(void) {
    s_pending_scan_sec = 0;
    if (s_scanning) {
        esp_ble_gap_stop_scanning();
        s_scanning = false;
    }
}

bool radio_ble_scan_active(void) { return s_scanning; }
int radio_ble_dev_count(void) { return s_dev_count; }

bool radio_ble_get_dev(int idx, radio_ble_dev_t *out) {
    if (idx < 0 || idx >= s_dev_count || !out) return false;
    *out = s_devs[idx];
    return true;
}

void radio_ble_sort_rssi(void) {
    for (int i = 0; i < s_dev_count - 1; i++) {
        for (int j = i + 1; j < s_dev_count; j++) {
            if (s_devs[j].rssi > s_devs[i].rssi) {
                radio_ble_dev_t tmp = s_devs[i];
                s_devs[i] = s_devs[j];
                s_devs[j] = tmp;
            }
        }
    }
}

bool radio_ble_beacon_start(const char *name) {
    if (!hid_abs_ensure_bt_stack()) return false;
    if (name && name[0]) snprintf(s_beacon_name, sizeof(s_beacon_name), "%s", name);
    hid_abs_set_advertising(false);

    esp_ble_gap_set_device_name(s_beacon_name);
    esp_ble_adv_data_t adv = {0};
    adv.include_name = true;
    adv.flag = ESP_BLE_ADV_FLAG_GEN_DISC | ESP_BLE_ADV_FLAG_BREDR_NOT_SPT;
    esp_ble_gap_config_adv_data(&adv);

    esp_ble_adv_params_t params = {0};
    params.adv_int_min = 0x40;
    params.adv_int_max = 0x80;
    params.adv_type = ADV_TYPE_NONCONN_IND;
    params.own_addr_type = BLE_ADDR_TYPE_PUBLIC;
    params.channel_map = ADV_CHNL_ALL;
    params.adv_filter_policy = ADV_FILTER_ALLOW_SCAN_ANY_CON_ANY;
    if (esp_ble_gap_start_advertising(&params) == ESP_OK) {
        s_beacon_on = true;
        ESP_LOGI(TAG, "Custom BLE beacon started: %s", s_beacon_name);
        return true;
    }
    return false;
}

void radio_ble_beacon_stop(void) {
    if (!s_beacon_on) return;
    s_beacon_on = false;
    esp_ble_gap_stop_advertising();
    hid_abs_set_advertising(true);
    ESP_LOGI(TAG, "Custom BLE beacon stopped");
}

bool radio_ble_beacon_active(void) { return s_beacon_on; }
