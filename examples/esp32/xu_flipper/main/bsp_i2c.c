#include "bsp_i2c.h"
#include "bsp_pins.h"
#include "esp_log.h"

static const char *TAG = "bsp_i2c";
static i2c_master_bus_handle_t s_bus = NULL;
static uint8_t s_found[16];
static int s_found_count = 0;

bool bsp_i2c_init(void) {
    if (s_bus) {
        return true;
    }
    i2c_master_bus_config_t cfg = {
        .i2c_port = BSP_I2C_PORT,
        .sda_io_num = BSP_I2C_SDA,
        .scl_io_num = BSP_I2C_SCL,
        .clk_source = I2C_CLK_SRC_DEFAULT,
        .glitch_ignore_cnt = 7,
        .flags.enable_internal_pullup = true,
    };
    esp_err_t err = i2c_new_master_bus(&cfg, &s_bus);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "i2c_new_master_bus failed: %s", esp_err_to_name(err));
        s_bus = NULL;
        return false;
    }
    s_found_count = bsp_i2c_scan(s_found, (int)sizeof(s_found));
    ESP_LOGI(TAG, "I2C0 ready (SDA=%d SCL=%d), %d device(s) found", BSP_I2C_SDA, BSP_I2C_SCL, s_found_count);
    for (int i = 0; i < s_found_count; i++) {
        ESP_LOGI(TAG, "  I2C device at 0x%02X", s_found[i]);
    }
    return true;
}

i2c_master_bus_handle_t bsp_i2c_bus(void) {
    return s_bus;
}

int bsp_i2c_scan(uint8_t *addrs_out, int max_addrs) {
    if (!s_bus) {
        return 0;
    }
    int n = 0;
    for (uint16_t addr = 0x08; addr <= 0x77; addr++) {
        if (i2c_master_probe(s_bus, addr, 20) == ESP_OK) {
            if (addrs_out && n < max_addrs) {
                addrs_out[n] = (uint8_t)addr;
            }
            n++;
        }
    }
    return n;
}

int bsp_i2c_device_count(void) {
    return s_found_count;
}

bool bsp_i2c_has_addr(uint8_t addr7) {
    for (int i = 0; i < s_found_count; i++) {
        if (s_found[i] == addr7) {
            return true;
        }
    }
    return false;
}
