#pragma once

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef enum {
    BSP_SFX_CLICK = 1,
    BSP_SFX_OK    = 2,
    BSP_SFX_BACK  = 3,
    BSP_SFX_ERR   = 4,
    BSP_SFX_BOOT  = 5,
    BSP_SFX_WIN   = 6,
} bsp_sfx_t;

bool bsp_audio_init(void);
bool bsp_audio_ready(void);
uint16_t bsp_audio_chip_id(void);

void bsp_audio_set_volume(int vol_pct);
int bsp_audio_get_volume(void);
void bsp_audio_set_mute(bool mute);
bool bsp_audio_get_mute(void);

void bsp_audio_play_sfx(int sfx_id);
void bsp_audio_tone(int freq_hz, int dur_ms);
void bsp_audio_dtmf(char digit, int dur_ms);
void bsp_audio_morse(const char *text, int len);
void bsp_audio_stop(void);

/* Microphone capture (active only when Acoustic app requests it to save CPU/RAM). */
void bsp_audio_mic_enable(bool enable);
bool bsp_audio_mic_enabled(void);
int bsp_audio_mic_db(void);
int bsp_audio_mic_peak(void);
/* Fills dst with up to max_pts signed normalized samples (-60..+60). Returns count. */
int bsp_audio_mic_wave(int8_t *dst, int max_pts);

#ifdef __cplusplus
}
#endif
