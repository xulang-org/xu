#include "bsp_audio.h"
#include "bsp_i2c.h"
#include "bsp_pins.h"

#include <ctype.h>
#include <math.h>
#include <string.h>

#include "driver/i2s_std.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/portmacro.h"
#include "freertos/task.h"

static const char *TAG = "bsp_audio";

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

static i2s_chan_handle_t s_tx = NULL;
static i2s_chan_handle_t s_rx = NULL;
static i2c_master_dev_handle_t s_es_dev = NULL;
static bool s_ready = false;
static uint16_t s_chip_id = 0;

static volatile int s_vol_pct = 75;
static volatile bool s_mute = false;
static volatile bool s_mic_on = false;
static volatile int s_mic_db = 0;
static volatile int s_mic_peak = 0;
static int8_t s_wave[120];
static volatile int s_wave_cnt = 0;
static portMUX_TYPE s_audio_lock = portMUX_INITIALIZER_UNLOCKED;

typedef enum {
    CMD_NONE = 0,
    CMD_TONE,
    CMD_DTMF,
    CMD_MORSE,
    CMD_SFX,
    CMD_STOP,
} audio_cmd_type_t;

static volatile audio_cmd_type_t s_cmd_type = CMD_NONE;
static volatile int s_cmd_freq = 440;
static volatile int s_cmd_dur_ms = 100;
static volatile char s_cmd_dtmf = '1';
static volatile int s_cmd_sfx = 0;
static char s_cmd_morse[48];
static volatile uint32_t s_cmd_seq = 0;

static esp_err_t es_write(uint8_t reg, uint8_t val) {
    if (!s_es_dev) return ESP_ERR_INVALID_STATE;
    uint8_t d[2] = {reg, val};
    return i2c_master_transmit(s_es_dev, d, 2, 50);
}

static esp_err_t es_read(uint8_t reg, uint8_t *val) {
    if (!s_es_dev) return ESP_ERR_INVALID_STATE;
    return i2c_master_transmit_receive(s_es_dev, &reg, 1, val, 1, 50);
}

static void es8311_apply_volume(void) {
    if (!s_ready || !s_es_dev) return;
    if (s_mute || s_vol_pct <= 0) {
        es_write(0x32, 0x00); /* -95.5 dB */
    } else {
        /* Map 1..100% -> 0x80..0xCF (comfortable speaker output without clipping) */
        int v = 0x80 + (s_vol_pct * (0xCF - 0x80)) / 100;
        if (v > 0xDF) v = 0xDF;
        es_write(0x32, (uint8_t)v);
    }
}

