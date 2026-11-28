#include "status_lcd.h"

#include <string.h>

#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"

#ifdef CONFIG_XU_LCD_ENABLED
#include "driver/gpio.h"
#include "driver/spi_master.h"
#include "esp_heap_caps.h"
#include "esp_lcd_panel_io.h"
#include "esp_lcd_panel_ops.h"
#include "esp_lcd_panel_st7789.h"
#if CONFIG_XU_LCD_BL_PWM
#include "driver/ledc.h"
#endif
#endif

static const char *TAG = "status_lcd";

/* The Wi-Fi badge is mirrored for the dashboard. It is kept in every build,
 * headless included, so the Xu side always finds the same state. */
static status_wifi_t s_wifi = STATUS_WIFI_CONNECTING;
static char s_ip[16];
static portMUX_TYPE s_lock = portMUX_INITIALIZER_UNLOCKED;

#ifdef CONFIG_XU_LCD_ENABLED

/* Panel wiring comes from Kconfig so the same driver serves the
 * ESP32-2432S028 (CYD) and the FoloToy AI Passport (ESP32-C3). The CYD
 * panel is an ST7789 240x320 wired to SPI2_HOST; the C3 also uses
 * SPI2_HOST, but for a different reason: its SPI0 flash controller is a
 * separate block and the C3 HAL maps SPI1_HOST to no hardware at all, so
 * SPI2_HOST (GPSPI2) is the only SPI controller this chip can drive a
 * panel from. The orientation, the colour polarity and the backlight
 * wiring differ per board and come from Kconfig as well. */
#if CONFIG_XU_LCD_SPI_HOST == 0
#define LCD_HOST SPI1_HOST
#else
#define LCD_HOST SPI2_HOST
#endif
#define LCD_SCLK CONFIG_XU_LCD_SCLK
#define LCD_MOSI CONFIG_XU_LCD_MOSI
#define LCD_CS CONFIG_XU_LCD_CS
#define LCD_DC CONFIG_XU_LCD_DC
#define LCD_RST CONFIG_XU_LCD_RST
#define LCD_BL CONFIG_XU_LCD_BL
#define LCD_PCLK_HZ CONFIG_XU_LCD_PCLK_HZ
#define LCD_MADCTL CONFIG_XU_LCD_MADCTL
#if CONFIG_XU_LCD_INVERT
#define LCD_INVERT true
#else
#define LCD_INVERT false
#endif
#define BAND_H 16
#define UI_BG 0x0842

#if CONFIG_XU_LCD_BL_PWM
/* The AI Passport backlight is a PWM input. */
#define BL_LEDC_MODE LEDC_LOW_SPEED_MODE
#define BL_LEDC_TIMER LEDC_TIMER_0
#define BL_LEDC_CHANNEL LEDC_CHANNEL_0
#define BL_LEDC_RES LEDC_TIMER_10_BIT
#define BL_LEDC_FREQ_HZ 5000
#endif

static esp_lcd_panel_handle_t s_panel;
static esp_lcd_panel_io_handle_t s_io;
static uint16_t *s_buf;
static SemaphoreHandle_t s_flush_done;
/* Transfer timing, so a slow panel shows up in the log instead of as a
 * watchdog reset somewhere else. */
static int64_t s_flush_worst;
static int s_flush_count;
/* Set when a transfer never completes. The panel is then abandoned: a broken
 * panel must not keep the Xu task waiting, because the MQTT keepalive and
 * the BLE HID replies live in the same task. */
static bool s_broken;

/* Pending rectangle of coalesced spans in s_buf: origin, row width (0 while
 * the first row is still growing), completed rows and the current row's
 * column. Spans that continue the row, or start the next row at the same x,
 * join it; anything else flushes first. */
static bool s_open;
static int s_px, s_py, s_pw, s_prows, s_pcol;

static bool on_flush_done(esp_lcd_panel_io_handle_t io, esp_lcd_panel_io_event_data_t *edata, void *ctx) {
    (void)io;
    (void)edata;
    (void)ctx;
    BaseType_t woken = pdFALSE;
    xSemaphoreGiveFromISR(s_flush_done, &woken);
    return woken == pdTRUE;
}

