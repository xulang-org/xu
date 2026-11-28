#include "bsp_battery.h"
#include "bsp_i2c.h"
#include "bsp_pins.h"
#include "esp_log.h"
#include "esp_timer.h"

static const char *TAG = "bsp_bat";

#define CW2017_REG_VERSION 0x00
#define CW2017_REG_VCELL_H 0x02
#define CW2017_REG_SOC_H   0x04
#define CW2017_REG_MODE    0x08

static i2c_master_dev_handle_t s_dev = NULL;
static bool s_avail = false;
static int s_cached_mv = -1;
static int s_cached_pct = -1;
static int64_t s_last_read_us = 0;

static esp_err_t cw_read_reg(uint8_t reg, uint8_t *buf, size_t len) {
    return i2c_master_transmit_receive(s_dev, &reg, 1, buf, len, 50);
}

static esp_err_t cw_write_reg(uint8_t reg, uint8_t val) {
    uint8_t data[2] = {reg, val};
    return i2c_master_transmit(s_dev, data, 2, 50);
}

bool bsp_battery_init(void) {
    i2c_master_bus_handle_t bus = bsp_i2c_bus();
    if (!bus) {
        return false;
    }
    if (i2c_master_probe(bus, BSP_I2C_ADDR_CW2017, 30) != ESP_OK) {
        ESP_LOGW(TAG, "CW2017 (0x%02X) not detected on I2C0", BSP_I2C_ADDR_CW2017);
        s_avail = false;
        return false;
    }
    i2c_device_config_t dev_cfg = {
        .dev_addr_length = I2C_ADDR_BIT_LEN_7,
        .device_address = BSP_I2C_ADDR_CW2017,
        .scl_speed_hz = BSP_I2C_FREQ_HZ,
    };
    if (i2c_master_bus_add_device(bus, &dev_cfg, &s_dev) != ESP_OK) {
        ESP_LOGE(TAG, "add CW2017 device failed");
        s_avail = false;
        return false;
    }
    uint8_t ver = 0;
    uint8_t mode = 0;
    if (cw_read_reg(CW2017_REG_VERSION, &ver, 1) == ESP_OK) {
        if (cw_read_reg(CW2017_REG_MODE, &mode, 1) == ESP_OK && (mode & 0xC0) != 0) {
            cw_write_reg(CW2017_REG_MODE, 0x00);
        }
        s_avail = true;
        bsp_battery_read(&s_cached_mv, &s_cached_pct);
        ESP_LOGI(TAG, "CW2017 ready (ver=0x%02X, %d mV, %d%%)", ver, s_cached_mv, s_cached_pct);
        return true;
    }
    s_avail = false;
    return false;
}

bool bsp_battery_available(void) {
    return s_avail;
}

bool bsp_battery_read(int *mv_out, int *pct_out) {
    if (!s_avail || !s_dev) {
        if (mv_out) *mv_out = -1;
        if (pct_out) *pct_out = -1;
        return false;
    }
    int64_t now = esp_timer_get_time();
    if (s_last_read_us != 0 && (now - s_last_read_us) < 2000000LL) {
        if (mv_out) *mv_out = s_cached_mv;
        if (pct_out) *pct_out = s_cached_pct;
        return true;
    }
    uint8_t buf[4] = {0};
    if (cw_read_reg(CW2017_REG_VCELL_H, buf, 4) != ESP_OK) {
        if (mv_out) *mv_out = s_cached_mv;
        if (pct_out) *pct_out = s_cached_pct;
        return false;
    }
    uint16_t raw14 = (uint16_t)(((buf[0] & 0x3F) << 8) | buf[1]);
    int mv = (int)((raw14 * 5) / 16); /* 312.5 uV per LSB */
    int pct = (int)buf[2];
    if (pct > 100) {
        pct = -1;
    }
    s_cached_mv = mv;
    s_cached_pct = pct;
    s_last_read_us = now;
    if (mv_out) *mv_out = mv;
    if (pct_out) *pct_out = pct;
    return true;
}

int bsp_battery_mv(void) {
    int mv = -1;
    bsp_battery_read(&mv, NULL);
    return mv;
}

int bsp_battery_pct(void) {
    int pct = -1;
    bsp_battery_read(NULL, &pct);
    return pct;
}
