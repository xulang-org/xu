#include "usb_cli.h"
#include "bsp_audio.h"
#include "bsp_battery.h"
#include "bsp_button.h"
#include "bsp_i2c.h"
#include "bsp_lcd.h"
#include "bsp_storage.h"
#include "hid_abs.h"
#include "radio_ble.h"
#include "radio_wifi.h"
#include "xu_host.h"

#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "driver/usb_serial_jtag.h"
#include "driver/usb_serial_jtag_vfs.h"
#include "esp_log.h"
#include "esp_mac.h"
#include "esp_system.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

static const char *TAG = "usb_cli";

extern uint32_t _rt_bare_heap_live;
extern uint32_t _rt_bare_heap_peak;
extern uint32_t _rt_bare_heap_allocs;
extern uint32_t _rt_bare_heap_frees;
extern uint32_t _rt_bare_heap_error;

static bool s_driver_ok = false;
static char s_cli_line[1400];
static char s_cli_buf[1024];
static uint8_t s_cli_raw[1024];
static char s_fmt_buf[512];

void usb_cli_write(const char *data, size_t len) {
    if (!data || len == 0 || !s_driver_ok || !usb_serial_jtag_is_connected()) {
        return;
    }
    size_t sent = 0;
    while (sent < len) {
        size_t chunk = len - sent;
        if (chunk > 256) chunk = 256;
        int w = usb_serial_jtag_write_bytes(data + sent, chunk, pdMS_TO_TICKS(80));
        if (w <= 0) break;
        sent += (size_t)w;
    }
}

void usb_cli_printf(const char *fmt, ...) {
    va_list ap;
    va_start(ap, fmt);
    int n = vsnprintf(s_fmt_buf, sizeof(s_fmt_buf), fmt, ap);
    va_end(ap);
    if (n > 0) {
        if (n >= (int)sizeof(s_fmt_buf)) n = (int)sizeof(s_fmt_buf) - 1;
        usb_cli_write(s_fmt_buf, (size_t)n);
    }
}

static int b64_val(char c) {
    if (c >= 'A' && c <= 'Z') return c - 'A';
    if (c >= 'a' && c <= 'z') return c - 'a' + 26;
    if (c >= '0' && c <= '9') return c - '0' + 52;
    if (c == '+') return 62;
    if (c == '/') return 63;
    return -1;
}

static int b64_decode(const char *in, uint8_t *out, size_t cap) {
    size_t out_len = 0;
    int val = 0, valb = -8;
    for (; *in; in++) {
        if (*in == '=') break;
        int d = b64_val(*in);
        if (d < 0) continue;
        val = (val << 6) + d;
        valb += 6;
        if (valb >= 0) {
            if (out_len >= cap) return -1;
            out[out_len++] = (uint8_t)((val >> valb) & 0xFF);
            valb -= 8;
        }
    }
    return (int)out_len;
}