/* On the ESP32-C3 the SPI0 flash controller owns GPIO 12..17
 * (HD/WP/CS/CLK/MOSI/MISO) and GPIO 18/19 are the USB pads. UART0 defaults
 * to GPIO21 (TX) and GPIO20 (RX): the AI Passport uses both for the panel
 * (backlight on 21, data/command on 20), so the console has to run on the
 * native USB Serial/JTAG instead. When it does not, those two pins stay
 * reserved. */
#ifdef CONFIG_IDF_TARGET_ESP32C3
static bool pin_is_reserved(int pin) {
    if (pin >= 12 && pin <= 17) {
        return true;
    }
    if (pin == 18 || pin == 19) {
        return true;
    }
#ifdef CONFIG_ESP_CONSOLE_UART_DEFAULT
    if (pin >= 20 && pin <= 21) {
        return true;
    }
#endif
    return false;
}
#endif

static bool pins_are_usable(void) {
#ifdef CONFIG_IDF_TARGET_ESP32C3
    const int pins[] = {LCD_SCLK, LCD_MOSI, LCD_CS, LCD_DC, LCD_RST, LCD_BL};
    for (size_t i = 0; i < sizeof(pins) / sizeof(pins[0]); i++) {
        if (pins[i] < 0) {
            continue;
        }
        if (pin_is_reserved(pins[i])) {
            ESP_LOGE(TAG, "GPIO%d is reserved on the C3 (flash/USB/console); panel skipped", pins[i]);
            return false;
        }
    }
#endif
    return true;
}

#if CONFIG_XU_LCD_ST7789P3
/* ST7789P3 vendor registers (porch / power / gamma). These come from the
 * panel factory reference sequence, not from the generic ST7789 datasheet:
 * the stock esp_lcd driver only sends SLPOUT, COLMOD, RAMWR and MADCTL, and
 * this panel stays dim and washed out without them. */
typedef struct {
    uint8_t cmd;
    uint8_t data[16];
    uint8_t len;
    uint16_t delay_ms;
} st_init_cmd_t;

static const st_init_cmd_t ST7789P3_CMDS[] = {
    {0xB2, {0x05, 0x05, 0x00, 0x33, 0x33}, 5, 0},   /* PORCTRL porch */
    {0xB7, {0x35}, 1, 0},                          /* GCTRL gate */
    {0xBB, {0x21}, 1, 0},                          /* VCOMS */
    {0xC0, {0x2C}, 1, 0},                          /* LCMCTRL */
    {0xC2, {0x01}, 1, 0},                          /* VDVVRHEN */
    {0xC3, {0x0B}, 1, 0},                          /* VRHS */
    {0xC4, {0x20}, 1, 0},                          /* VDVSET */
    {0xC6, {0x0F}, 1, 0},                          /* FRCTRL2 60 Hz inversion */
    {0xD0, {0xA7, 0xA1}, 2, 0},                    /* PWCTRL1 */
    {0xD0, {0xA4, 0xA1}, 2, 0},                    /* PWCTRL1 (reference resend) */
    {0xD6, {0xA1}, 1, 0},
    {0xE0, {0xD0, 0x04, 0x08, 0x0A, 0x09, 0x05, 0x2D, 0x43,
            0x49, 0x09, 0x16, 0x15, 0x26, 0x2B}, 14, 0},  /* PVGAMCTRL */
    {0xE1, {0xD0, 0x03, 0x09, 0x0A, 0x0A, 0x06, 0x2E, 0x44,
            0x40, 0x3A, 0x15, 0x15, 0x26, 0x2A}, 14, 10}, /* NVGAMCTRL */
};

static bool vendor_init(void) {
    for (size_t i = 0; i < sizeof(ST7789P3_CMDS) / sizeof(ST7789P3_CMDS[0]); i++) {
        const st_init_cmd_t *c = &ST7789P3_CMDS[i];
        if (esp_lcd_panel_io_tx_param(s_io, c->cmd, c->data, c->len) != ESP_OK) {
            ESP_LOGE(TAG, "vendor command 0x%02X failed", c->cmd);
            return false;
        }
        if (c->delay_ms) {
            vTaskDelay(pdMS_TO_TICKS(c->delay_ms));
        }
    }
    ESP_LOGI(TAG, "vendor ST7789P3 sequence sent");
    return true;
}
#endif /* CONFIG_XU_LCD_ST7789P3 */

