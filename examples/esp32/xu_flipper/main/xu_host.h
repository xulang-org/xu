#pragma once

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

bool xu_host_init(void);
bool xu_host_start(void);

/* Screenshot & diagnostics hooks called by usb_cli */
void xu_host_request_screenshot(void);
void xu_host_get_stats(uint32_t *stack_free_words, int *scene_id);
void xu_host_set_scene_id(int scene_id);

/* Runtime device & NFC card identity */
void xu_host_set_identity(const char *hid_name, const char *bt_mac, const char *nfc_url);
const char *xu_host_nfc_uri(void);
int xu_host_nfc_tlv_bytes(void);

#ifdef __cplusplus
}
#endif