static void handle_cmd(char *line) {
    while (*line == ' ' || *line == '\t') line++;
    if (!line[0]) return;

    if (strcmp(line, "help") == 0) {
        usb_cli_printf("@OK cmds: help info bat btn i2c ls cat put rm key audio wifi ble screen reboot\n");
    } else if (strcmp(line, "info") == 0) {
        uint8_t wifi_mac[6] = {0}, bt_mac[6] = {0};
        esp_read_mac(wifi_mac, ESP_MAC_WIFI_STA);
        esp_read_mac(bt_mac, ESP_MAC_BT);
        size_t fs_tot = 0, fs_used = 0;
        bsp_storage_stats(&fs_tot, &fs_used);
        uint32_t stk = 0;
        int scene = 0;
        xu_host_get_stats(&stk, &scene);
        int mv = -1, pct = -1;
        bsp_battery_read(&mv, &pct);
        usb_cli_printf(
            "@OK chip=ESP32-C3 fw=XU-ZERO-0.1 scene=%d esp_free=%u stack_free_w=%u "
            "xu_live=%u xu_peak=%u xu_err=%u bat_mv=%d bat_pct=%d btn_mv=%d "
            "es8311=0x%04X fs_used=%u fs_tot=%u wifi_mac=%02X:%02X:%02X:%02X:%02X:%02X "
            "bt_mac=%02X:%02X:%02X:%02X:%02X:%02X\n",
            scene, (unsigned)esp_get_free_heap_size(), (unsigned)stk,
            (unsigned)_rt_bare_heap_live, (unsigned)_rt_bare_heap_peak, (unsigned)_rt_bare_heap_error,
            mv, pct, bsp_button_raw_mv(), bsp_audio_chip_id(),
            (unsigned)fs_used, (unsigned)fs_tot,
            wifi_mac[0], wifi_mac[1], wifi_mac[2], wifi_mac[3], wifi_mac[4], wifi_mac[5],
            bt_mac[0], bt_mac[1], bt_mac[2], bt_mac[3], bt_mac[4], bt_mac[5]);
    } else if (strcmp(line, "bat") == 0) {
        int mv = -1, pct = -1;
        bool ok = bsp_battery_read(&mv, &pct);
        usb_cli_printf("@OK avail=%d mv=%d pct=%d\n", ok ? 1 : 0, mv, pct);
    } else if (strcmp(line, "btn") == 0) {
        usb_cli_printf("@OK mv=%d state=%d\n", bsp_button_raw_mv(), bsp_button_raw_state());
    } else if (strcmp(line, "i2c") == 0) {
        uint8_t addrs[16];
        int n = bsp_i2c_scan(addrs, 16);
        usb_cli_printf("@OK count=%d addrs=", n);
        for (int i = 0; i < n; i++) {
            usb_cli_printf("%s0x%02X", i ? "," : "", addrs[i]);
        }
        usb_cli_write("\n", 1);
    } else if (strcmp(line, "ls") == 0) {
        bsp_storage_list("", s_cli_buf, sizeof(s_cli_buf));
        for (char *p = s_cli_buf; *p; p++) {
            if (*p == '\n') *p = '|';
        }
        usb_cli_printf("@OK files=%s\n", s_cli_buf);
    } else if (strncmp(line, "cat ", 4) == 0) {
        int n = bsp_storage_read(line + 4, s_cli_buf, sizeof(s_cli_buf));
        if (n < 0) {
            usb_cli_printf("@ERR not_found\n");
        } else {
            usb_cli_printf("@DATA_BEGIN %d\n", n);
            usb_cli_write(s_cli_buf, (size_t)n);
            usb_cli_printf("\n@DATA_END\n");
        }
    } else if (strncmp(line, "put ", 4) == 0) {
        char *sp = strchr(line + 4, ' ');
        if (!sp) {
            usb_cli_printf("@ERR usage: put <path> <b64>\n");
        } else {
            *sp = '\0';
            int n = b64_decode(sp + 1, s_cli_raw, sizeof(s_cli_raw));
            if (n < 0 || !bsp_storage_write(line + 4, (const char *)s_cli_raw, (size_t)n)) {
                usb_cli_printf("@ERR write_failed\n");
            } else {
                usb_cli_printf("@OK wrote=%d\n", n);
            }
        }
    } else if (strncmp(line, "rm ", 3) == 0) {
        if (bsp_storage_delete(line + 3)) {
            usb_cli_printf("@OK deleted\n");
        } else {
            usb_cli_printf("@ERR delete_failed\n");
        }
    } else if (strncmp(line, "key ", 4) == 0) {
        const char *k = line + 4;
        int ev = BSP_KEY_NONE;
        if (strcmp(k, "up") == 0) ev = BSP_KEY_UP_SHORT;
        else if (strcmp(k, "down") == 0) ev = BSP_KEY_DOWN_SHORT;
        else if (strcmp(k, "ok") == 0) ev = BSP_KEY_OK_SHORT;
        else if (strcmp(k, "back") == 0) ev = BSP_KEY_OK_LONG;
        else if (strcmp(k, "dbl") == 0) ev = BSP_KEY_OK_DOUBLE;
        else if (strcmp(k, "uplong") == 0) ev = BSP_KEY_UP_LONG;
        else if (strcmp(k, "downlong") == 0) ev = BSP_KEY_DOWN_LONG;
        if (ev == BSP_KEY_NONE) {
            usb_cli_printf("@ERR unknown_key\n");
        } else {
            bsp_button_inject(ev);
            usb_cli_printf("@OK key=%d\n", ev);
        }
    } else if (strncmp(line, "audio ", 6) == 0) {
        const char *a = line + 6;
        if (strcmp(a, "beep") == 0) {
            bsp_audio_play_sfx(BSP_SFX_OK);
            usb_cli_printf("@OK audio_beep\n");
        } else if (strncmp(a, "tone ", 5) == 0) {
            int hz = 440, ms = 200;
            sscanf(a + 5, "%d %d", &hz, &ms);
            bsp_audio_tone(hz, ms);
            usb_cli_printf("@OK tone=%dHz,%dms\n", hz, ms);
        } else if (strncmp(a, "dtmf ", 5) == 0) {
            bsp_audio_dtmf(a[5], 160);
            usb_cli_printf("@OK dtmf=%c\n", a[5]);
        } else if (strncmp(a, "morse ", 6) == 0) {
            bsp_audio_morse(a + 6, (int)strlen(a + 6));
            usb_cli_printf("@OK morse\n");
        } else if (strncmp(a, "mute ", 5) == 0) {
            bsp_audio_set_mute(atoi(a + 5) != 0);
            usb_cli_printf("@OK mute=%d\n", bsp_audio_get_mute() ? 1 : 0);
        } else if (strncmp(a, "vol ", 4) == 0) {
            bsp_audio_set_volume(atoi(a + 4));
            usb_cli_printf("@OK vol=%d\n", bsp_audio_get_volume());
        } else {
            usb_cli_printf("@ERR unknown_audio\n");
        }
    } else if (strncmp(line, "wifi ", 5) == 0) {
        const char *w = line + 5;
        if (strcmp(w, "scan") == 0) {
            bool ok = radio_wifi_scan_start();
            usb_cli_printf("@OK wifi_scan=%d\n", ok ? 1 : 0);
        } else if (strcmp(w, "status") == 0) {
            usb_cli_printf("@OK state=%d ip=%s rssi=%d aps=%d sniff=%d ch=%d pps=%d bcn=%d prb=%d dat=%d\n",
                           radio_wifi_state(), radio_wifi_ip(), radio_wifi_rssi(),
                           radio_wifi_ap_count(), radio_wifi_sniff_active() ? 1 : 0,
                           radio_wifi_sniff_channel(), radio_wifi_sniff_pps(),
                           radio_wifi_sniff_stat(1), radio_wifi_sniff_stat(2), radio_wifi_sniff_stat(3));
        } else if (strcmp(w, "aps") == 0) {
            int n = radio_wifi_ap_count();
            usb_cli_printf("@OK count=%d\n", n);
            for (int i = 0; i < n; i++) {
                radio_ap_t ap;
                if (radio_wifi_get_ap(i, &ap)) {
                    usb_cli_printf("@AP %d ch=%d rssi=%d bssid=%s ssid=%s\n",
                                   i, ap.channel, ap.rssi, ap.bssid, ap.ssid);
                }
            }
        } else if (strcmp(w, "sniff on") == 0) {
            bool ok = radio_wifi_sniff_start(0);
            usb_cli_printf("@OK sniff=%d\n", ok ? 1 : 0);
        } else if (strcmp(w, "sniff off") == 0) {
            radio_wifi_sniff_stop();
            usb_cli_printf("@OK sniff=0\n");
        } else {
            usb_cli_printf("@ERR unknown_wifi\n");
        }
    } else if (strncmp(line, "ble ", 4) == 0) {
        const char *b = line + 4;
        if (strcmp(b, "scan") == 0) {
            bool ok = radio_ble_scan_start(8);
            usb_cli_printf("@OK ble_scan=%d\n", ok ? 1 : 0);
        } else if (strcmp(b, "stop") == 0) {
            radio_ble_scan_stop();
            radio_ble_beacon_stop();
            usb_cli_printf("@OK ble_stopped\n");
        } else if (strcmp(b, "status") == 0) {
            radio_ble_sort_rssi();
            int n = radio_ble_dev_count();
            usb_cli_printf("@OK scanning=%d devs=%d hid_conn=%d hid_adv=%d beacon=%d\n",
                           radio_ble_scan_active() ? 1 : 0, n,
                           hid_abs_connected_count(), hid_abs_advertising() ? 1 : 0,
                           radio_ble_beacon_active() ? 1 : 0);
            for (int i = 0; i < n && i < 12; i++) {
                radio_ble_dev_t d;
                if (radio_ble_get_dev(i, &d)) {
                    usb_cli_printf("@BLE %d rssi=%d bda=%s vendor=%s name=%s\n",
                                   i, d.rssi, d.bda_str, d.vendor, d.name[0] ? d.name : "-");
                }
            }
        } else if (strcmp(b, "hid on") == 0) {
            hid_abs_set_advertising(true);
            usb_cli_printf("@OK hid_adv=1\n");
        } else if (strcmp(b, "hid off") == 0) {
            hid_abs_set_advertising(false);
            usb_cli_printf("@OK hid_adv=0\n");
        } else {
            usb_cli_printf("@ERR unknown_ble\n");
        }
    } else if (strcmp(line, "screen") == 0) {
        xu_host_request_screenshot();
    } else if (strcmp(line, "reboot") == 0) {
        usb_cli_printf("@OK rebooting\n");
        vTaskDelay(pdMS_TO_TICKS(100));
        esp_restart();
    } else {
        usb_cli_printf("@ERR unknown_cmd:%s\n", line);
    }
}

