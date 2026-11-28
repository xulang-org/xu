#include "bsp_button.h"
#include "bsp_pins.h"
#include "esp_adc/adc_cali.h"
#include "esp_adc/adc_cali_scheme.h"
#include "esp_adc/adc_oneshot.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/portmacro.h"
#include "freertos/task.h"

static const char *TAG = "bsp_btn";

enum {
    BTN_RAW_NONE = 0,
    BTN_RAW_UP   = 1,
    BTN_RAW_DOWN = 2,
    BTN_RAW_OK   = 3,
};

#define BTN_Q_CAP 16
#define LONG_MS   520
#define DBL_MS    210

static adc_oneshot_unit_handle_t s_adc = NULL;
static adc_cali_handle_t s_cali = NULL;
static volatile int s_last_mv = 3300;
static volatile int s_last_state = BTN_RAW_NONE;

static int s_q[BTN_Q_CAP];
static int s_q_head = 0;
static int s_q_tail = 0;
static portMUX_TYPE s_q_lock = portMUX_INITIALIZER_UNLOCKED;

static void push_evt(int evt) {
    if (evt == BSP_KEY_NONE) {
        return;
    }
    portENTER_CRITICAL(&s_q_lock);
    int next = (s_q_head + 1) % BTN_Q_CAP;
    if (next != s_q_tail) {
        s_q[s_q_head] = evt;
        s_q_head = next;
    }
    portEXIT_CRITICAL(&s_q_lock);
}

static int read_mv_once(void) {
    int raw = 0;
    if (!s_adc || adc_oneshot_read(s_adc, BSP_BTN_ADC_CHAN, &raw) != ESP_OK) {
        return 3300;
    }
    int mv = 0;
    if (s_cali && adc_cali_raw_to_voltage(s_cali, raw, &mv) == ESP_OK) {
        return mv;
    }
    return (raw * 3300) / 4095;
}

static int read_mv_median3(void) {
    int a = read_mv_once();
    int b = read_mv_once();
    int c = read_mv_once();
    if (a > b) { int t = a; a = b; b = t; }
    if (b > c) { int t = b; b = c; c = t; }
    if (a > b) { int t = a; a = b; b = t; }
    return b;
}

static int classify_mv(int mv) {
    if (mv < BSP_BTN_MV_UP_MAX) {
        return BTN_RAW_UP;
    }
    if (mv < BSP_BTN_MV_DN_MAX) {
        return BTN_RAW_DOWN;
    }
    if (mv < BSP_BTN_MV_OK_MAX) {
        return BTN_RAW_OK;
    }
    return BTN_RAW_NONE;
}