static bool es8311_hw_init(void) {
    i2c_master_bus_handle_t bus = bsp_i2c_bus();
    if (!bus) return false;
    if (i2c_master_probe(bus, BSP_I2C_ADDR_ES8311, 30) != ESP_OK) {
        ESP_LOGW(TAG, "ES8311 (0x%02X) not detected on I2C0", BSP_I2C_ADDR_ES8311);
        return false;
    }
    i2c_device_config_t dev_cfg = {
        .dev_addr_length = I2C_ADDR_BIT_LEN_7,
        .device_address = BSP_I2C_ADDR_ES8311,
        .scl_speed_hz = BSP_I2C_FREQ_HZ,
    };
    if (i2c_master_bus_add_device(bus, &dev_cfg, &s_es_dev) != ESP_OK) {
        return false;
    }
    uint8_t id1 = 0, id2 = 0;
    es_read(0xFD, &id1);
    es_read(0xFE, &id2);
    s_chip_id = (uint16_t)((id1 << 8) | id2);
    ESP_LOGI(TAG, "ES8311 chip ID: 0x%04X", s_chip_id);

    /* Standard ES8311 16kHz MCLK=256*fs (4.096MHz) initialization (clocks already running!) */
    static const uint8_t init_seq[][2] = {
        {0x00, 0x1F}, /* Reset */
        {0x00, 0x80}, /* Power on CSM */
        {0x01, 0x3F}, /* Enable MCLK/BCLK/ADC/DAC clocks */
        {0x02, 0x00}, /* Pre-div=1, mult=1 */
        {0x03, 0x10}, /* fs mode=single, OSR=10 */
        {0x04, 0x10}, /* DAC OSR */
        {0x05, 0x00}, /* ADC/DAC clock div */
        {0x06, 0x03}, /* BCLK div=4 (MCLK/4 or auto) */
        {0x07, 0x00}, /* Tri-state off */
        {0x08, 0xFF}, /* LRCK div */
        {0x09, 0x0C}, /* SDP In: I2S 16-bit */
        {0x0A, 0x0C}, /* SDP Out: I2S 16-bit */
        {0x0B, 0x00},
        {0x0C, 0x00},
        {0x0D, 0x01}, /* System power up */
        {0x0E, 0x02}, /* Analog bias power up */
        {0x0F, 0x44},
        {0x10, 0x1F},
        {0x11, 0x7F},
        {0x12, 0x00}, /* Power up DAC */
        {0x13, 0x10}, /* Enable HP/SPK output */
        {0x14, 0x1A}, /* Analog mic PGA gain */
        {0x15, 0x40},
        {0x16, 0x24}, /* Mic gain */
        {0x17, 0xBF}, /* ADC 0dB */
        {0x1C, 0x6A}, /* ADC EQ / DC offset */
        {0x31, 0x00}, /* Unmute DAC */
        {0x32, 0xBF}, /* DAC volume 0dB */
        {0x37, 0x08}, /* DAC ramp/soft */
    };
    for (size_t i = 0; i < sizeof(init_seq) / sizeof(init_seq[0]); i++) {
        if (es_write(init_seq[i][0], init_seq[i][1]) != ESP_OK) {
            ESP_LOGE(TAG, "ES8311 write reg 0x%02X failed", init_seq[i][0]);
            return false;
        }
        if (i == 0) vTaskDelay(pdMS_TO_TICKS(10));
    }
    return true;
}

static void play_tone_chunk(int f1, int f2, int dur_ms, int amp) {
    if (!s_ready || !s_tx || dur_ms <= 0) return;
    if (s_mute || s_vol_pct <= 0 || f1 <= 0) {
        vTaskDelay(pdMS_TO_TICKS(dur_ms));
        return;
    }
    const int sr = BSP_AUDIO_SAMPLE_HZ;
    int total_samples = (sr * dur_ms) / 1000;
    int16_t buf[256 * 2]; /* stereo 16-bit */
    double p1 = 0.0, p2 = 0.0;
    double dp1 = 2.0 * M_PI * (double)f1 / (double)sr;
    double dp2 = (f2 > 0) ? (2.0 * M_PI * (double)f2 / (double)sr) : 0.0;
    uint32_t seq = s_cmd_seq;

    int sent = 0;
    while (sent < total_samples && s_cmd_seq == seq) {
        int chunk = total_samples - sent;
        if (chunk > 256) chunk = 256;
        for (int i = 0; i < chunk; i++) {
            int idx = sent + i;
            double env = 1.0;
            if (idx < 32) env = (double)idx / 32.0;
            else if (total_samples - idx < 48) env = (double)(total_samples - idx) / 48.0;
            double v = sin(p1);
            if (f2 > 0) {
                v = 0.5 * (v + sin(p2));
                p2 += dp2;
                if (p2 > 2.0 * M_PI) p2 -= 2.0 * M_PI;
            }
            p1 += dp1;
            if (p1 > 2.0 * M_PI) p1 -= 2.0 * M_PI;
            int16_t s = (int16_t)(v * env * (double)amp);
            buf[i * 2] = s;
            buf[i * 2 + 1] = s;
        }
        size_t written = 0;
        i2s_channel_write(s_tx, buf, (size_t)chunk * 4, &written, pdMS_TO_TICKS(100));
        sent += chunk;
    }
}

