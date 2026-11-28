#include "radio_wifi.h"

#include <stdio.h>
#include <string.h>

#include "esp_event.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "esp_timer.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/portmacro.h"
#include "nvs.h"
#include "sdkconfig.h"

static const char *TAG = "radio_wifi";

static volatile int s_wifi_state = 2; /* 0=connecting, 1=up, 2=idle/failed */
static char s_ssid[64] = CONFIG_XU_WIFI_SSID;
static char s_pass[64] = CONFIG_XU_WIFI_PASSWORD;
static char s_ip[16] = "";
static bool s_inited = false;
static bool s_sta_connecting = false;

static volatile bool s_scan_busy = false;
static radio_ap_t s_aps[RADIO_WIFI_MAX_APS];
static int s_ap_count = 0;
static int s_ch_count[14];
static int s_ch_peak[14];

/* Sniffer state */
static volatile bool s_sniffing = false;
static volatile int s_sniff_lock_ch = 0;
static volatile int s_sniff_cur_ch = 1;
static esp_timer_handle_t s_sniff_timer = NULL;
static portMUX_TYPE s_sniff_lock = portMUX_INITIALIZER_UNLOCKED;

static uint32_t s_cur_tot, s_cur_bcn, s_cur_prb, s_cur_dat, s_cur_mgt;
static int s_cur_peak_rssi = -100;
static uint32_t s_snap_tot, s_snap_bcn, s_snap_prb, s_snap_dat, s_snap_mgt;
static int s_snap_peak_rssi = -100;
static int s_pps_hist[32];
static char s_probe_ssids[RADIO_WIFI_MAX_PROBES][33];
static int s_probe_count = 0;
static int s_probe_head = 0;
static int s_tick_div = 0;

static void collect_scan_results(void) {
    uint16_t ap_num = 0;
    esp_wifi_scan_get_ap_num(&ap_num);
    if (ap_num == 0) {
        s_ap_count = 0;
        memset(s_ch_count, 0, sizeof(s_ch_count));
        for (int c = 1; c <= 13; c++) s_ch_peak[c] = -100;
        return;
    }
    uint16_t fetch = ap_num > RADIO_WIFI_MAX_APS ? RADIO_WIFI_MAX_APS : ap_num;
    static wifi_ap_record_t recs[RADIO_WIFI_MAX_APS];
    if (esp_wifi_scan_get_ap_records(&fetch, recs) != ESP_OK) {
        return;
    }
    /* Sort descending by RSSI */
    for (int i = 0; i < (int)fetch - 1; i++) {
        for (int j = i + 1; j < (int)fetch; j++) {
            if (recs[j].rssi > recs[i].rssi) {
                wifi_ap_record_t tmp = recs[i];
                recs[i] = recs[j];
                recs[j] = tmp;
            }
        }
    }
    memset(s_ch_count, 0, sizeof(s_ch_count));
    for (int c = 1; c <= 13; c++) s_ch_peak[c] = -100;

    s_ap_count = (int)fetch;
    for (int i = 0; i < s_ap_count; i++) {
        memcpy(s_aps[i].ssid, recs[i].ssid, 32);
        s_aps[i].ssid[32] = '\0';
        if (s_aps[i].ssid[0] == '\0') snprintf(s_aps[i].ssid, 33, "<hidden>");
        snprintf(s_aps[i].bssid, 18, "%02X:%02X:%02X:%02X:%02X:%02X",
                 recs[i].bssid[0], recs[i].bssid[1], recs[i].bssid[2],
                 recs[i].bssid[3], recs[i].bssid[4], recs[i].bssid[5]);
        s_aps[i].rssi = recs[i].rssi;
        s_aps[i].channel = recs[i].primary;
        s_aps[i].authmode = (uint8_t)recs[i].authmode;
        int ch = recs[i].primary;
        if (ch >= 1 && ch <= 13) {
            s_ch_count[ch]++;
            if (recs[i].rssi > s_ch_peak[ch]) s_ch_peak[ch] = recs[i].rssi;
        }
    }
    ESP_LOGI(TAG, "Wi-Fi scan complete: %d APs", s_ap_count);
}

