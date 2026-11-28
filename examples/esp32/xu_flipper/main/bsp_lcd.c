#include "bsp_lcd.h"
#include "bsp_pins.h"
#include "usb_cli.h"

#include <stdio.h>
#include <string.h>

#include "driver/gpio.h"
#include "driver/ledc.h"
#include "driver/spi_master.h"
#include "driver/usb_serial_jtag.h"
#include "esp_heap_caps.h"
#include "esp_lcd_panel_io.h"
#include "esp_lcd_panel_ops.h"
#include "esp_lcd_panel_st7789.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"

static const char *TAG = "bsp_lcd";

#define LCD_HOST SPI2_HOST
#define LCD_SCLK CONFIG_XU_LCD_SCLK
#define LCD_MOSI CONFIG_XU_LCD_MOSI
#define LCD_CS   CONFIG_XU_LCD_CS
#define LCD_DC   CONFIG_XU_LCD_DC
#define LCD_RST  CONFIG_XU_LCD_RST
#define LCD_BL   CONFIG_XU_LCD_BL
#define LCD_PCLK_HZ CONFIG_XU_LCD_PCLK_HZ
#define LCD_MADCTL CONFIG_XU_LCD_MADCTL
#if CONFIG_XU_LCD_INVERT
#define LCD_INVERT true
#else
#define LCD_INVERT false
#endif

#define BAND_H 16
#define BL_LEDC_MODE    LEDC_LOW_SPEED_MODE
#define BL_LEDC_TIMER   LEDC_TIMER_0
#define BL_LEDC_CHANNEL LEDC_CHANNEL_0
#define BL_LEDC_RES     LEDC_TIMER_10_BIT
#define BL_LEDC_FREQ_HZ 20000

static esp_lcd_panel_handle_t s_panel = NULL;
static esp_lcd_panel_io_handle_t s_io = NULL;
static uint16_t *s_buf = NULL;
static SemaphoreHandle_t s_flush_done = NULL;
static bool s_broken = false;
static int s_brightness = 85;
static bool s_capturing = false;

