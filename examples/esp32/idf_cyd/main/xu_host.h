#pragma once

#include <stdbool.h>

/* Allocate the 64 KiB Xu heap and initialise the Xu object. Call early,
 * before Wi-Fi/BT fragment internal RAM. */
bool xu_host_init(void);

/* Update runtime configuration (loaded from NVS or BLE provisioning). */
void xu_host_set_runtime_config(const char *mqtt_uri, const char *mqtt_root,
                                const char *hid_name, const char *wifi_ssid);

/* Update device identity used to derive the passive NTAG213 NDEF URI. */
void xu_host_set_nfc_config(const char *bt_mac, const char *nfc_url);

/* Canonical NDEF URI and its Type 2 TLV byte length for this node. */
const char *xu_host_nfc_uri(void);
int xu_host_nfc_tlv_bytes(void);

/* Start the Xu task (MQTT client + command handling, written in Xu under xu/). */
bool xu_host_start(void);
