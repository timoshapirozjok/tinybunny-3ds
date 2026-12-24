#include "io.h"
#include <3ds.h>

static LightLock g_io_lock;
static LightLock g_mem_lock;
static bool g_io_ready = false;
static bool g_mem_ready = false;

void io_lock_init(void) {
    if (!g_io_ready) {
        LightLock_Init(&g_io_lock);
        g_io_ready = true;
    }
    if (!g_mem_ready) {
        LightLock_Init(&g_mem_lock);
        g_mem_ready = true;
    }
}

void io_lock(void) {
    if (g_io_ready) LightLock_Lock(&g_io_lock);
}

void io_unlock(void) {
    if (g_io_ready) LightLock_Unlock(&g_io_lock);
}

void mem_lock_init(void) {
    io_lock_init();
}

void mem_lock(void) {
    if (g_mem_ready) LightLock_Lock(&g_mem_lock);
}

void mem_unlock(void) {
    if (g_mem_ready) LightLock_Unlock(&g_mem_lock);
}