static void wifi_event(void *arg, esp_event_base_t base, int32_t id, void *data) {
    (void)arg;
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_START) {
        if (s_ssid[0] != '\0' && !s_sniffing) {
            s_wifi_state = 0;
            s_sta_connecting = true;
            esp_wifi_connect();
        }
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        s_sta_connecting = false;
        s_ip[0] = '\0';
        if (!s_sniffing && !s_scan_busy && s_ssid[0] != '\0') {
            s_wifi_state = 0;
            s_sta_connecting = true;
            esp_wifi_connect();
        } else {
            s_wifi_state = 2;
        }
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_SCAN_DONE) {
        collect_scan_results();
        s_scan_busy = false;
        if (!s_sniffing && s_ssid[0] != '\0' && s_wifi_state != 1) {
            s_wifi_state = 0;
            s_sta_connecting = true;
            esp_wifi_connect();
        }
    } else if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        ip_event_got_ip_t *ev = (ip_event_got_ip_t *)data;
        snprintf(s_ip, sizeof(s_ip), IPSTR, IP2STR(&ev->ip_info.ip));
        s_wifi_state = 1;
        s_sta_connecting = false;
        ESP_LOGI(TAG, "Wi-Fi IP: %s", s_ip);
    }
}

void radio_wifi_init(void) {
    if (s_inited) return;
    nvs_handle_t h;
    if (nvs_open("xu_zero", NVS_READONLY, &h) == ESP_OK) {
        size_t l = sizeof(s_ssid); nvs_get_str(h, "ssid", s_ssid, &l);
        l = sizeof(s_pass); nvs_get_str(h, "pass", s_pass, &l);
        nvs_close(h);
    }
    for (int c = 1; c <= 13; c++) s_ch_peak[c] = -100;

    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    esp_netif_create_default_wifi_sta();
    wifi_init_config_t cfg = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&cfg));
    ESP_ERROR_CHECK(esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, wifi_event, NULL));
    ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, wifi_event, NULL));
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    if (s_ssid[0] != '\0') {
        wifi_config_t w = {0};
        strncpy((char *)w.sta.ssid, s_ssid, sizeof(w.sta.ssid) - 1);
        strncpy((char *)w.sta.password, s_pass, sizeof(w.sta.password) - 1);
        w.sta.threshold.authmode = (s_pass[0] != '\0') ? WIFI_AUTH_WPA2_PSK : WIFI_AUTH_OPEN;
        esp_wifi_set_config(WIFI_IF_STA, &w);
        s_wifi_state = 0;
    } else {
        s_wifi_state = 2;
    }
    ESP_ERROR_CHECK(esp_wifi_start());
    s_inited = true;
}

int radio_wifi_state(void) { return s_wifi_state; }
const char *radio_wifi_ip(void) { return s_ip; }
const char *radio_wifi_ssid(void) { return s_ssid; }

int radio_wifi_rssi(void) {
    if (s_wifi_state != 1) return 0;
    wifi_ap_record_t ap;
    return (esp_wifi_sta_get_ap_info(&ap) == ESP_OK) ? ap.rssi : 0;
}

void radio_wifi_apply_config(const char *ssid, const char *pass) {
    if (ssid) snprintf(s_ssid, sizeof(s_ssid), "%s", ssid);
    if (pass) snprintf(s_pass, sizeof(s_pass), "%s", pass);
    if (!s_inited) return;
    esp_wifi_disconnect();
    wifi_config_t w = {0};
    strncpy((char *)w.sta.ssid, s_ssid, sizeof(w.sta.ssid) - 1);
    strncpy((char *)w.sta.password, s_pass, sizeof(w.sta.password) - 1);
    w.sta.threshold.authmode = (s_pass[0] != '\0') ? WIFI_AUTH_WPA2_PSK : WIFI_AUTH_OPEN;
    esp_wifi_set_config(WIFI_IF_STA, &w);
    if (s_ssid[0] != '\0' && !s_sniffing) {
        s_wifi_state = 0;
        esp_wifi_connect();
    }
}

void radio_wifi_reset_nvs(void) {
    nvs_handle_t h;
    if (nvs_open("xu_zero", NVS_READWRITE, &h) == ESP_OK) {
        nvs_erase_key(h, "ssid");
        nvs_erase_key(h, "pass");
        nvs_commit(h);
        nvs_close(h);
    }
}