/* Compact 8x8 ASCII font (0x20..0x7E), MSB = leftmost pixel, 8 rows per glyph. */
static const uint8_t s_font8x8[95][8] = {
    {0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00}, /* 0x20 ' ' */
    {0x18,0x3C,0x3C,0x18,0x18,0x00,0x18,0x00}, /* 0x21 '!' */
    {0x36,0x36,0x14,0x00,0x00,0x00,0x00,0x00}, /* 0x22 '"' */
    {0x36,0x36,0x7F,0x36,0x7F,0x36,0x36,0x00}, /* 0x23 '#' */
    {0x0C,0x3E,0x03,0x1E,0x30,0x1F,0x0C,0x00}, /* 0x24 '$' */
    {0x00,0x63,0x33,0x18,0x0C,0x66,0x63,0x00}, /* 0x25 '%' */
    {0x1C,0x36,0x1C,0x6E,0x3B,0x33,0x6E,0x00}, /* 0x26 '&' */
    {0x06,0x06,0x03,0x00,0x00,0x00,0x00,0x00}, /* 0x27 '\'' */
    {0x18,0x0C,0x06,0x06,0x06,0x0C,0x18,0x00}, /* 0x28 '(' */
    {0x06,0x0C,0x18,0x18,0x18,0x0C,0x06,0x00}, /* 0x29 ')' */
    {0x00,0x66,0x3C,0xFF,0x3C,0x66,0x00,0x00}, /* 0x2A '*' */
    {0x00,0x0C,0x0C,0x3F,0x0C,0x0C,0x00,0x00}, /* 0x2B '+' */
    {0x00,0x00,0x00,0x00,0x00,0x0C,0x0C,0x06}, /* 0x2C ',' */
    {0x00,0x00,0x00,0x3F,0x00,0x00,0x00,0x00}, /* 0x2D '-' */
    {0x00,0x00,0x00,0x00,0x00,0x0C,0x0C,0x00}, /* 0x2E '.' */
    {0x60,0x30,0x18,0x0C,0x06,0x03,0x01,0x00}, /* 0x2F '/' */
    {0x3E,0x63,0x73,0x7B,0x6F,0x67,0x3E,0x00}, /* 0x30 '0' */
    {0x0C,0x0E,0x0C,0x0C,0x0C,0x0C,0x3F,0x00}, /* 0x31 '1' */
    {0x1E,0x33,0x30,0x1C,0x06,0x33,0x3F,0x00}, /* 0x32 '2' */
    {0x1E,0x33,0x30,0x1C,0x30,0x33,0x1E,0x00}, /* 0x33 '3' */
    {0x38,0x3C,0x36,0x33,0x7F,0x30,0x78,0x00}, /* 0x34 '4' */
    {0x3F,0x03,0x1F,0x30,0x30,0x33,0x1E,0x00}, /* 0x35 '5' */
    {0x1C,0x06,0x03,0x1F,0x33,0x33,0x1E,0x00}, /* 0x36 '6' */
    {0x3F,0x33,0x30,0x18,0x0C,0x0C,0x0C,0x00}, /* 0x37 '7' */
    {0x1E,0x33,0x33,0x1E,0x33,0x33,0x1E,0x00}, /* 0x38 '8' */
    {0x1E,0x33,0x33,0x3E,0x30,0x18,0x0E,0x00}, /* 0x39 '9' */
    {0x00,0x0C,0x0C,0x00,0x00,0x0C,0x0C,0x00}, /* 0x3A ':' */
    {0x00,0x0C,0x0C,0x00,0x00,0x0C,0x0C,0x06}, /* 0x3B ';' */
    {0x18,0x0C,0x06,0x03,0x06,0x0C,0x18,0x00}, /* 0x3C '<' */
    {0x00,0x00,0x3F,0x00,0x00,0x3F,0x00,0x00}, /* 0x3D '=' */
    {0x06,0x0C,0x18,0x30,0x18,0x0C,0x06,0x00}, /* 0x3E '>' */
    {0x1E,0x33,0x30,0x18,0x0C,0x00,0x0C,0x00}, /* 0x3F '?' */
    {0x3E,0x63,0x7B,0x7B,0x7B,0x03,0x1E,0x00}, /* 0x40 '@' */
    {0x0C,0x1E,0x33,0x33,0x3F,0x33,0x33,0x00}, /* 0x41 'A' */
    {0x3F,0x66,0x66,0x3E,0x66,0x66,0x3F,0x00}, /* 0x42 'B' */
    {0x3C,0x66,0x03,0x03,0x03,0x66,0x3C,0x00}, /* 0x43 'C' */
    {0x1F,0x36,0x66,0x66,0x66,0x36,0x1F,0x00}, /* 0x44 'D' */
    {0x7F,0x46,0x16,0x1E,0x16,0x46,0x7F,0x00}, /* 0x45 'E' */
    {0x7F,0x46,0x16,0x1E,0x16,0x06,0x0F,0x00}, /* 0x46 'F' */
    {0x3C,0x66,0x03,0x03,0x73,0x66,0x7C,0x00}, /* 0x47 'G' */
    {0x33,0x33,0x33,0x3F,0x33,0x33,0x33,0x00}, /* 0x48 'H' */
    {0x1E,0x0C,0x0C,0x0C,0x0C,0x0C,0x1E,0x00}, /* 0x49 'I' */
    {0x78,0x30,0x30,0x30,0x33,0x33,0x1E,0x00}, /* 0x4A 'J' */
    {0x67,0x66,0x36,0x1E,0x36,0x66,0x67,0x00}, /* 0x4B 'K' */
    {0x0F,0x06,0x06,0x06,0x46,0x66,0x7F,0x00}, /* 0x4C 'L' */
    {0x63,0x77,0x7F,0x7F,0x6B,0x63,0x63,0x00}, /* 0x4D 'M' */
    {0x63,0x67,0x6F,0x7B,0x73,0x63,0x63,0x00}, /* 0x4E 'N' */
    {0x1C,0x36,0x63,0x63,0x63,0x36,0x1C,0x00}, /* 0x4F 'O' */
    {0x3F,0x66,0x66,0x3E,0x06,0x06,0x0F,0x00}, /* 0x50 'P' */
    {0x1E,0x33,0x33,0x33,0x3B,0x1E,0x38,0x00}, /* 0x51 'Q' */
    {0x3F,0x66,0x66,0x3E,0x36,0x66,0x67,0x00}, /* 0x52 'R' */
    {0x1E,0x33,0x07,0x0E,0x38,0x33,0x1E,0x00}, /* 0x53 'S' */
    {0x3F,0x2D,0x0C,0x0C,0x0C,0x0C,0x1E,0x00}, /* 0x54 'T' */
    {0x33,0x33,0x33,0x33,0x33,0x33,0x3F,0x00}, /* 0x55 'U' */
    {0x33,0x33,0x33,0x33,0x33,0x1E,0x0C,0x00}, /* 0x56 'V' */
    {0x63,0x63,0x63,0x6B,0x7F,0x77,0x63,0x00}, /* 0x57 'W' */
    {0x63,0x63,0x36,0x1C,0x1C,0x36,0x63,0x00}, /* 0x58 'X' */
    {0x33,0x33,0x33,0x1E,0x0C,0x0C,0x1E,0x00}, /* 0x59 'Y' */
    {0x7F,0x63,0x31,0x18,0x4C,0x66,0x7F,0x00}, /* 0x5A 'Z' */
    {0x1E,0x06,0x06,0x06,0x06,0x06,0x1E,0x00}, /* 0x5B '[' */
    {0x03,0x06,0x0C,0x18,0x30,0x60,0x40,0x00}, /* 0x5C '\' */
    {0x1E,0x18,0x18,0x18,0x18,0x18,0x1E,0x00}, /* 0x5D ']' */
    {0x08,0x1C,0x36,0x63,0x00,0x00,0x00,0x00}, /* 0x5E '^' */
    {0x00,0x00,0x00,0x00,0x00,0x00,0x00,0xFF}, /* 0x5F '_' */
    {0x0C,0x0C,0x18,0x00,0x00,0x00,0x00,0x00}, /* 0x60 '`' */
    {0x00,0x00,0x1E,0x30,0x3E,0x33,0x6E,0x00}, /* 0x61 'a' */
    {0x07,0x06,0x06,0x3E,0x66,0x66,0x3B,0x00}, /* 0x62 'b' */
    {0x00,0x00,0x1E,0x33,0x03,0x33,0x1E,0x00}, /* 0x63 'c' */
    {0x38,0x30,0x30,0x3E,0x33,0x33,0x6E,0x00}, /* 0x64 'd' */
    {0x00,0x00,0x1E,0x33,0x3F,0x03,0x1E,0x00}, /* 0x65 'e' */
    {0x1C,0x36,0x06,0x0F,0x06,0x06,0x0F,0x00}, /* 0x66 'f' */
    {0x00,0x00,0x6E,0x33,0x33,0x3E,0x30,0x1F}, /* 0x67 'g' */
    {0x07,0x06,0x36,0x6E,0x66,0x66,0x67,0x00}, /* 0x68 'h' */
    {0x0C,0x00,0x0E,0x0C,0x0C,0x0C,0x1E,0x00}, /* 0x69 'i' */
    {0x30,0x00,0x30,0x30,0x30,0x33,0x33,0x1E}, /* 0x6A 'j' */
    {0x07,0x06,0x66,0x36,0x1E,0x36,0x67,0x00}, /* 0x6B 'k' */
    {0x0E,0x0C,0x0C,0x0C,0x0C,0x0C,0x1E,0x00}, /* 0x6C 'l' */
    {0x00,0x00,0x33,0x7F,0x7F,0x6B,0x63,0x00}, /* 0x6D 'm' */
    {0x00,0x00,0x1F,0x33,0x33,0x33,0x33,0x00}, /* 0x6E 'n' */
    {0x00,0x00,0x1E,0x33,0x33,0x33,0x1E,0x00}, /* 0x6F 'o' */
    {0x00,0x00,0x3B,0x66,0x66,0x3E,0x06,0x0F}, /* 0x70 'p' */
    {0x00,0x00,0x6E,0x33,0x33,0x3E,0x30,0x78}, /* 0x71 'q' */
    {0x00,0x00,0x3B,0x6E,0x66,0x06,0x0F,0x00}, /* 0x72 'r' */
    {0x00,0x00,0x3E,0x03,0x1E,0x30,0x1F,0x00}, /* 0x73 's' */
    {0x08,0x0C,0x3E,0x0C,0x0C,0x2C,0x18,0x00}, /* 0x74 't' */
    {0x00,0x00,0x33,0x33,0x33,0x33,0x6E,0x00}, /* 0x75 'u' */
    {0x00,0x00,0x33,0x33,0x33,0x1E,0x0C,0x00}, /* 0x76 'v' */
    {0x00,0x00,0x63,0x6B,0x7F,0x7F,0x36,0x00}, /* 0x77 'w' */
    {0x00,0x00,0x63,0x36,0x1C,0x36,0x63,0x00}, /* 0x78 'x' */
    {0x00,0x00,0x33,0x33,0x33,0x3E,0x30,0x1F}, /* 0x79 'y' */
    {0x00,0x00,0x3F,0x19,0x0C,0x26,0x3F,0x00}, /* 0x7A 'z' */
    {0x38,0x0C,0x0C,0x07,0x0C,0x0C,0x38,0x00}, /* 0x7B '{' */
    {0x18,0x18,0x18,0x00,0x18,0x18,0x18,0x00}, /* 0x7C '|' */
    {0x07,0x0C,0x0C,0x38,0x0C,0x0C,0x07,0x00}, /* 0x7D '}' */
    {0x6E,0x3B,0x00,0x00,0x00,0x00,0x00,0x00}, /* 0x7E '~' */
};

