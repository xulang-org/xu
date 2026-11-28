#pragma once

/*
 * Single source of truth for FoloToy AI Passport (ESP32-C3) hardware pins,
 * bus assignments, I2C addresses, and ADC button voltage windows.
 *
 * RESERVED GPIOs (DO NOT USE):
 *   GPIO12..17: SPI0 Flash
 *   GPIO18..19: Native USB Serial/JTAG
 */

/* Display: ST7789P3 240x320 Portrait over SPI2_HOST */
#define BSP_LCD_SCLK        8
#define BSP_LCD_MOSI        9
#define BSP_LCD_CS          1
#define BSP_LCD_DC          20
#define BSP_LCD_RST         (-1)
#define BSP_LCD_BL          21
#define BSP_LCD_W           240
#define BSP_LCD_H           320

/* Buttons: 3-key resistor ladder on GPIO0 (ADC1_CH0) */
#define BSP_BTN_ADC_UNIT    ADC_UNIT_1
#define BSP_BTN_ADC_CHAN    ADC_CHANNEL_0
#define BSP_BTN_MV_UP_MAX   150
#define BSP_BTN_MV_DN_MAX   447
#define BSP_BTN_MV_OK_MAX   1900

/* Shared I2C0 Bus */
#define BSP_I2C_PORT        I2C_NUM_0
#define BSP_I2C_SDA         10
#define BSP_I2C_SCL         7
#define BSP_I2C_FREQ_HZ     100000

/* I2C Device Addresses (7-bit) */
#define BSP_I2C_ADDR_ES8311 0x18
#define BSP_I2C_ADDR_CW2017 0x63

/* I2S0 Audio (ES8311 full-duplex) */
#define BSP_I2S_PORT        I2S_NUM_0
#define BSP_I2S_MCLK        6
#define BSP_I2S_BCLK        5
#define BSP_I2S_WS          3
#define BSP_I2S_DOUT        2
#define BSP_I2S_DIN         4
#define BSP_AUDIO_SAMPLE_HZ 16000
