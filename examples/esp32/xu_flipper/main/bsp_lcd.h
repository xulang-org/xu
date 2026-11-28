#pragma once

#include <stdbool.h>
#include <stdint.h>
#include "sdkconfig.h"

#ifdef __cplusplus
extern "C" {
#endif

#ifdef CONFIG_XU_LCD_WIDTH
#define BSP_LCD_WIDTH  CONFIG_XU_LCD_WIDTH
#define BSP_LCD_HEIGHT CONFIG_XU_LCD_HEIGHT
#else
#define BSP_LCD_WIDTH  240
#define BSP_LCD_HEIGHT 320
#endif

bool bsp_lcd_start(void);
bool bsp_lcd_active(void);

void bsp_lcd_set_brightness(int pct);
int bsp_lcd_get_brightness(void);

bool bsp_lcd_fill(int x, int y, int w, int h, uint16_t color);
bool bsp_lcd_hline(int x, int y, int w, uint16_t color);
bool bsp_lcd_vline(int x, int y, int h, uint16_t color);
bool bsp_lcd_rect(int x, int y, int w, int h, uint16_t color);
bool bsp_lcd_fill_round(int x, int y, int w, int h, int r, uint16_t color);

/* scale: 0 = compact 6x8, 1 = 8x16 crisp UI, 2 = 16x32 title */
bool bsp_lcd_text(int x, int y, const char *text, int len, uint16_t fg, int32_t bg, int scale);
/* 1bpp bitmap MSB-first per row (stride = (w + 7) / 8). bg < 0 means transparent. */
bool bsp_lcd_bitmap1(int x, int y, int w, int h, const uint8_t *bits, int byte_len, uint16_t fg, int32_t bg, int scale);
/* Draws waveform samples (-128..127 or scaled) inside box [x,y,w,h] with background. */
bool bsp_lcd_wave(int x, int y, int w, int h, const int8_t *samples, int count, uint16_t fg, uint16_t bg);
bool bsp_lcd_flush(void);

/* Zero-RAM USB Serial/JTAG screenshot capture mode */
void bsp_lcd_capture_begin(void);
void bsp_lcd_capture_end(void);
bool bsp_lcd_capture_active(void);

#ifdef __cplusplus
}
#endif
