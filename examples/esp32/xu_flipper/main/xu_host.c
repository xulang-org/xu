#include "xu_host.h"
#include "bsp_audio.h"
#include "bsp_battery.h"
#include "bsp_button.h"
#include "bsp_i2c.h"
#include "bsp_lcd.h"
#include "bsp_storage.h"
#include "hid_abs.h"
#include "qr_gen.h"
#include "radio_ble.h"
#include "radio_wifi.h"

#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_random.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "sdkconfig.h"

static const char *TAG = "xu";

extern void xu_rt_init(void *heap);
extern int _rom_cb_xu_main_xu_app_main(int arg);

extern uint32_t _rt_bare_heap_live;
extern uint32_t _rt_bare_heap_peak;
extern uint32_t _rt_bare_heap_allocs;
extern uint32_t _rt_bare_heap_frees;
extern uint32_t _rt_bare_heap_error;

#define XU_HEAP_BYTES 20480
#define XU_TASK_STACK 24576

static TaskHandle_t s_task = NULL;
static volatile bool s_screen_req = false;
static volatile int s_scene_id = 0;

/* Runtime config & NFC identity */
static char s_rt_hid_name[32] = CONFIG_XU_HID_NAME;
static char s_rt_bt_mac[18] = "";
static char s_rt_nfc_url[96] = CONFIG_XU_NFC_URL;
static char s_rt_node_id[32] = "XU-ZERO-01";
static char s_rt_nfc_uri[192] = "";
static char s_fs_list_buf[512] = "";
static char s_fs_read_buf[1024] = "";

/* QR matrix cache */
static uint8_t s_qr_bits[QR_GEN_MAX_BYTES];
static int s_qr_size = 0;

void xu_host_sp_anomaly(unsigned got, unsigned want) {
    static uint32_t count;
    count++;
    ESP_LOGE(TAG, "Xu scratch anomaly #%u: got %08x want %08x", (unsigned)count, got, want);
}

static int ndef_uri_prefix_len(const char *uri) {
    if (!uri) return 0;
    if (strncmp(uri, "https://www.", 12) == 0) return 12;
    if (strncmp(uri, "http://www.", 11) == 0) return 11;
    if (strncmp(uri, "https://", 8) == 0) return 8;
    if (strncmp(uri, "http://", 7) == 0) return 7;
    return 0;
}

static int calc_ndef_uri_tlv_bytes(const char *uri) {
    if (!uri || !uri[0]) return 0;
    size_t ulen = strlen(uri);
    int strip = ndef_uri_prefix_len(uri);
    int payload_len = 1 + (int)(ulen - (size_t)strip);
    if (payload_len > 255) return 9999;
    int ndef_len = 4 + payload_len;
    int tlv_hdr = (ndef_len < 255) ? 2 : 4;
    return tlv_hdr + ndef_len + 1;
}

static void append_raw(char *dst, size_t cap, size_t *pos, const char *s) {
    while (*s && *pos + 1 < cap) dst[(*pos)++] = *s++;
    dst[*pos] = '\0';
}