static void play_sfx_sync(int sfx_id) {
    switch (sfx_id) {
    case BSP_SFX_CLICK:
        play_tone_chunk(1400, 0, 18, 9000);
        break;
    case BSP_SFX_OK:
        play_tone_chunk(880, 0, 35, 11000);
        play_tone_chunk(1320, 0, 50, 11000);
        break;
    case BSP_SFX_BACK:
        play_tone_chunk(980, 0, 35, 10000);
        play_tone_chunk(620, 0, 45, 10000);
        break;
    case BSP_SFX_ERR:
        play_tone_chunk(310, 0, 80, 12000);
        vTaskDelay(pdMS_TO_TICKS(30));
        play_tone_chunk(240, 0, 110, 12000);
        break;
    case BSP_SFX_BOOT:
        play_tone_chunk(523, 0, 55, 10000);
        play_tone_chunk(659, 0, 55, 10000);
        play_tone_chunk(784, 0, 65, 10000);
        play_tone_chunk(1046, 0, 95, 11000);
        break;
    case BSP_SFX_WIN:
        play_tone_chunk(587, 0, 60, 11000);
        play_tone_chunk(784, 0, 60, 11000);
        play_tone_chunk(987, 0, 60, 11000);
        play_tone_chunk(1175, 0, 120, 12000);
        break;
    default:
        break;
    }
}

static void dtmf_freqs(char d, int *f_low, int *f_high) {
    static const int rows[4] = {697, 770, 852, 941};
    static const int cols[4] = {1209, 1336, 1477, 1633};
    static const char map[4][4] = {
        {'1','2','3','A'},
        {'4','5','6','B'},
        {'7','8','9','C'},
        {'*','0','#','D'}
    };
    char u = (char)toupper((unsigned char)d);
    for (int r = 0; r < 4; r++) {
        for (int c = 0; c < 4; c++) {
            if (map[r][c] == u) {
                *f_low = rows[r];
                *f_high = cols[c];
                return;
            }
        }
    }
    *f_low = 440;
    *f_high = 0;
}

static const char *morse_code(char c) {
    switch (toupper((unsigned char)c)) {
    case 'A': return ".-";   case 'B': return "-..."; case 'C': return "-.-.";
    case 'D': return "-..";  case 'E': return ".";    case 'F': return "..-.";
    case 'G': return "--.";  case 'H': return "...."; case 'I': return "..";
    case 'J': return ".---"; case 'K': return "-.-";  case 'L': return ".-..";
    case 'M': return "--";   case 'N': return "-.";   case 'O': return "---";
    case 'P': return ".--."; case 'Q': return "--.-"; case 'R': return ".-.";
    case 'S': return "...";  case 'T': return "-";    case 'U': return "..-";
    case 'V': return "...-"; case 'W': return ".--";  case 'X': return "-..-";
    case 'Y': return "-.--"; case 'Z': return "--..";
    case '0': return "-----"; case '1': return ".----"; case '2': return "..---";
    case '3': return "...--"; case '4': return "....-"; case '5': return ".....";
    case '6': return "-...."; case '7': return "--..."; case '8': return "---..";
    case '9': return "----.";
    default: return NULL;
    }
}

static void play_morse_sync(const char *txt, uint32_t seq) {
    const int unit = 65;
    for (int i = 0; txt[i] && s_cmd_seq == seq; i++) {
        if (txt[i] == ' ') {
            vTaskDelay(pdMS_TO_TICKS(unit * 4));
            continue;
        }
        const char *m = morse_code(txt[i]);
        if (!m) continue;
        for (int j = 0; m[j] && s_cmd_seq == seq; j++) {
            play_tone_chunk(700, 0, (m[j] == '-') ? (unit * 3) : unit, 12000);
            vTaskDelay(pdMS_TO_TICKS(unit));
        }
        vTaskDelay(pdMS_TO_TICKS(unit * 2));
    }
}