/* Backlight: a plain enable line on the CYD, a PWM input on the AI Passport. */
static bool backlight_init(void) {
    if (LCD_BL < 0) {
        return true;
    }
#if CONFIG_XU_LCD_BL_PWM
    ledc_timer_config_t timer = {
        .speed_mode = BL_LEDC_MODE,
        .timer_num = BL_LEDC_TIMER,
        .duty_resolution = BL_LEDC_RES,
        .freq_hz = BL_LEDC_FREQ_HZ,
        .clk_cfg = LEDC_AUTO_CLK,
    };
    if (ledc_timer_config(&timer) != ESP_OK) {
        ESP_LOGE(TAG, "backlight timer failed");
        return false;
    }
    ledc_channel_config_t channel = {
        .gpio_num = LCD_BL,
        .speed_mode = BL_LEDC_MODE,
        .channel = BL_LEDC_CHANNEL,
        .timer_sel = BL_LEDC_TIMER,
        .duty = 0,
        .hpoint = 0,
    };
    if (ledc_channel_config(&channel) != ESP_OK) {
        ESP_LOGE(TAG, "backlight channel failed");
        return false;
    }
    ESP_LOGI(TAG, "backlight PWM ready on GPIO%d", LCD_BL);
#else
    gpio_config_t bl = {.pin_bit_mask = 1ULL << LCD_BL, .mode = GPIO_MODE_OUTPUT};
    if (gpio_config(&bl) != ESP_OK) {
        ESP_LOGE(TAG, "backlight GPIO failed");
        return false;
    }
    gpio_set_level(LCD_BL, 0);
#endif
    return true;
}

static void backlight_set(bool on) {
    if (LCD_BL < 0) {
        return;
    }
#if CONFIG_XU_LCD_BL_PWM
    uint32_t duty = on ? ((1u << BL_LEDC_RES) - 1u) : 0u;
    ledc_set_duty(BL_LEDC_MODE, BL_LEDC_CHANNEL, duty);
    ledc_update_duty(BL_LEDC_MODE, BL_LEDC_CHANNEL);
#else
    gpio_set_level(LCD_BL, on ? 1 : 0);
#endif
}

static bool flush_at(int x, int y, int w, int h, const uint16_t *buf) {
    int64_t started = esp_timer_get_time();
    if (esp_lcd_panel_draw_bitmap(s_panel, x, y, x + w, y + h, buf) != ESP_OK) {
        return false;
    }
    /* The panel signals the finished transfer from its ISR. Waiting forever
     * here would stall the whole Xu task when that interrupt is missed: the
     * MQTT keepalive stops, the broker drops the node and it never reconnects.
     * A missed transfer also means the panel is not answering, so give up on
     * it instead of burning the task on every frame. */
    if (xSemaphoreTake(s_flush_done, pdMS_TO_TICKS(200)) != pdTRUE) {
        ESP_LOGE(TAG, "panel flush timed out; abandoning the panel");
        s_broken = true;
        s_panel = NULL;
        return false;
    }
    int64_t spent = esp_timer_get_time() - started;
    s_flush_count++;
    if (spent > s_flush_worst) {
        s_flush_worst = spent;
    }
    if (spent > 20000) {
        ESP_LOGW(TAG, "slow flush %lld us: %dx%d at %d,%d (worst %lld us, %d flushes)",
                 (long long)spent, w, h, x, y, (long long)s_flush_worst, s_flush_count);
    }
    return true;
}

static bool flush(int x, int y, int w, int h) {
    return flush_at(x, y, w, h, s_buf);
}