/* Note: above 8x8 glyphs are stored LSB-left (bit 0 = leftmost pixel, classic font8x8_basic)! */

static bool on_flush_done(esp_lcd_panel_io_handle_t io, esp_lcd_panel_io_event_data_t *edata, void *ctx) {
    (void)io; (void)edata; (void)ctx;
    BaseType_t woken = pdFALSE;
    xSemaphoreGiveFromISR(s_flush_done, &woken);
    return woken == pdTRUE;
}

static bool pin_is_reserved(int pin) {
    if (pin >= 12 && pin <= 19) return true;
#ifdef CONFIG_ESP_CONSOLE_UART_DEFAULT
    if (pin >= 20 && pin <= 21) return true;
#endif
    return false;
}

static bool pins_are_usable(void) {
    const int pins[] = {LCD_SCLK, LCD_MOSI, LCD_CS, LCD_DC, LCD_RST, LCD_BL};
    for (size_t i = 0; i < sizeof(pins) / sizeof(pins[0]); i++) {
        if (pins[i] >= 0 && pin_is_reserved(pins[i])) {
            ESP_LOGE(TAG, "GPIO%d reserved on C3", pins[i]);
            return false;
        }
    }
    return true;
}

typedef struct {
    uint8_t cmd;
    uint8_t data[16];
    uint8_t len;
    uint16_t delay_ms;
} st_init_cmd_t;