bool radio_wifi_scan_start(void) {
    if (!s_inited) return false;
    if (s_sniffing) radio_wifi_sniff_stop();
    if (s_scan_busy) return true;
    if (s_sta_connecting) {
        esp_wifi_disconnect();
        s_sta_connecting = false;
    }
    wifi_scan_config_t sc = {.show_hidden = true};
    s_scan_busy = true;
    esp_err_t err = esp_wifi_scan_start(&sc, false);
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "scan_start failed: %s", esp_err_to_name(err));
        s_scan_busy = false;
        return false;
    }
    return true;
}

bool radio_wifi_scan_busy(void) { return s_scan_busy; }
int radio_wifi_ap_count(void) { return s_ap_count; }

bool radio_wifi_get_ap(int idx, radio_ap_t *out) {
    if (idx < 0 || idx >= s_ap_count || !out) return false;
    *out = s_aps[idx];
    return true;
}

int radio_wifi_ch_count(int ch) {
    return (ch >= 1 && ch <= 13) ? s_ch_count[ch] : 0;
}

int radio_wifi_ch_peak(int ch) {
    return (ch >= 1 && ch <= 13) ? s_ch_peak[ch] : -100;
}

static void record_probe_ssid(const uint8_t *payload, int len) {
    /* 802.11 Probe Request body starts directly with IE tags (Tag 0 = SSID) */
    if (len < 2 || payload[0] != 0) return;
    int slen = payload[1];
    if (slen <= 0 || slen > 32 || 2 + slen > len) return;
    char tmp[33];
    for (int i = 0; i < slen; i++) {
        uint8_t c = payload[2 + i];
        if (c < 0x20 || c > 0x7E) return;
        tmp[i] = (char)c;
    }
    tmp[slen] = '\0';
    for (int i = 0; i < s_probe_count; i++) {
        if (strcmp(s_probe_ssids[i], tmp) == 0) return;
    }
    snprintf(s_probe_ssids[s_probe_head], 33, "%s", tmp);
    s_probe_head = (s_probe_head + 1) % RADIO_WIFI_MAX_PROBES;
    if (s_probe_count < RADIO_WIFI_MAX_PROBES) s_probe_count++;
}

static void IRAM_ATTR sniff_rx_cb(void *buf, wifi_promiscuous_pkt_type_t type) {
    if (!buf || !s_sniffing) return;
    const wifi_promiscuous_pkt_t *pkt = (const wifi_promiscuous_pkt_t *)buf;
    int rssi = pkt->rx_ctrl.rssi;
    int sig_len = (int)pkt->rx_ctrl.sig_len;
    const uint8_t *p = pkt->payload;

    portENTER_CRITICAL(&s_sniff_lock);
    s_cur_tot++;
    if (rssi > s_cur_peak_rssi) s_cur_peak_rssi = rssi;
    if (type == WIFI_PKT_MGMT && sig_len >= 24) {
        uint8_t fc0 = p[0];
        uint8_t subtype = (fc0 >> 4) & 0xF;
        if (subtype == 8) {
            s_cur_bcn++;
        } else if (subtype == 4) {
            s_cur_prb++;
            if (sig_len > 26) {
                record_probe_ssid(p + 24, sig_len - 24);
            }
        } else {
            s_cur_mgt++;
        }
    } else if (type == WIFI_PKT_DATA) {
        s_cur_dat++;
    }
    portEXIT_CRITICAL(&s_sniff_lock);
}

static void sniff_timer_cb(void *arg) {
    (void)arg;
    if (!s_sniffing) return;
    if (s_sniff_lock_ch == 0) {
        s_sniff_cur_ch = (s_sniff_cur_ch % 13) + 1;
        esp_wifi_set_channel((uint8_t)s_sniff_cur_ch, WIFI_SECOND_CHAN_NONE);
    }
    s_tick_div = (s_tick_div + 1) % 3; /* ~990 ms snapshot */
    if (s_tick_div == 0) {
        portENTER_CRITICAL(&s_sniff_lock);
        s_snap_tot = s_cur_tot;
        s_snap_bcn = s_cur_bcn;
        s_snap_prb = s_cur_prb;
        s_snap_dat = s_cur_dat;
        s_snap_mgt = s_cur_mgt;
        s_snap_peak_rssi = s_cur_peak_rssi;
        s_cur_tot = s_cur_bcn = s_cur_prb = s_cur_dat = s_cur_mgt = 0;
        s_cur_peak_rssi = -100;
        for (int i = 0; i < 31; i++) s_pps_hist[i] = s_pps_hist[i + 1];
        s_pps_hist[31] = (int)s_snap_tot;
        portEXIT_CRITICAL(&s_sniff_lock);
    }
}

