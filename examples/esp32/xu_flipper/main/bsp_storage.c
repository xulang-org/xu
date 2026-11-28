#include "bsp_storage.h"

#include <dirent.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#include "esp_log.h"
#include "esp_spiffs.h"
#include "nvs.h"

static const char *TAG = "bsp_fs";
static bool s_mounted = false;

static void seed_file_if_missing(const char *rel_path, const char *content) {
    char full[128];
    snprintf(full, sizeof(full), "/storage/%s", rel_path);
    struct stat st;
    if (stat(full, &st) == 0) {
        return;
    }
    FILE *f = fopen(full, "w");
    if (f) {
        fwrite(content, 1, strlen(content), f);
        fclose(f);
        ESP_LOGI(TAG, "seeded %s", full);
    }
}

static void seed_default_scripts(void) {
    seed_file_if_missing("badble/hello_xu.txt",
        "REM XU-ZERO BadBLE Demo\n"
        "DELAY 400\n"
        "STRING Hello from XU-ZERO on ESP32-C3!\n"
        "ENTER\n");
    seed_file_if_missing("badble/media_demo.txt",
        "REM Media control macro\n"
        "MEDIA PLAY\n"
        "DELAY 250\n"
        "MEDIA VOLUP\n");
    seed_file_if_missing("badble/mac_terminal.txt",
        "REM Open macOS Spotlight -> Terminal\n"
        "GUI SPACE\n"
        "DELAY 450\n"
        "STRING Terminal\n"
        "DELAY 200\n"
        "ENTER\n");
    seed_file_if_missing("badble/ppt_next.txt",
        "REM Presentation next slide\n"
        "RIGHT\n"
        "DELAY 100\n");
}

bool bsp_storage_init(void) {
    if (s_mounted) {
        return true;
    }
    esp_vfs_spiffs_conf_t conf = {
        .base_path = "/storage",
        .partition_label = "storage",
        .max_files = 6,
        .format_if_mount_failed = true,
    };
    esp_err_t err = esp_vfs_spiffs_register(&conf);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "SPIFFS mount failed: %s", esp_err_to_name(err));
        return false;
    }
    s_mounted = true;
    seed_default_scripts();
    size_t total = 0, used = 0;
    bsp_storage_stats(&total, &used);
    ESP_LOGI(TAG, "SPIFFS mounted at /storage (%u / %u bytes used)", (unsigned)used, (unsigned)total);
    return true;
}

bool bsp_storage_ready(void) {
    return s_mounted;
}

void bsp_storage_stats(size_t *total_out, size_t *used_out) {
    size_t total = 0, used = 0;
    if (s_mounted) {
        esp_spiffs_info("storage", &total, &used);
    }
    if (total_out) *total_out = total;
    if (used_out) *used_out = used;
}

static bool valid_rel(const char *rel) {
    if (!rel || !rel[0] || rel[0] == '/' || strstr(rel, "..") != NULL) {
        return false;
    }
    return strlen(rel) < 56;
}

int bsp_storage_list(const char *prefix, char *out, size_t cap) {
    if (!s_mounted || !out || cap == 0) {
        return 0;
    }
    out[0] = '\0';
    DIR *dir = opendir("/storage");
    if (!dir) {
        return 0;
    }
    size_t pos = 0;
    size_t plen = prefix ? strlen(prefix) : 0;
    struct dirent *ent;
    while ((ent = readdir(dir)) != NULL) {
        const char *name = ent->d_name;
        if (plen > 0 && strncmp(name, prefix, plen) != 0) {
            continue;
        }
        size_t nlen = strlen(name);
        if (pos + nlen + 2 >= cap) {
            break;
        }
        if (pos > 0) {
            out[pos++] = '\n';
        }
        memcpy(out + pos, name, nlen);
        pos += nlen;
        out[pos] = '\0';
    }
    closedir(dir);
    return (int)pos;
}

int bsp_storage_read(const char *rel_path, char *out, size_t cap) {
    if (!s_mounted || !valid_rel(rel_path) || !out || cap == 0) {
        return -1;
    }
    char full[128];
    snprintf(full, sizeof(full), "/storage/%s", rel_path);
    FILE *f = fopen(full, "r");
    if (!f) {
        return -1;
    }
    size_t n = fread(out, 1, cap - 1, f);
    fclose(f);
    out[n] = '\0';
    return (int)n;
}

bool bsp_storage_write(const char *rel_path, const char *data, size_t len) {
    if (!s_mounted || !valid_rel(rel_path) || (!data && len > 0)) {
        return false;
    }
    char full[128];
    snprintf(full, sizeof(full), "/storage/%s", rel_path);
    FILE *f = fopen(full, "w");
    if (!f) {
        return false;
    }
    size_t wrote = len > 0 ? fwrite(data, 1, len, f) : 0;
    fclose(f);
    return wrote == len;
}

bool bsp_storage_delete(const char *rel_path) {
    if (!s_mounted || !valid_rel(rel_path)) {
        return false;
    }
    char full[128];
    snprintf(full, sizeof(full), "/storage/%s", rel_path);
    return unlink(full) == 0;
}

int bsp_nvs_get_int(const char *key, int def_val) {
    nvs_handle_t h;
    if (nvs_open("xu_zero", NVS_READONLY, &h) != ESP_OK) {
        return def_val;
    }
    int32_t v = def_val;
    nvs_get_i32(h, key, &v);
    nvs_close(h);
    return (int)v;
}

void bsp_nvs_set_int(const char *key, int val) {
    nvs_handle_t h;
    if (nvs_open("xu_zero", NVS_READWRITE, &h) != ESP_OK) {
        return;
    }
    nvs_set_i32(h, key, (int32_t)val);
    nvs_commit(h);
    nvs_close(h);
}