static const st_init_cmd_t ST7789P3_CMDS[] = {
    {0xB2, {0x05, 0x05, 0x00, 0x33, 0x33}, 5, 0},
    {0xB7, {0x35}, 1, 0},
    {0xBB, {0x21}, 1, 0},
    {0xC0, {0x2C}, 1, 0},
    {0xC2, {0x01}, 1, 0},
    {0xC3, {0x0B}, 1, 0},
    {0xC4, {0x20}, 1, 0},
    {0xC6, {0x0F}, 1, 0},
    {0xD0, {0xA7, 0xA1}, 2, 0},
    {0xD0, {0xA4, 0xA1}, 2, 0},
    {0xD6, {0xA1}, 1, 0},
    {0xE0, {0xD0, 0x04, 0x08, 0x0A, 0x09, 0x05, 0x2D, 0x43,
            0x49, 0x09, 0x16, 0x15, 0x26, 0x2B}, 14, 0},
    {0xE1, {0xD0, 0x03, 0x09, 0x0A, 0x0A, 0x06, 0x2E, 0x44,
            0x40, 0x3A, 0x15, 0x15, 0x26, 0x2A}, 14, 10},
};

static bool vendor_init(void) {
    for (size_t i = 0; i < sizeof(ST7789P3_CMDS) / sizeof(ST7789P3_CMDS[0]); i++) {
        const st_init_cmd_t *c = &ST7789P3_CMDS[i];
        if (esp_lcd_panel_io_tx_param(s_io, c->cmd, c->data, c->len) != ESP_OK) {
            return false;
        }
        if (c->delay_ms) vTaskDelay(pdMS_TO_TICKS(c->delay_ms));
    }
    return true;
}