bool radio_wifi_sniff_start(int lock_ch) {
    if (!s_inited) return false;
    if (s_scan_busy) esp_wifi_scan_stop();
    s_scan_busy = false;

    s_sniff_lock_ch = (lock_ch >= 1 && lock_ch <= 13) ? lock_ch : 0;
    s_sniff_cur_ch = (s_sniff_lock_ch > 0) ? s_sniff_lock_ch : 1;

    esp_wifi_disconnect();
    s_sta_connecting = false;
    s_wifi_state = 2;

    portENTER_CRITICAL(&s_sniff_lock);
    s_cur_tot = s_cur_bcn = s_cur_prb = s_cur_dat = s_cur_mgt = 0;
    s_snap_tot = s_snap_bcn = s_snap_prb = s_snap_dat = s_snap_mgt = 0;
    s_cur_peak_rssi = s_snap_peak_rssi = -100;
    memset(s_pps_hist, 0, sizeof(s_pps_hist));
    s_probe_count = 0;
    s_probe_head = 0;
    s_tick_div = 0;
    portEXIT_CRITICAL(&s_sniff_lock);

    wifi_promiscuous_filter_t flt = {.filter_mask = WIFI_PROMIS_FILTER_MASK_MGMT | WIFI_PROMIS_FILTER_MASK_DATA};
    esp_wifi_set_promiscuous_filter(&flt);
    esp_wifi_set_promiscuous_rx_cb(sniff_rx_cb);
    esp_wifi_set_promiscuous(true);
    esp_wifi_set_channel((uint8_t)s_sniff_cur_ch, WIFI_SECOND_CHAN_NONE);
    s_sniffing = true;

    if (!s_sniff_timer) {
        esp_timer_create_args_t ta = {.callback = sniff_timer_cb, .name = "wifi_sniff"};
        esp_timer_create(&ta, &s_sniff_timer);
    }
    if (s_sniff_timer) {
        esp_timer_stop(s_sniff_timer);
        esp_timer_start_periodic(s_sniff_timer, 330 * 1000);
    }
    ESP_LOGI(TAG, "Wi-Fi packet monitor started (ch=%d)", s_sniff_lock_ch);
    return true;
}

void radio_wifi_sniff_stop(void) {
    if (!s_sniffing) return;
    s_sniffing = false;
    if (s_sniff_timer) esp_timer_stop(s_sniff_timer);
    esp_wifi_set_promiscuous(false);
    esp_wifi_set_promiscuous_rx_cb(NULL);
    if (s_ssid[0] != '\0') {
        s_wifi_state = 0;
        s_sta_connecting = true;
        esp_wifi_connect();
    }
    ESP_LOGI(TAG, "Wi-Fi packet monitor stopped");
}

bool radio_wifi_sniff_active(void) { return s_sniffing; }
int radio_wifi_sniff_channel(void) { return s_sniff_cur_ch; }

void radio_wifi_sniff_set_channel(int lock_ch) {
    s_sniff_lock_ch = (lock_ch >= 1 && lock_ch <= 13) ? lock_ch : 0;
    if (s_sniff_lock_ch > 0) {
        s_sniff_cur_ch = s_sniff_lock_ch;
        if (s_sniffing) esp_wifi_set_channel((uint8_t)s_sniff_cur_ch, WIFI_SECOND_CHAN_NONE);
    }
}

int radio_wifi_sniff_pps(void) { return (int)s_snap_tot; }

int radio_wifi_sniff_stat(int kind) {
    switch (kind) {
    case 0: return (int)s_snap_tot;
    case 1: return (int)s_snap_bcn;
    case 2: return (int)s_snap_prb;
    case 3: return (int)s_snap_dat;
    case 4: return (int)s_snap_mgt;
    case 5: return s_snap_peak_rssi;
    default: return 0;
    }
}

int radio_wifi_sniff_hist(int idx) {
    return (idx >= 0 && idx < 32) ? s_pps_hist[idx] : 0;
}

int radio_wifi_probe_count(void) { return s_probe_count; }
const char *radio_wifi_probe_ssid(int idx) {
    return (idx >= 0 && idx < s_probe_count) ? s_probe_ssids[idx] : "";
}