bool status_lcd_flush(void) {
    if (!s_open) {
        return true;
    }
    int64_t started = esp_timer_get_time();
    s_open = false;
    int w = s_pw ? s_pw : s_pcol;
    int rows = s_prows + (s_pcol == w ? 1 : 0);
    if (rows > 0 && !flush(s_px, s_py, w, rows)) {
        return false;
    }
    if (s_pcol > 0 && s_pcol < w) {
        return flush_at(s_px, s_py + s_prows, s_pcol, 1, s_buf + s_prows * w);
    }
    int64_t spent = esp_timer_get_time() - started;
    if (spent > 50000) {
        ESP_LOGW(TAG, "slow frame flush: %lld us (%d transfers so far, worst %lld us)",
                 (long long)spent, s_flush_count, (long long)s_flush_worst);
    }
    return true;
}

static bool in_bounds(int x, int y, int w, int h) {
    return s_panel && w > 0 && h > 0 && x >= 0 && y >= 0 && x + w <= STATUS_LCD_W && y + h <= STATUS_LCD_H;
}

bool status_lcd_fill(int x, int y, int w, int h, uint16_t color) {
    if (!in_bounds(x, y, w, h)) {
        return false;
    }
    if (!status_lcd_flush()) {
        return false;
    }
    uint16_t wire = __builtin_bswap16(color);
    while (h > 0) {
        int rows = h < BAND_H ? h : BAND_H;
        for (int i = 0; i < w * rows; i++) {
            s_buf[i] = wire;
        }
        if (!flush(x, y, w, rows)) {
            return false;
        }
        y += rows;
        h -= rows;
    }
    return true;
}

bool status_lcd_span(int x, int y, const uint16_t *pixels, int count) {
    if (!in_bounds(x, y, count, 1)) {
        return false;
    }
    bool next_row = s_open && x == s_px && y == s_py + s_prows + 1 && s_pcol > 0 &&
                    (s_pw == 0 || s_pcol == s_pw);
    bool same_row = s_open && x == s_px + s_pcol && y == s_py + s_prows &&
                    (s_pw == 0 || s_pcol + count <= s_pw);
    if (next_row) {
        int w = s_pw ? s_pw : s_pcol;
        if ((s_prows + 2) * w > STATUS_LCD_W * BAND_H) {
            next_row = false;
        } else {
            s_pw = w;
            s_prows++;
            s_pcol = 0;
        }
    }
    if (!next_row && !same_row) {
        if (!status_lcd_flush()) {
            return false;
        }
        s_open = true;
        s_px = x;
        s_py = y;
        s_pw = 0;
        s_prows = 0;
        s_pcol = 0;
    }
    uint16_t *dst = s_buf + s_prows * (s_pw ? s_pw : 0) + s_pcol;
    for (int i = 0; i < count; i++) {
        dst[i] = __builtin_bswap16(pixels[i]);
    }
    s_pcol += count;
    return true;
}

bool status_lcd_start(void) {
    ESP_LOGI(TAG, "panel start: host=%d sclk=%d mosi=%d cs=%d dc=%d rst=%d bl=%d %dx%d",
             (int)LCD_HOST, (int)LCD_SCLK, (int)LCD_MOSI, (int)LCD_CS, (int)LCD_DC,
             (int)LCD_RST, (int)LCD_BL, STATUS_LCD_W, STATUS_LCD_H);
    if (!pins_are_usable()) {
        return false;
    }
    if (!backlight_init()) {
        return false;
    }

    spi_bus_config_t bus = {
        .sclk_io_num = LCD_SCLK,
        .mosi_io_num = LCD_MOSI,
        .miso_io_num = -1,
        .quadwp_io_num = -1,
        .quadhd_io_num = -1,
        .max_transfer_sz = STATUS_LCD_W * BAND_H * sizeof(uint16_t),
    };
    esp_err_t err = spi_bus_initialize(LCD_HOST, &bus, SPI_DMA_CH_AUTO);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "SPI bus init failed: %s", esp_err_to_name(err));
        return false;
    }
    ESP_LOGI(TAG, "SPI bus ready");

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
    err = esp_lcd_new_panel_io_spi((esp_lcd_spi_bus_handle_t)LCD_HOST, &io_cfg, &s_io);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "panel IO init failed: %s", esp_err_to_name(err));
        s_io = NULL;
        return false;
    }
    ESP_LOGI(TAG, "panel IO ready");

    esp_lcd_panel_dev_config_t panel_cfg = {
        .reset_gpio_num = LCD_RST,
        .rgb_ele_order = LCD_RGB_ELEMENT_ORDER_RGB,
        .bits_per_pixel = 16,
    };
    err = esp_lcd_new_panel_st7789(s_io, &panel_cfg, &s_panel);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "panel init failed: %s", esp_err_to_name(err));
        s_panel = NULL;
        return false;
    }
    ESP_LOGI(TAG, "panel created");

    err = esp_lcd_panel_reset(s_panel);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "panel reset failed: %s", esp_err_to_name(err));
        s_panel = NULL;
        return false;
    }
    /* Without a reset pin the panel comes up on its own power-on reset, and
     * the driver only waits 20 ms. The ST7789 needs about 120 ms after
     * power-up before it accepts commands. */
    if (LCD_RST < 0) {
        vTaskDelay(pdMS_TO_TICKS(120));
    }
    err = esp_lcd_panel_init(s_panel);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "panel init sequence failed: %s", esp_err_to_name(err));
        s_panel = NULL;
        return false;
    }
    ESP_LOGI(TAG, "panel initialised");