static void sample_mic_chunk(void) {
    if (!s_rx) return;
    int16_t rx_buf[240 * 2];
    size_t got = 0;
    if (i2s_channel_read(s_rx, rx_buf, sizeof(rx_buf), &got, pdMS_TO_TICKS(30)) != ESP_OK || got < 16) {
        return;
    }
    int frames = (int)(got / 4);
    int64_t sum_sq = 0;
    int peak = 0;
    for (int i = 0; i < frames; i++) {
        int s = rx_buf[i * 2];
        int a = s < 0 ? -s : s;
        if (a > peak) peak = a;
        sum_sq += (int64_t)s * (int64_t)s;
    }
    double rms = sqrt((double)sum_sq / (double)(frames > 0 ? frames : 1));
    /* Map RMS (1..32767) roughly into 25..98 dB display scale */
    int db = 25;
    if (rms > 1.0) {
        db = 25 + (int)(20.0 * log10(rms / 4.0));
        if (db < 25) db = 25;
        if (db > 99) db = 99;
    }
    s_mic_db = db;
    s_mic_peak = (peak * 100) / 32767;

    int8_t tmp[120];
    int step = frames / 120;
    if (step < 1) step = 1;
    int cnt = 0;
    for (int i = 0; i < frames && cnt < 120; i += step) {
        int v = rx_buf[i * 2] / 256;
        if (v > 60) v = 60;
        if (v < -60) v = -60;
        tmp[cnt++] = (int8_t)v;
    }
    portENTER_CRITICAL(&s_audio_lock);
    memcpy(s_wave, tmp, (size_t)cnt);
    s_wave_cnt = cnt;
    portEXIT_CRITICAL(&s_audio_lock);
}

static void audio_task(void *arg) {
    (void)arg;
    uint32_t last_seq = 0;
    while (1) {
        if (s_cmd_seq != last_seq) {
            last_seq = s_cmd_seq;
            audio_cmd_type_t ct = s_cmd_type;
            if (ct == CMD_SFX) {
                play_sfx_sync(s_cmd_sfx);
            } else if (ct == CMD_TONE) {
                play_tone_chunk(s_cmd_freq, 0, s_cmd_dur_ms, 12000);
            } else if (ct == CMD_DTMF) {
                int fl = 0, fh = 0;
                dtmf_freqs(s_cmd_dtmf, &fl, &fh);
                play_tone_chunk(fl, fh, s_cmd_dur_ms, 12000);
            } else if (ct == CMD_MORSE) {
                char copy[48];
                portENTER_CRITICAL(&s_audio_lock);
                strncpy(copy, s_cmd_morse, sizeof(copy) - 1);
                copy[sizeof(copy) - 1] = '\0';
                portEXIT_CRITICAL(&s_audio_lock);
                play_morse_sync(copy, last_seq);
            }
            continue;
        }
        if (s_mic_on) {
            sample_mic_chunk();
        } else {
            vTaskDelay(pdMS_TO_TICKS(15));
        }
    }
}

