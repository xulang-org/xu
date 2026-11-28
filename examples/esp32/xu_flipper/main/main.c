#include <stdio.h>

#include "bsp_audio.h"
#include "bsp_battery.h"
#include "bsp_button.h"
#include "bsp_i2c.h"
#include "bsp_lcd.h"
#include "bsp_storage.h"
#include "esp_log.h"
#include "esp_mac.h"
#include "esp_system.h"
#include "hid_abs.h"
#include "nvs.h"
#include "nvs_flash.h"
#include "radio_wifi.h"
#include "sdkconfig.h"
#include "usb_cli.h"
#include "xu_host.h"

static const char *TAG = "xu_zero";

static void load_saved_identity(void) {
    uint8_t mac[6] = {0};
    esp_read_mac(mac, ESP_MAC_BT);
    char bt_mac[18];
    snprintf(bt_mac, sizeof(bt_mac), "%02X:%02X:%02X:%02X:%02X:%02X",
             mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]);

    char hid[32] = CONFIG_XU_HID_NAME;
    char nfc[96] = CONFIG_XU_NFC_URL;

    nvs_handle_t h;
    if (nvs_open("xu_zero", NVS_READONLY, &h) == ESP_OK) {
        size_t l = sizeof(hid); nvs_get_str(h, "hid_name", hid, &l);
        l = sizeof(nfc); nvs_get_str(h, "nfc_url", nfc, &l);
        nvs_close(h);
    }
    xu_host_set_identity(hid, bt_mac, nfc);
}

void app_main(void) {
    esp_err_t err = nvs_flash_init();
    if (err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        ESP_ERROR_CHECK(nvs_flash_init());
    }

    ESP_LOGI(TAG, "XU-ZERO Cyber OS booting on ESP32-C3 (FoloToy AI Passport)");
    load_saved_identity();

    int saved_bri = bsp_nvs_get_int("bri", 85);
    int saved_vol = bsp_nvs_get_int("vol", 75);
    int saved_mute = bsp_nvs_get_int("mute", 0);

    if (!bsp_lcd_start()) {
        ESP_LOGW(TAG, "LCD unavailable; running headless");
    } else {
        bsp_lcd_set_brightness(saved_bri);
        bsp_lcd_text(52, 136, "XU-ZERO", 7, 0xF9CB, 0x0841, 2);
        bsp_lcd_text(40, 174, "Booting Cyber OS...", 19, 0x63B1, 0x0841, 0);
    }

    bsp_storage_init();
    bsp_i2c_init();
    bsp_battery_init();
    bsp_audio_init();
    bsp_audio_set_volume(saved_vol);
    bsp_audio_set_mute(saved_mute != 0);
    bsp_button_init();

    if (!xu_host_init()) {
        ESP_LOGE(TAG, "Failed to allocate Xu heap");
        return;
    }
    ESP_LOGI(TAG, "free_heap after xu_host_init: %u", (unsigned)esp_get_free_heap_size());

    radio_wifi_init();
    ESP_LOGI(TAG, "free_heap after radio_wifi_init: %u", (unsigned)esp_get_free_heap_size());

    hid_abs_start(CONFIG_XU_HID_NAME);
    ESP_LOGI(TAG, "free_heap after hid_abs_start: %u", (unsigned)esp_get_free_heap_size());

    if (!xu_host_start()) {
        ESP_LOGE(TAG, "Failed to start Xu runtime");
        return;
    }
    ESP_LOGI(TAG, "free_heap after xu_host_start: %u", (unsigned)esp_get_free_heap_size());

    usb_cli_start();
    bsp_audio_play_sfx(BSP_SFX_BOOT);
    ESP_LOGI(TAG, "XU-ZERO ready (NFC=%s, free_heap=%u)",
             xu_host_nfc_uri(), (unsigned)esp_get_free_heap_size());
}