#if CONFIG_XU_LCD_ST7789P3
    if (!vendor_init()) {
        s_panel = NULL;
        return false;
    }
#endif

    /* MADCTL (0x36) carries the orientation. It is written here and not left
     * to esp_lcd_panel_mirror(), because that call rewrites the register from
     * the value the driver tracked and would drop the rotation bits. */
    esp_lcd_panel_io_tx_param(s_io, 0x36, (uint8_t[]){LCD_MADCTL}, 1);
    esp_lcd_panel_invert_color(s_panel, LCD_INVERT);
    esp_lcd_panel_set_gap(s_panel, 0, 0);
    esp_lcd_panel_disp_on_off(s_panel, true);

    s_buf = heap_caps_malloc(STATUS_LCD_W * BAND_H * sizeof(uint16_t), MALLOC_CAP_DMA);
    if (!s_buf) {
        ESP_LOGE(TAG, "line buffer alloc failed");
        s_panel = NULL;
        return false;
    }
    status_lcd_fill(0, 0, STATUS_LCD_W, STATUS_LCD_H, UI_BG);
    backlight_set(true);
    ESP_LOGI(TAG, "panel on; Xu draws the dashboard");
    return true;
}

/* True while the panel can still be drawn on. The Xu side uses this to keep
 * the dashboard out of the way of the MQTT and HID work. */
bool status_lcd_active(void) {
    return s_panel != NULL && !s_broken;
}

#else /* !CONFIG_XU_LCD_ENABLED */

/* Headless build: the dashboard primitives succeed without touching a panel,
 * so the Xu side keeps its normal flow instead of logging a draw failure for
 * every frame. */
bool status_lcd_start(void) {
    ESP_LOGI(TAG, "panel disabled; running headless");
    return true;
}

bool status_lcd_fill(int x, int y, int w, int h, uint16_t color) {
    (void)x;
    (void)y;
    (void)w;
    (void)h;
    (void)color;
    return true;
}

bool status_lcd_span(int x, int y, const uint16_t *pixels, int count) {
    (void)x;
    (void)y;
    (void)pixels;
    (void)count;
    return true;
}

bool status_lcd_flush(void) {
    return true;
}

bool status_lcd_active(void) {
    return false;
}

#endif /* CONFIG_XU_LCD_ENABLED */

void status_lcd_set_wifi(status_wifi_t state, const char *ip) {
    portENTER_CRITICAL(&s_lock);
    s_wifi = state;
    strncpy(s_ip, ip ? ip : "", sizeof(s_ip) - 1);
    portEXIT_CRITICAL(&s_lock);
}

status_wifi_t status_lcd_wifi(char *ip, size_t cap) {
    portENTER_CRITICAL(&s_lock);
    status_wifi_t state = s_wifi;
    if (ip && cap > 0) {
        strncpy(ip, s_ip, cap - 1);
        ip[cap - 1] = 0;
    }
    portEXIT_CRITICAL(&s_lock);
    return state;
}