bool bsp_audio_init(void) {
    i2s_chan_config_t chan_cfg = I2S_CHANNEL_DEFAULT_CONFIG(BSP_I2S_PORT, I2S_ROLE_MASTER);
    chan_cfg.dma_desc_num = 3;
    chan_cfg.dma_frame_num = 160;
    chan_cfg.auto_clear = true;
    esp_err_t err = i2s_new_channel(&chan_cfg, &s_tx, &s_rx);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "i2s_new_channel failed: %s", esp_err_to_name(err));
        return false;
    }
    i2s_std_config_t std_cfg = {
        .clk_cfg = I2S_STD_CLK_DEFAULT_CONFIG(BSP_AUDIO_SAMPLE_HZ),
        .slot_cfg = I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_16BIT, I2S_SLOT_MODE_STEREO),
        .gpio_cfg = {
            .mclk = BSP_I2S_MCLK,
            .bclk = BSP_I2S_BCLK,
            .ws   = BSP_I2S_WS,
            .dout = BSP_I2S_DOUT,
            .din  = BSP_I2S_DIN,
            .invert_flags = {0},
        },
    };
    if (i2s_channel_init_std_mode(s_tx, &std_cfg) != ESP_OK ||
        i2s_channel_init_std_mode(s_rx, &std_cfg) != ESP_OK) {
        ESP_LOGE(TAG, "i2s_channel_init_std_mode failed");
        return false;
    }
    /* Start I2S clocks BEFORE writing ES8311 registers over I2C! */
    if (i2s_channel_enable(s_tx) != ESP_OK || i2s_channel_enable(s_rx) != ESP_OK) {
        ESP_LOGE(TAG, "i2s_channel_enable failed");
        return false;
    }
    vTaskDelay(pdMS_TO_TICKS(10));

    if (!es8311_hw_init()) {
        s_ready = false;
        return false;
    }
    s_ready = true;
    es8311_apply_volume();
    ESP_LOGI(TAG, "ES8311 + I2S0 ready (16kHz, chip_id=0x%04X)", s_chip_id);
    return xTaskCreate(audio_task, "bsp_audio", 4096, NULL, 4, NULL) == pdPASS;
}

bool bsp_audio_ready(void) { return s_ready; }
uint16_t bsp_audio_chip_id(void) { return s_chip_id; }

void bsp_audio_set_volume(int vol_pct) {
    if (vol_pct < 0) vol_pct = 0;
    if (vol_pct > 100) vol_pct = 100;
    s_vol_pct = vol_pct;
    es8311_apply_volume();
}
int bsp_audio_get_volume(void) { return s_vol_pct; }

void bsp_audio_set_mute(bool mute) {
    s_mute = mute;
    es8311_apply_volume();
}
bool bsp_audio_get_mute(void) { return s_mute; }

void bsp_audio_play_sfx(int sfx_id) {
    if (!s_ready) return;
    s_cmd_sfx = sfx_id;
    s_cmd_type = CMD_SFX;
    s_cmd_seq++;
}

void bsp_audio_tone(int freq_hz, int dur_ms) {
    if (!s_ready) return;
    s_cmd_freq = freq_hz;
    s_cmd_dur_ms = dur_ms;
    s_cmd_type = CMD_TONE;
    s_cmd_seq++;
}

void bsp_audio_dtmf(char digit, int dur_ms) {
    if (!s_ready) return;
    s_cmd_dtmf = digit;
    s_cmd_dur_ms = dur_ms;
    s_cmd_type = CMD_DTMF;
    s_cmd_seq++;
}

void bsp_audio_morse(const char *text, int len) {
    if (!s_ready || !text || len <= 0) return;
    portENTER_CRITICAL(&s_audio_lock);
    int n = len < (int)sizeof(s_cmd_morse) - 1 ? len : (int)sizeof(s_cmd_morse) - 1;
    memcpy(s_cmd_morse, text, (size_t)n);
    s_cmd_morse[n] = '\0';
    portEXIT_CRITICAL(&s_audio_lock);
    s_cmd_type = CMD_MORSE;
    s_cmd_seq++;
}

void bsp_audio_stop(void) {
    s_cmd_type = CMD_STOP;
    s_cmd_seq++;
}

void bsp_audio_mic_enable(bool enable) { s_mic_on = enable; }
bool bsp_audio_mic_enabled(void) { return s_mic_on; }
int bsp_audio_mic_db(void) { return s_mic_db; }
int bsp_audio_mic_peak(void) { return s_mic_peak; }

int bsp_audio_mic_wave(int8_t *dst, int max_pts) {
    if (!dst || max_pts <= 0) return 0;
    portENTER_CRITICAL(&s_audio_lock);
    int n = s_wave_cnt < max_pts ? s_wave_cnt : max_pts;
    if (n > 0) memcpy(dst, s_wave, (size_t)n);
    portEXIT_CRITICAL(&s_audio_lock);
    return n;
}