static bool backlight_init(void) {
    if (LCD_BL < 0) return true;
    ledc_timer_config_t timer = {
        .speed_mode = BL_LEDC_MODE,
        .timer_num = BL_LEDC_TIMER,
        .duty_resolution = BL_LEDC_RES,
        .freq_hz = BL_LEDC_FREQ_HZ,
        .clk_cfg = LEDC_AUTO_CLK,
    };
    if (ledc_timer_config(&timer) != ESP_OK) return false;
    ledc_channel_config_t ch = {
        .gpio_num = LCD_BL,
        .speed_mode = BL_LEDC_MODE,
        .channel = BL_LEDC_CHANNEL,
        .timer_sel = BL_LEDC_TIMER,
        .duty = 0,
        .hpoint = 0,
    };
    return ledc_channel_config(&ch) == ESP_OK;
}

void bsp_lcd_set_brightness(int pct) {
    if (pct < 0) pct = 0;
    if (pct > 100) pct = 100;
    s_brightness = pct;
    if (LCD_BL < 0) return;
    uint32_t max_duty = (1u << BL_LEDC_RES) - 1u;
    uint32_t duty = (max_duty * (uint32_t)pct) / 100u;
    ledc_set_duty(BL_LEDC_MODE, BL_LEDC_CHANNEL, duty);
    ledc_update_duty(BL_LEDC_MODE, BL_LEDC_CHANNEL);
}

int bsp_lcd_get_brightness(void) {
    return s_brightness;
}

static void capture_emit_pixels_rle(int x, int y, int w, int h, const uint16_t *wire_buf) {
    if (!s_capturing || !usb_serial_jtag_is_connected()) return;
    char line[256];
    int pos = snprintf(line, sizeof(line), "@P %d %d %d %d ", x, y, w, h);
    int total = w * h;
    int i = 0;
    while (i < total) {
        uint16_t col = __builtin_bswap16(wire_buf[i]);
        int run = 1;
        while (i + run < total && run < 255 && __builtin_bswap16(wire_buf[i + run]) == col) {
            run++;
        }
        if (pos + 8 >= (int)sizeof(line)) {
            usb_cli_write(line, (size_t)pos);
            pos = 0;
        }
        pos += snprintf(line + pos, sizeof(line) - (size_t)pos, "%02X%04X", run, col);
        i += run;
    }
    if (pos > 0) {
        usb_cli_write(line, (size_t)pos);
    }
    usb_cli_write("\n", 1);
}

static bool flush_at(int x, int y, int w, int h, const uint16_t *buf) {
    if (!s_panel || s_broken) return false;
    if (esp_lcd_panel_draw_bitmap(s_panel, x, y, x + w, y + h, buf) != ESP_OK) {
        return false;
    }
    if (xSemaphoreTake(s_flush_done, pdMS_TO_TICKS(200)) != pdTRUE) {
        ESP_LOGE(TAG, "panel flush timed out");
        s_broken = true;
        s_panel = NULL;
        return false;
    }
    return true;
}

static bool in_bounds(int x, int y, int w, int h) {
    return s_panel && !s_broken && w > 0 && h > 0 && x >= 0 && y >= 0 &&
           x + w <= BSP_LCD_WIDTH && y + h <= BSP_LCD_HEIGHT;
}

