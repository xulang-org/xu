#pragma once

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define RADIO_WIFI_MAX_APS 24
#define RADIO_WIFI_MAX_PROBES 10

typedef struct {
    char ssid[33];
    char bssid[18];
    int8_t rssi;
    uint8_t channel;
    uint8_t authmode;
} radio_ap_t;

void radio_wifi_init(void);
int radio_wifi_state(void); /* 0=connecting, 1=up, 2=failed/idle */
const char *radio_wifi_ip(void);
const char *radio_wifi_ssid(void);
int radio_wifi_rssi(void);
void radio_wifi_apply_config(const char *ssid, const char *pass);
void radio_wifi_reset_nvs(void);

/* AP Scanner & CH 1..13 Spectrum */
bool radio_wifi_scan_start(void);
bool radio_wifi_scan_busy(void);
int radio_wifi_ap_count(void);
bool radio_wifi_get_ap(int idx, radio_ap_t *out);
int radio_wifi_ch_count(int ch); /* ch 1..13 */
int radio_wifi_ch_peak(int ch);  /* dBm, -100 if empty */

/* Promiscuous Packet Monitor (passive diagnostics) */
bool radio_wifi_sniff_start(int lock_ch); /* 0 = hop 1..13, 1..13 = lock */
void radio_wifi_sniff_stop(void);
bool radio_wifi_sniff_active(void);
int radio_wifi_sniff_channel(void);
void radio_wifi_sniff_set_channel(int lock_ch);
int radio_wifi_sniff_pps(void);
int radio_wifi_sniff_stat(int kind); /* 0=total, 1=bcn, 2=prb, 3=dat, 4=mgt, 5=peak_rssi */
int radio_wifi_sniff_hist(int idx);  /* 0..31 */
int radio_wifi_probe_count(void);
const char *radio_wifi_probe_ssid(int idx);

#ifdef __cplusplus
}
#endif
