#ifdef __ANDROID__
#include <pthread.h>
#include <time.h>
#include <unistd.h>
#else
#include <unistd.h>
#endif
#include "native/host/phone/game.h"
#include "callback_inbox.h"
#include <stdatomic.h>
#include <stdio.h>
#include "resources.h"

#define XU_EXPORT __attribute__((used, visibility("default")))

static _Atomic bool stopping, background;
static _Atomic long long resume_epoch;
static _Atomic int trap_back_enabled;

XU_EXPORT long long xu_phone_game_resume_epoch(void) { return atomic_load(&resume_epoch); }
XU_EXPORT int xu_phone_game_set_trap_back(int enabled) {
    atomic_store(&trap_back_enabled, enabled ? 1 : 0);
    return 0;
}

#ifdef __ANDROID__
static int android_pump_frame(void) {
    if (atomic_load(&stopping)) return 0;
    if (atomic_load(&background)) {
        usleep(16000);
    }
    return 1;
}

static void *android_worker_main(void *arg) {
    (void)arg;
    atomic_store(&stopping, false);
    atomic_store(&background, false);
    xu_phone_callback_begin();
    if (!prepare_resources()) {
        xu_phone_callback_end();
        return (void *)1;
    }
    long status = xu_phone_game_run_android(android_pump_frame);
    if (status != 0) {
        fprintf(stderr, "Xu game: Xu application returned a failure status (%ld)\n", status);
    }
    xu_phone_callback_end();
    return (void *)(intptr_t)(status ? 1 : 0);
}

int xu_phone_native_main(void) {
    pthread_attr_t attr;
    if (pthread_attr_init(&attr) != 0) return 1;
    if (pthread_attr_setstacksize(&attr, 8 * 1024 * 1024) != 0) {
        pthread_attr_destroy(&attr);
        return 1;
    }
    pthread_t worker;
    int rc = pthread_create(&worker, &attr, android_worker_main, NULL);
    pthread_attr_destroy(&attr);
    if (rc != 0) {
        return 1;
    }
    void *exit_value = NULL;
    pthread_join(worker, &exit_value);
    return (int)(intptr_t)exit_value;
}
#else
int main(int argc, char **argv) {
    (void)argc;
    (void)argv;
    xu_phone_callback_begin();
    if (!prepare_resources()) {
        xu_phone_callback_end();
        return 1;
    }
    XuPhoneGame *game = NULL;
    int status = xu_phone_game_create(&game);
    while (status == XU_GAME_READY && !atomic_load(&stopping)) {
        if (atomic_load(&background)) {
            usleep(16000);
            continue;
        }
        status = xu_phone_game_step(game);
    }
    if (game) {
        xu_phone_game_stop(game);
        if (xu_phone_game_destroy(game) != XU_GAME_DONE) {
            fprintf(stderr, "Xu shutdown: %s\n", xu_phone_game_error());
        }
    }
    xu_phone_callback_end();
    return status == XU_GAME_DONE ? 0 : 1;
}
#endif