bool bsp_lcd_start(void) {
    if (!pins_are_usable()) return false;
    if (!backlight_init()) return false;

    spi_bus_config_t bus = {
        .sclk_io_num = LCD_SCLK,
        .mosi_io_num = LCD_MOSI,
        .miso_io_num = -1,
        .quadwp_io_num = -1,
        .quadhd_io_num = -1,
        .max_transfer_sz = BSP_LCD_WIDTH * BAND_H * sizeof(uint16_t),
    };
    if (spi_bus_initialize(LCD_HOST, &bus, SPI_DMA_CH_AUTO) != ESP_OK) return false;

    s_flush_done = xSemaphoreCreateBinary();
    esp_lcd_panel_io_spi_config_t io_cfg = {
        .dc_gpio_num = LCD_DC,
        .cs_gpio_num = LCD_CS,
        .pclk_hz = LCD_PCLK_HZ,
        .lcd_cmd_bits = 8,
        .lcd_param_bits = 8,
        .spi_mode = 0,
        .trans_queue_depth = 4,
        .on_color_trans_done = on_flush_done,
    };
    if (esp_lcd_new_panel_io_spi((esp_lcd_spi_bus_handle_t)LCD_HOST, &io_cfg, &s_io) != ESP_OK) return false;

    esp_lcd_panel_dev_config_t panel_cfg = {
        .reset_gpio_num = LCD_RST,
        .rgb_ele_order = LCD_RGB_ELEMENT_ORDER_RGB,
        .bits_per_pixel = 16,
    };
    if (esp_lcd_new_panel_st7789(s_io, &panel_cfg, &s_panel) != ESP_OK) return false;

    esp_lcd_panel_reset(s_panel);
    if (LCD_RST < 0) vTaskDelay(pdMS_TO_TICKS(120));
    if (esp_lcd_panel_init(s_panel) != ESP_OK) return false;
    if (!vendor_init()) return false;

    esp_lcd_panel_io_tx_param(s_io, 0x36, (uint8_t[]){LCD_MADCTL}, 1);
    esp_lcd_panel_invert_color(s_panel, LCD_INVERT);
    esp_lcd_panel_set_gap(s_panel, 0, 0);
    esp_lcd_panel_disp_on_off(s_panel, true);

    s_buf = heap_caps_malloc(BSP_LCD_WIDTH * BAND_H * sizeof(uint16_t), MALLOC_CAP_DMA);
    if (!s_buf) return false;

    bsp_lcd_fill(0, 0, BSP_LCD_WIDTH, BSP_LCD_HEIGHT, 0x0841);
    bsp_lcd_set_brightness(s_brightness);
    ESP_LOGI(TAG, "ST7789P3 %dx%d ready (80MHz DMA)", BSP_LCD_WIDTH, BSP_LCD_HEIGHT);
    return true;
}

bool bsp_lcd_active(void) {
    return s_panel != NULL && !s_broken;
}

bool bsp_lcd_fill(int x, int y, int w, int h, uint16_t color) {
    if (x < 0) { w += x; x = 0; }
    if (y < 0) { h += y; y = 0; }
    if (x + w > BSP_LCD_WIDTH) w = BSP_LCD_WIDTH - x;
    if (y + h > BSP_LCD_HEIGHT) h = BSP_LCD_HEIGHT - y;
    if (!in_bounds(x, y, w, h)) return true;

    if (s_capturing && usb_serial_jtag_is_connected()) {
        usb_cli_printf("@F %d %d %d %d %04X\n", x, y, w, h, color);
    }

    uint16_t wire = __builtin_bswap16(color);
    int max_rows = (BSP_LCD_WIDTH * BAND_H) / w;
    if (max_rows < 1) max_rows = 1;
    while (h > 0) {
        int rows = h < max_rows ? h : max_rows;
        int n = w * rows;
        for (int i = 0; i < n; i++) s_buf[i] = wire;
        if (!flush_at(x, y, w, rows, s_buf)) return false;
        y += rows;
        h -= rows;
    }
    return true;
}

bool bsp_lcd_hline(int x, int y, int w, uint16_t color) {
    return bsp_lcd_fill(x, y, w, 1, color);
}

