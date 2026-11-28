#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "sdkconfig.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Panel geometry as the panel is mounted on the board. The CYD panel is
 * 320x240 in landscape, the FoloToy AI Passport panel is 240x320 in
 * portrait; Kconfig carries the value per chip. */
#define STATUS_LCD_W CONFIG_XU_LCD_WIDTH
#define STATUS_LCD_H CONFIG_XU_LCD_HEIGHT

typedef enum {
    STATUS_WIFI_CONNECTING,
    STATUS_WIFI_UP,
    STATUS_WIFI_FAILED,
} status_wifi_t;

/* CYD ILI9341 landscape panel. The dashboard itself is drawn by Xu
 * (status_demo ui.xu over #embedded/display) through these primitives. */
bool status_lcd_start(void);
bool status_lcd_fill(int x, int y, int w, int h, uint16_t rgb565);
/* Spans are coalesced into rectangles; call status_lcd_flush to show them. */
bool status_lcd_span(int x, int y, const uint16_t *rgb565, int count);
bool status_lcd_flush(void);
/* True while the panel can still be drawn on. */
bool status_lcd_active(void);

void status_lcd_set_wifi(status_wifi_t state, const char *ip);
status_wifi_t status_lcd_wifi(char *ip, size_t cap);

#ifdef __cplusplus
}
#endif