static void append_url_enc(char *dst, size_t cap, size_t *pos, const char *s) {
    static const char hex[] = "0123456789ABCDEF";
    while (*s && *pos + 1 < cap) {
        unsigned char c = (unsigned char)*s++;
        bool ok = (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') ||
                  (c >= '0' && c <= '9') || c == '-' || c == '_' || c == '.' || c == '~';
        if (ok) dst[(*pos)++] = (char)c;
        else if (*pos + 3 < cap) {
            dst[(*pos)++] = '%';
            dst[(*pos)++] = hex[(c >> 4) & 0xF];
            dst[(*pos)++] = hex[c & 0xF];
        } else break;
    }
    dst[*pos] = '\0';
}

static void rebuild_nfc_identity(void) {
    snprintf(s_rt_node_id, sizeof(s_rt_node_id), "%s", s_rt_hid_name[0] ? s_rt_hid_name : "XU-ZERO-01");
    if (!s_rt_nfc_url[0]) { s_rt_nfc_uri[0] = '\0'; return; }

    char mac_hex[13] = {0};
    size_t mh = 0;
    for (const char *p = s_rt_bt_mac; *p && mh + 1 < sizeof(mac_hex); p++) {
        if (*p != ':') mac_hex[mh++] = *p;
    }
    char out[192] = {0};
    size_t pos = 0;
    append_raw(out, sizeof(out), &pos, s_rt_nfc_url);
    append_raw(out, sizeof(out), &pos, strchr(s_rt_nfc_url, '?') ? "&" : "?");
    append_raw(out, sizeof(out), &pos, "ble=");
    append_url_enc(out, sizeof(out), &pos, s_rt_hid_name);
    if (mac_hex[0]) {
        append_raw(out, sizeof(out), &pos, "&mac=");
        append_raw(out, sizeof(out), &pos, mac_hex);
    }
    if (calc_ndef_uri_tlv_bytes(out) > 144) {
        out[0] = '\0';
        pos = 0;
        append_raw(out, sizeof(out), &pos, s_rt_nfc_url);
    }
    snprintf(s_rt_nfc_uri, sizeof(s_rt_nfc_uri), "%s", out);
}

void xu_host_set_identity(const char *hid_name, const char *bt_mac, const char *nfc_url) {
    if (hid_name && hid_name[0]) snprintf(s_rt_hid_name, sizeof(s_rt_hid_name), "%s", hid_name);
    if (bt_mac && bt_mac[0]) snprintf(s_rt_bt_mac, sizeof(s_rt_bt_mac), "%s", bt_mac);
    if (nfc_url && nfc_url[0]) snprintf(s_rt_nfc_url, sizeof(s_rt_nfc_url), "%s", nfc_url);
    rebuild_nfc_identity();
}

const char *xu_host_nfc_uri(void) { return s_rt_nfc_uri; }
int xu_host_nfc_tlv_bytes(void) { return calc_ndef_uri_tlv_bytes(s_rt_nfc_uri); }

/* ===== Core c_call6 services ===== */

int xu_host_now_ms(void) {
    return (int)((esp_timer_get_time() / 1000) & 0x7FFFFFFF);
}

int xu_host_sleep_ms(int ms) {
    TickType_t ticks = pdMS_TO_TICKS(ms);
    vTaskDelay(ticks > 0 ? ticks : 1);
    return 0;
}

int xu_host_log(const char *text, int len) {
    if (text && len > 0) ESP_LOGI(TAG, "%.*s", len, text);
    return 1;
}

int xu_host_rand(int bound) {
    uint32_t r = esp_random();
    return (bound > 0) ? (int)(r % (uint32_t)bound) : (int)(r & 0x7FFFFFFF);
}

/* ===== LCD c_call6 services ===== */

int xu_host_lcd_width(void) { return BSP_LCD_WIDTH; }
int xu_host_lcd_height(void) { return BSP_LCD_HEIGHT; }

int xu_host_lcd_fill(int x, int y, int w, int h, int color) {
    return bsp_lcd_fill(x, y, w, h, (uint16_t)color) ? 1 : 0;
}

int xu_host_lcd_rect(int x, int y, int w, int h, int color) {
    return bsp_lcd_rect(x, y, w, h, (uint16_t)color) ? 1 : 0;
}

int xu_host_lcd_text(int x, int y, const char *text, int len, int fg_bg_packed, int scale) {
    uint16_t fg = (uint16_t)((uint32_t)fg_bg_packed & 0xFFFFu);
    int32_t bg = (int32_t)(((uint32_t)fg_bg_packed >> 16) & 0xFFFFu);
    return bsp_lcd_text(x, y, text, len, fg, bg, scale) ? 1 : 0;
}

int xu_host_lcd_bitmap1(int x, int y, int w_h_packed, const int32_t *bytes_arr, int byte_len, int fg_bg_packed) {
    int w = w_h_packed & 0xFF;
    int h = (w_h_packed >> 8) & 0xFF;
    int scale = (w_h_packed >> 16) & 0xF;
    if (scale < 1) scale = 1;
    if (byte_len <= 0 || byte_len > 256 || !bytes_arr) return 0;
    uint8_t raw[256];
    for (int i = 0; i < byte_len; i++) {
        raw[i] = (uint8_t)(bytes_arr[i * 2] & 0xFF);
    }
    uint16_t fg = (uint16_t)((uint32_t)fg_bg_packed & 0xFFFFu);
    int32_t bg = (int32_t)(((uint32_t)fg_bg_packed >> 16) & 0xFFFFu);
    return bsp_lcd_bitmap1(x, y, w, h, raw, byte_len, fg, bg, scale) ? 1 : 0;
}

int xu_host_lcd_brightness(int set_pct) {
    if (set_pct >= 0) bsp_lcd_set_brightness(set_pct);
    return bsp_lcd_get_brightness();
}

int xu_host_lcd_mic_wave(int x, int y, int w, int h, int fg, int bg) {
    int8_t pts[120];
    int n = bsp_audio_mic_wave(pts, 120);
    if (n <= 0) {
        memset(pts, 0, sizeof(pts));
        n = 120;
    }
    return bsp_lcd_wave(x, y, w, h, pts, n, (uint16_t)fg, (uint16_t)bg) ? 1 : 0;
}

/* ===== Input / Power / Audio c_call6 services ===== */

int xu_host_key_poll(void) { return bsp_button_poll(); }
int xu_host_btn_mv(void) { return bsp_button_raw_mv(); }
int xu_host_bat_mv(void) { return bsp_battery_mv(); }
int xu_host_bat_pct(void) { return bsp_battery_pct(); }

int xu_host_audio_sfx(int sfx_id) { bsp_audio_play_sfx(sfx_id); return 1; }
int xu_host_audio_vol(int set_vol) { if (set_vol >= 0) bsp_audio_set_volume(set_vol); return bsp_audio_get_volume(); }
int xu_host_audio_mute(int set_mute) { if (set_mute >= 0) bsp_audio_set_mute(set_mute != 0); return bsp_audio_get_mute() ? 1 : 0; }
int xu_host_audio_tone(int hz, int ms) { bsp_audio_tone(hz, ms); return 1; }
int xu_host_audio_dtmf(int ch, int ms) { bsp_audio_dtmf((char)ch, ms); return 1; }
int xu_host_audio_morse(const char *txt, int len) { bsp_audio_morse(txt, len); return 1; }
int xu_host_audio_stop(void) { bsp_audio_stop(); return 1; }
int xu_host_mic_enable(int on) { bsp_audio_mic_enable(on != 0); return 1; }
int xu_host_mic_db(void) { return bsp_audio_mic_db(); }
int xu_host_mic_peak(void) { return bsp_audio_mic_peak(); }

/* ===== Wi-Fi Analyzer / Sniffer c_call6 services ===== */

int xu_host_wifi_state(void) { return radio_wifi_state(); }
int xu_host_wifi_rssi(void) { return radio_wifi_rssi(); }
int xu_host_wifi_scan_start(void) { return radio_wifi_scan_start() ? 1 : 0; }
int xu_host_wifi_scan_busy(void) { return radio_wifi_scan_busy() ? 1 : 0; }
int xu_host_wifi_ap_count(void) { return radio_wifi_ap_count(); }

int xu_host_wifi_ap_info(int idx, int kind) {
    radio_ap_t ap;
    if (!radio_wifi_get_ap(idx, &ap)) return 0;
    if (kind == 0) return (int)ap.rssi;
    if (kind == 1) return (int)ap.channel;
    return (int)ap.authmode;
}

int xu_host_wifi_ap_str_len(int idx, int kind) {
    radio_ap_t ap;
    if (!radio_wifi_get_ap(idx, &ap)) return 0;
    return (int)strlen(kind == 0 ? ap.ssid : ap.bssid);
}

int xu_host_wifi_ap_str_copy(int idx, int kind, char *dst, int cap) {
    radio_ap_t ap;
    if (!radio_wifi_get_ap(idx, &ap) || !dst || cap <= 0) return 0;
    const char *s = (kind == 0) ? ap.ssid : ap.bssid;
    int n = (int)strlen(s);
    if (n > cap) n = cap;
    memcpy(dst, s, (size_t)n);
    return n;
}

int xu_host_wifi_ch_stat(int ch, int kind) {
    return (kind == 0) ? radio_wifi_ch_count(ch) : radio_wifi_ch_peak(ch);
}

int xu_host_wifi_sniff_start(int ch) { return radio_wifi_sniff_start(ch) ? 1 : 0; }
int xu_host_wifi_sniff_stop(void) { radio_wifi_sniff_stop(); return 1; }
int xu_host_wifi_sniff_set_ch(int ch) { radio_wifi_sniff_set_channel(ch); return 1; }

int xu_host_wifi_sniff_stat(int kind) {
    if (kind == 6) return radio_wifi_sniff_channel();
    if (kind == 7) return radio_wifi_sniff_active() ? 1 : 0;
    return radio_wifi_sniff_stat(kind);
}

int xu_host_wifi_sniff_hist(int idx) { return radio_wifi_sniff_hist(idx); }
int xu_host_wifi_probe_count(void) { return radio_wifi_probe_count(); }
int xu_host_wifi_probe_len(int idx) { return (int)strlen(radio_wifi_probe_ssid(idx)); }
int xu_host_wifi_probe_copy(int idx, char *dst, int cap) {
    const char *s = radio_wifi_probe_ssid(idx);
    int n = (int)strlen(s);
    if (n > cap) n = cap;
    memcpy(dst, s, (size_t)n);
    return n;
}

int xu_host_wifi_reset(void) {
    radio_wifi_reset_nvs();
    vTaskDelay(pdMS_TO_TICKS(300));
    esp_restart();
    return 1;
}

/* ===== BLE Scanner / Beacon / HID c_call6 services ===== */

int xu_host_ble_scan_start(int sec) { return radio_ble_scan_start(sec) ? 1 : 0; }
int xu_host_ble_scan_stop(void) { radio_ble_scan_stop(); return 1; }
int xu_host_ble_scan_active(void) { return radio_ble_scan_active() ? 1 : 0; }
int xu_host_ble_dev_count(void) { return radio_ble_dev_count(); }
int xu_host_ble_sort(void) { radio_ble_sort_rssi(); return 1; }

int xu_host_ble_dev_rssi(int idx) {
    radio_ble_dev_t d;
    return radio_ble_get_dev(idx, &d) ? (int)d.rssi : -100;
}

static const char *ble_dev_str(const radio_ble_dev_t *d, int kind) {
    if (kind == 0) return d->name[0] ? d->name : "(unnamed)";
    if (kind == 1) return d->bda_str;
    return d->vendor;
}

int xu_host_ble_dev_str_len(int idx, int kind) {
    radio_ble_dev_t d;
    if (!radio_ble_get_dev(idx, &d)) return 0;
    return (int)strlen(ble_dev_str(&d, kind));
}

int xu_host_ble_dev_str_copy(int idx, int kind, char *dst, int cap) {
    radio_ble_dev_t d;
    if (!radio_ble_get_dev(idx, &d) || !dst || cap <= 0) return 0;
    const char *s = ble_dev_str(&d, kind);
    int n = (int)strlen(s);
    if (n > cap) n = cap;
    memcpy(dst, s, (size_t)n);
    return n;
}

int xu_host_ble_beacon(int on, const char *name, int nlen) {
    if (on) {
        char buf[28] = {0};
        if (name && nlen > 0) {
            int n = nlen < 27 ? nlen : 27;
            memcpy(buf, name, (size_t)n);
        }
        return radio_ble_beacon_start(buf[0] ? buf : "XU-BEACON-01") ? 1 : 0;
    }
    radio_ble_beacon_stop();
    return 1;
}

int xu_host_ble_beacon_active(void) { return radio_ble_beacon_active() ? 1 : 0; }

int xu_host_hid_state(int what, int slot) {
    switch (what) {
    case 1: return hid_abs_connected();
    case 2: return hid_abs_encrypted_ready();
    case 3: return hid_abs_keyboard_subscribed();
    case 4: return hid_abs_mouse_subscribed();
    case 5: return hid_abs_consumer_subscribed();
    case 6: return hid_abs_advertising();
    case 7: return hid_abs_paired();
    case 8: return hid_abs_connected_count();
    case 9: return hid_abs_peer_connected(slot);
    case 10: return hid_abs_peer_ready(slot);
    default: return 0;
    }
}

int xu_host_hid_action(int what, int target) {
    switch (what) {
    case 1: return hid_abs_set_advertising(true);
    case 2: return hid_abs_set_advertising(false);
    case 3: return hid_abs_disconnect_to(target);
    case 4: return hid_abs_release_all_to(target);
    default: return 0;
    }
}

int xu_host_hid_consumer(int mask, int target) { return hid_abs_send_consumer_to(target, (uint8_t)mask); }
int xu_host_hid_key_ascii(int ch) { return hid_abs_send_key_ascii((char)ch) ? 1 : 0; }
int xu_host_hid_key_combo(int mod, int kc) { return hid_abs_send_key_combo((uint8_t)mod, (uint8_t)kc) ? 1 : 0; }

/* ===== QR / Storage / NVS / Diagnostics / Screenshot ===== */

int xu_host_qr_encode(const char *txt, int len) {
    if (!txt || len <= 0) { s_qr_size = 0; return 0; }
    s_qr_size = qr_gen_encode(txt, (size_t)len, s_qr_bits, sizeof(s_qr_bits));
    return s_qr_size;
}

int xu_host_qr_draw(int x, int y, int scale, int fg, int bg) {
    if (s_qr_size <= 0) return 0;
    return bsp_lcd_bitmap1(x, y, s_qr_size, s_qr_size, s_qr_bits,
                           ((s_qr_size + 7) / 8) * s_qr_size,
                           (uint16_t)fg, (int32_t)bg, scale) ? 1 : 0;
}

int xu_host_fs_list_prep(const char *prefix, int plen) {
    char pfx[32] = {0};
    if (prefix && plen > 0) {
        int n = plen < (int)sizeof(pfx) - 1 ? plen : (int)sizeof(pfx) - 1;
        memcpy(pfx, prefix, (size_t)n);
    }
    return bsp_storage_list(pfx, s_fs_list_buf, sizeof(s_fs_list_buf));
}

int xu_host_fs_list_copy(char *dst, int cap) {
    int n = (int)strlen(s_fs_list_buf);
    if (n > cap) n = cap;
    memcpy(dst, s_fs_list_buf, (size_t)n);
    return n;
}

int xu_host_fs_read_prep(const char *rel, int rlen) {
    char path[64] = {0};
    if (!rel || rlen <= 0 || rlen >= (int)sizeof(path)) return -1;
    memcpy(path, rel, (size_t)rlen);
    return bsp_storage_read(path, s_fs_read_buf, sizeof(s_fs_read_buf));
}

int xu_host_fs_read_copy(char *dst, int cap) {
    int n = (int)strlen(s_fs_read_buf);
    if (n > cap) n = cap;
    memcpy(dst, s_fs_read_buf, (size_t)n);
    return n;
}

int xu_host_fs_delete(const char *rel, int rlen) {
    char path[64] = {0};
    if (!rel || rlen <= 0 || rlen >= (int)sizeof(path)) return 0;
    memcpy(path, rel, (size_t)rlen);
    return bsp_storage_delete(path) ? 1 : 0;
}

int xu_host_nvs_get(const char *key, int klen, int def_val) {
    char k[16] = {0};
    if (!key || klen <= 0 || klen >= (int)sizeof(k)) return def_val;
    memcpy(k, key, (size_t)klen);
    return bsp_nvs_get_int(k, def_val);
}

int xu_host_nvs_set(const char *key, int klen, int val) {
    char k[16] = {0};
    if (!key || klen <= 0 || klen >= (int)sizeof(k)) return 0;
    memcpy(k, key, (size_t)klen);
    bsp_nvs_set_int(k, val);
    return 1;
}

int xu_host_sys_int(int what) {
    switch (what) {
    case 0: return (int)esp_get_free_heap_size();
    case 1: return (int)_rt_bare_heap_live;
    case 2: return (int)_rt_bare_heap_peak;
    case 3: return (int)_rt_bare_heap_error;
    case 4: return (int)uxTaskGetStackHighWaterMark(s_task);
    case 5: { size_t t = 0, u = 0; bsp_storage_stats(&t, &u); return (int)(u / 1024); }
    case 6: { size_t t = 0, u = 0; bsp_storage_stats(&t, &u); return (int)(t / 1024); }
    case 7: return bsp_i2c_device_count();
    case 8: return (int)bsp_audio_chip_id();
    case 9: return bsp_battery_available() ? 1 : 0;
    default: return 0;
    }
}

static const char *cfg_str(int key) {
    switch (key) {
    case 1: return s_rt_hid_name;
    case 2: return radio_wifi_ssid();
    case 3: return radio_wifi_ip();
    case 4: return s_rt_bt_mac;
    case 5: return s_rt_nfc_url;
    case 6: return s_rt_nfc_uri;
    case 7: return s_rt_node_id;
    default: return "";
    }
}

int xu_host_config_len(int key) { return (int)strlen(cfg_str(key)); }
int xu_host_config_copy(int key, char *dst, int cap) {
    const char *s = cfg_str(key);
    int n = (int)strlen(s);
    if (n > cap) n = cap;
    memcpy(dst, s, (size_t)n);
    return n;
}

int xu_host_capture_poll(int scene_id) {
    s_scene_id = scene_id;
    if (s_screen_req) {
        s_screen_req = false;
        bsp_lcd_capture_begin();
        return 1;
    }
    return 0;
}

int xu_host_capture_done(void) { bsp_lcd_capture_end(); return 1; }
int xu_host_reboot(void) { vTaskDelay(pdMS_TO_TICKS(100)); esp_restart(); return 1; }
void xu_host_request_screenshot(void) { s_screen_req = true; }
void xu_host_set_scene_id(int scene_id) { s_scene_id = scene_id; }

void xu_host_get_stats(uint32_t *stack_free_words, int *scene_id) {
    if (stack_free_words) *stack_free_words = s_task ? (uint32_t)uxTaskGetStackHighWaterMark(s_task) : 0;
    if (scene_id) *scene_id = s_scene_id;
}

static void xu_task(void *arg) {
    (void)arg;
    int rc = _rom_cb_xu_main_xu_app_main(0);
    ESP_LOGE(TAG, "Xu app returned %d", rc);
    vTaskDelete(NULL);
}

static void xu_heap_watch_timer(void *arg) {
    (void)arg;
    ESP_LOGI(TAG, "heap esp=%u stack_w=%u xu_live=%u peak=%u err=%u",
             (unsigned)esp_get_free_heap_size(),
             (unsigned)(s_task ? uxTaskGetStackHighWaterMark(s_task) : 0),
             (unsigned)_rt_bare_heap_live,
             (unsigned)_rt_bare_heap_peak,
             (unsigned)_rt_bare_heap_error);
}

bool xu_host_init(void) {
    void *heap = heap_caps_aligned_alloc(8, XU_HEAP_BYTES, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    if (!heap) {
        ESP_LOGE(TAG, "failed to allocate %d B Xu heap", XU_HEAP_BYTES);
        return false;
    }
    xu_rt_init(heap);
    esp_timer_handle_t watch;
    esp_timer_create_args_t args = {.callback = xu_heap_watch_timer, .name = "xu_watch"};
    if (esp_timer_create(&args, &watch) == ESP_OK) {
        esp_timer_start_periodic(watch, 15000000);
    }
    return true;
}

bool xu_host_start(void) {
    return xTaskCreate(xu_task, "xu_app", XU_TASK_STACK, NULL, 5, &s_task) == pdPASS;
}