bool bsp_lcd_vline(int x, int y, int h, uint16_t color) {
    return bsp_lcd_fill(x, y, 1, h, color);
}

bool bsp_lcd_rect(int x, int y, int w, int h, uint16_t color) {
    if (w <= 0 || h <= 0) return true;
    bsp_lcd_fill(x, y, w, 1, color);
    if (h > 1) bsp_lcd_fill(x, y + h - 1, w, 1, color);
    if (h > 2) {
        bsp_lcd_fill(x, y + 1, 1, h - 2, color);
        if (w > 1) bsp_lcd_fill(x + w - 1, y + 1, 1, h - 2, color);
    }
    return true;
}

bool bsp_lcd_fill_round(int x, int y, int w, int h, int r, uint16_t color) {
    if (r <= 1 || w < 4 || h < 4) {
        return bsp_lcd_fill(x, y, w, h, color);
    }
    bsp_lcd_fill(x + 1, y, w - 2, 1, color);
    bsp_lcd_fill(x, y + 1, w, h - 2, color);
    bsp_lcd_fill(x + 1, y + h - 1, w - 2, 1, color);
    return true;
}

bool bsp_lcd_text(int x, int y, const char *text, int len, uint16_t fg, int32_t bg, int scale) {
    if (!text || len <= 0 || !s_panel || s_broken) return true;
    int sx = (scale == 0) ? 1 : ((scale == 1) ? 1 : 2);
    int sy = (scale == 0) ? 1 : ((scale == 1) ? 2 : 2);
    if (scale >= 3) { sx = 2; sy = 3; }

    int gw = 8 * sx;
    int gh = 8 * sy;
    if (y < 0 || y + gh > BSP_LCD_HEIGHT) return true;

    int max_chars = (BSP_LCD_WIDTH - x) / gw;
    if (max_chars <= 0) return true;
    if (len > max_chars) len = max_chars;

    int total_w = len * gw;
    if (x < 0 || x + total_w > BSP_LCD_WIDTH) return true;

    uint16_t fg_wire = __builtin_bswap16(fg);
    uint16_t bg_wire = (bg >= 0) ? __builtin_bswap16((uint16_t)bg) : __builtin_bswap16(0x0841);

    /* Render in slices that fit inside s_buf (max BSP_LCD_WIDTH * BAND_H pixels). */
    int rows_per_pass = (BSP_LCD_WIDTH * BAND_H) / total_w;
    if (rows_per_pass < 1) rows_per_pass = 1;
    if (rows_per_pass > gh) rows_per_pass = gh;

    for (int ry = 0; ry < gh; ry += rows_per_pass) {
        int rh = gh - ry;
        if (rh > rows_per_pass) rh = rows_per_pass;
        for (int dy = 0; dy < rh; dy++) {
            int src_row = (ry + dy) / sy;
            uint16_t *dst = s_buf + dy * total_w;
            for (int ci = 0; ci < len; ci++) {
                uint8_t ch = (uint8_t)text[ci];
                if (ch < 0x20 || ch > 0x7E) ch = '?';
                uint8_t bits = s_font8x8[ch - 0x20][src_row];
                for (int col = 0; col < 8; col++) {
                    uint16_t p = (bits & (1u << col)) ? fg_wire : bg_wire;
                    for (int k = 0; k < sx; k++) {
                        *dst++ = p;
                    }
                }
            }
        }
        if (s_capturing) capture_emit_pixels_rle(x, y + ry, total_w, rh, s_buf);
        if (!flush_at(x, y + ry, total_w, rh, s_buf)) return false;
    }
    return true;
}