static void cli_task(void *arg) {
    (void)arg;
    int len = 0;
    uint8_t rx[64];
    while (1) {
        int n = usb_serial_jtag_read_bytes(rx, sizeof(rx), pdMS_TO_TICKS(30));
        for (int i = 0; i < n; i++) {
            char c = (char)rx[i];
            if (c == '\r' || c == '\n') {
                if (len > 0) {
                    s_cli_line[len] = '\0';
                    handle_cmd(s_cli_line);
                    len = 0;
                }
            } else if (len < (int)sizeof(s_cli_line) - 1) {
                s_cli_line[len++] = c;
            }
        }
    }
}

bool usb_cli_start(void) {
    usb_serial_jtag_driver_config_t cfg = {
        .tx_buffer_size = 2048,
        .rx_buffer_size = 1536,
    };
    esp_err_t err = usb_serial_jtag_driver_install(&cfg);
    if (err != ESP_OK && err != ESP_ERR_INVALID_STATE) {
        ESP_LOGE(TAG, "usb_serial_jtag_driver_install failed: %s", esp_err_to_name(err));
        return false;
    }
    usb_serial_jtag_vfs_use_driver();
    s_driver_ok = true;
    ESP_LOGI(TAG, "USB Serial/JTAG CLI ready");
    return xTaskCreate(cli_task, "usb_cli", 4096, NULL, 4, NULL) == pdPASS;
}