static void btn_task(void *arg) {
    (void)arg;
    int stable_state = BTN_RAW_NONE;
    int cand_state = BTN_RAW_NONE;
    int cand_cnt = 0;
    int64_t press_ms = 0;
    bool long_sent = false;
    bool ok_pending_single = false;
    int64_t ok_release_ms = 0;

    while (1) {
        int mv = read_mv_median3();
        s_last_mv = mv;
        int cur = classify_mv(mv);
        s_last_state = cur;

        if (cur == cand_state) {
            if (cand_cnt < 10) cand_cnt++;
        } else {
            cand_state = cur;
            cand_cnt = 1;
        }

        int64_t now_ms = esp_timer_get_time() / 1000;

        if (cand_cnt >= 2 && cand_state != stable_state) {
            int prev = stable_state;
            stable_state = cand_state;
            if (stable_state != BTN_RAW_NONE) {
                /* Button pressed */
                if (stable_state == BTN_RAW_OK && ok_pending_single && (now_ms - ok_release_ms) <= DBL_MS) {
                    ok_pending_single = false;
                    long_sent = true; /* suppress second single-short on release */
                    push_evt(BSP_KEY_OK_DOUBLE);
                } else {
                    if (ok_pending_single && stable_state != BTN_RAW_OK) {
                        ok_pending_single = false;
                        push_evt(BSP_KEY_OK_SHORT);
                    }
                    press_ms = now_ms;
                    long_sent = false;
                }
            } else {
                /* Button released */
                if (!long_sent) {
                    if (prev == BTN_RAW_UP) {
                        push_evt(BSP_KEY_UP_SHORT);
                    } else if (prev == BTN_RAW_DOWN) {
                        push_evt(BSP_KEY_DOWN_SHORT);
                    } else if (prev == BTN_RAW_OK) {
                        ok_pending_single = true;
                        ok_release_ms = now_ms;
                    }
                }
                long_sent = false;
            }
        }

        if (stable_state != BTN_RAW_NONE && !long_sent && (now_ms - press_ms) >= LONG_MS) {
            long_sent = true;
            if (stable_state == BTN_RAW_UP) {
                push_evt(BSP_KEY_UP_LONG);
            } else if (stable_state == BTN_RAW_DOWN) {
                push_evt(BSP_KEY_DOWN_LONG);
            } else if (stable_state == BTN_RAW_OK) {
                ok_pending_single = false;
                push_evt(BSP_KEY_OK_LONG);
            }
        }

        if (ok_pending_single && stable_state == BTN_RAW_NONE && (now_ms - ok_release_ms) > DBL_MS) {
            ok_pending_single = false;
            push_evt(BSP_KEY_OK_SHORT);
        }

        vTaskDelay(pdMS_TO_TICKS(15));
    }
}

bool bsp_button_init(void) {
    adc_oneshot_unit_init_cfg_t unit_cfg = {
        .unit_id = BSP_BTN_ADC_UNIT,
        .clk_src = ADC_DIGI_CLK_SRC_DEFAULT,
    };
    if (adc_oneshot_new_unit(&unit_cfg, &s_adc) != ESP_OK) {
        ESP_LOGE(TAG, "adc_oneshot_new_unit failed");
        return false;
    }
    adc_oneshot_chan_cfg_t chan_cfg = {
        .atten = ADC_ATTEN_DB_12,
        .bitwidth = ADC_BITWIDTH_DEFAULT,
    };
    if (adc_oneshot_config_channel(s_adc, BSP_BTN_ADC_CHAN, &chan_cfg) != ESP_OK) {
        ESP_LOGE(TAG, "adc_oneshot_config_channel failed");
        return false;
    }
#if ADC_CALI_SCHEME_CURVE_FITTING_SUPPORTED
    adc_cali_curve_fitting_config_t cali_cfg = {
        .unit_id = BSP_BTN_ADC_UNIT,
        .chan = BSP_BTN_ADC_CHAN,
        .atten = ADC_ATTEN_DB_12,
        .bitwidth = ADC_BITWIDTH_DEFAULT,
    };
    if (adc_cali_create_scheme_curve_fitting(&cali_cfg, &s_cali) != ESP_OK) {
        s_cali = NULL;
    }
#endif
    s_last_mv = read_mv_median3();
    ESP_LOGI(TAG, "GPIO0 ADC1_CH0 buttons ready (idle=%d mV, cali=%s)", s_last_mv, s_cali ? "yes" : "no");
    return xTaskCreate(btn_task, "bsp_btn", 2560, NULL, 6, NULL) == pdPASS;
}

int bsp_button_poll(void) {
    int evt = BSP_KEY_NONE;
    portENTER_CRITICAL(&s_q_lock);
    if (s_q_tail != s_q_head) {
        evt = s_q[s_q_tail];
        s_q_tail = (s_q_tail + 1) % BTN_Q_CAP;
    }
    portEXIT_CRITICAL(&s_q_lock);
    return evt;
}

void bsp_button_inject(int key_event) {
    push_evt(key_event);
}

int bsp_button_raw_mv(void) {
    return s_last_mv;
}

int bsp_button_raw_state(void) {
    return s_last_state;
}