bool bsp_lcd_bitmap1(int x, int y, int w, int h, const uint8_t *bits, int byte_len, uint16_t fg, int32_t bg, int scale) {
    if (!bits || w <= 0 || h <= 0 || scale < 1 || !s_panel || s_broken) return true;
    int stride = (w + 7) / 8;
    if (byte_len < stride * h) return false;
    int out_w = w * scale;
    int out_h = h * scale;
    if (x < 0 || y < 0 || x + out_w > BSP_LCD_WIDTH || y + out_h > BSP_LCD_HEIGHT) return true;

    uint16_t fg_wire = __builtin_bswap16(fg);
    uint16_t bg_wire = (bg >= 0) ? __builtin_bswap16((uint16_t)bg) : __builtin_bswap16(0x0841);

    int rows_per_pass = (BSP_LCD_WIDTH * BAND_H) / out_w;
    if (rows_per_pass < 1) rows_per_pass = 1;
    if (rows_per_pass > out_h) rows_per_pass = out_h;

    for (int ry = 0; ry < out_h; ry += rows_per_pass) {
        int rh = out_h - ry;
        if (rh > rows_per_pass) rh = rows_per_pass;
        for (int dy = 0; dy < rh; dy++) {
            int sy = (ry + dy) / scale;
            const uint8_t *row_ptr = bits + sy * stride;
            uint16_t *dst = s_buf + dy * out_w;
            for (int sx = 0; sx < w; sx++) {
                bool on = (row_ptr[sx >> 3] & (0x80u >> (sx & 7))) != 0;
                uint16_t p = on ? fg_wire : bg_wire;
                for (int k = 0; k < scale; k++) {
                    *dst++ = p;
                }
            }
        }
        if (s_capturing) capture_emit_pixels_rle(x, y + ry, out_w, rh, s_buf);
        if (!flush_at(x, y + ry, out_w, rh, s_buf)) return false;
    }
    return true;
}

bool bsp_lcd_wave(int x, int y, int w, int h, const int8_t *samples, int count, uint16_t fg, uint16_t bg) {
    if (!in_bounds(x, y, w, h) || !samples || count <= 0) return true;
    uint16_t fg_wire = __builtin_bswap16(fg);
    uint16_t bg_wire = __builtin_bswap16(bg);
    uint16_t mid_wire = __builtin_bswap16(0x2126);

    int rows_per_pass = (BSP_LCD_WIDTH * BAND_H) / w;
    if (rows_per_pass < 1) rows_per_pass = 1;
    if (rows_per_pass > h) rows_per_pass = h;

    int mid_y = h / 2;
    for (int ry = 0; ry < h; ry += rows_per_pass) {
        int rh = h - ry;
        if (rh > rows_per_pass) rh = rows_per_pass;
        for (int dy = 0; dy < rh; dy++) {
            int py = ry + dy;
            uint16_t *dst = s_buf + dy * w;
            uint16_t base = (py == mid_y) ? mid_wire : bg_wire;
            for (int px = 0; px < w; px++) {
                dst[px] = base;
            }
        }
        for (int px = 0; px < w; px++) {
            int idx = (px * count) / w;
            int idx_prev = (px > 0) ? ((px - 1) * count) / w : idx;
            int sy0 = mid_y - (samples[idx_prev] * (h / 2 - 2)) / 60;
            int sy1 = mid_y - (samples[idx] * (h / 2 - 2)) / 60;
            if (sy0 > sy1) { int t = sy0; sy0 = sy1; sy1 = t; }
            if (sy0 < 0) sy0 = 0;
            if (sy1 >= h) sy1 = h - 1;
            for (int py = sy0; py <= sy1; py++) {
                if (py >= ry && py < ry + rh) {
                    s_buf[(py - ry) * w + px] = fg_wire;
                }
            }
        }
        if (s_capturing) capture_emit_pixels_rle(x, y + ry, w, rh, s_buf);
        if (!flush_at(x, y + ry, w, rh, s_buf)) return false;
    }
    return true;
}

bool bsp_lcd_flush(void) {
    return true;
}

void bsp_lcd_capture_begin(void) {
    esp_log_level_set("*", ESP_LOG_NONE);
    s_capturing = true;
    usb_cli_printf("@SCR_BEGIN %d %d\n", BSP_LCD_WIDTH, BSP_LCD_HEIGHT);
}

void bsp_lcd_capture_end(void) {
    if (s_capturing) {
        usb_cli_write("@SCR_END\n", 9);
        s_capturing = false;
        esp_log_level_set("*", ESP_LOG_INFO);
    }
}

bool bsp_lcd_capture_active(void) {
    return s_capturing;
}
