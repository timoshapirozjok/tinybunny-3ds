#include "audio.h"
#include "io.h"

#include <3ds.h>
#include <tremor/ivorbisfile.h>

#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define MAX_AUDIO 24
#define BUF_MS 100
#define NUM_BUFS 6
#define QUEUE_PATH_LEN 256
#define CMD_QUEUE_LEN 128

// Имена каналов должны совпадать с именами в film.txt.
static const char *kChannelNames[MAX_AUDIO] = {
    "music", "music2", "fon", "ambient", "ambient2", "ambient3",
    "voice", "test_one", "test_two", "test_three", "test_four",
    "test_five", "test_six", "test_seven", "wtf", "sfx", "sound",
    "movie", "goose_1", "goose_2", "test_foure", "", "", ""
};

typedef struct {
    int ndsp;
    OggVorbis_File vf;
    bool open;
    bool loop;
    bool eof;
    bool active;
    int channels;
    int rate;
    size_t buf_bytes;
    unsigned char *mem;      // NUM_BUFS буферов подряд
    ndspWaveBuf wb[NUM_BUFS];
    char queue[QUEUE_PATH_LEN];
} AudioCh;

typedef enum {
    CMD_NONE = 0,
    CMD_PLAY,
    CMD_STOP,
    CMD_QUEUE,
    CMD_STOP_ALL
} AudioCmdType;

typedef struct {
    int chan;
    int cmd;
    int loop;
    char path[QUEUE_PATH_LEN];
} AudioCmd;

static AudioCh g_ch[MAX_AUDIO];

#define DEFER_FREE_MAX 32
typedef struct {
    unsigned char *mem;
    u64 when;
} DeferredFree;
static DeferredFree g_defer[DEFER_FREE_MAX];
static int g_defer_count = 0;

static AudioCmd g_cmds[CMD_QUEUE_LEN];
static int g_cmd_head = 0;
static int g_cmd_tail = 0;
static int g_cmd_count = 0;
static volatile float g_volume = 1.0f;
static float g_applied_volume = -1.0f;
static LightLock g_lock;
static LightEvent g_event;
static Thread g_thread = NULL;
static volatile bool g_quit = false;

static int find_channel(const char *name) {
    for (int i = 0; i < MAX_AUDIO; i++) {
        if (strcmp(kChannelNames[i], name) == 0) return i;
    }
    return -1;
}

// Все операции со stream-состоянием (SD-чтение, ov_open, ov_read, NDSP)
// выполняются только в audio_thread. Главный поток лишь кладёт команды в
// очередь — поэтому смена сцены/реплики не ждёт медленную SD-карту.
static void close_stream(AudioCh *c) {
    ndspChnReset(c->ndsp);
    if (c->open) {
        io_lock();
        ov_clear(&c->vf);
        io_unlock();
        c->open = false;
    }
    if (c->mem) {
        // ndspChnReset применяется к DSP не мгновенно; не освобождаем буфер
        // сразу, иначе DSP может ещё читать старую память (щелчки/скрежет).
        if (g_defer_count < DEFER_FREE_MAX) {
            g_defer[g_defer_count].mem = c->mem;
            g_defer[g_defer_count].when = osGetTime() + 300;
            g_defer_count++;
        } else {
            mem_lock();
            linearFree(c->mem);
            mem_unlock();
        }
        c->mem = NULL;
    }
    memset(c->wb, 0, sizeof(c->wb));
    c->active = false;
    c->eof = false;
    c->queue[0] = 0;
}

static bool start_stream(AudioCh *c, const char *relpath, bool loop) {
    close_stream(c);

    char path[768];
    snprintf(path, sizeof(path), "sdmc:/3ds/tinybunny3ds/audio/%s", relpath);
    io_lock();
    FILE *fp = fopen(path, "rb");
    if (!fp) {
        snprintf(path, sizeof(path), "romfs:/audio/%s", relpath);
        fp = fopen(path, "rb");
    }
    if (!fp) {
        io_unlock();
        return false;
    }
    setvbuf(fp, NULL, _IOFBF, 16384);

    if (ov_open(fp, &c->vf, NULL, 0) != 0) {
        fclose(fp);
        io_unlock();
        return false;
    }
    vorbis_info *vi = ov_info(&c->vf, -1);
    if (!vi) {
        ov_clear(&c->vf);
        io_unlock();
        return false;
    }
    c->rate = vi->rate;
    c->channels = vi->channels;
    io_unlock();
    c->buf_bytes = (size_t)c->rate * BUF_MS / 1000 * (size_t)c->channels * sizeof(s16);
    mem_lock();
    c->mem = (unsigned char *)linearAlloc(c->buf_bytes * NUM_BUFS);
    mem_unlock();
    if (!c->mem) {
        io_lock();
        ov_clear(&c->vf);
        io_unlock();
        c->open = false;
        return false;
    }
    memset(c->mem, 0, c->buf_bytes * NUM_BUFS);
    memset(c->wb, 0, sizeof(c->wb));

    for (int i = 0; i < NUM_BUFS; i++) {
        c->wb[i].data_pcm16 = (s16 *)(c->mem + c->buf_bytes * i);
        c->wb[i].nsamples = (u32)(c->buf_bytes / sizeof(s16));
        c->wb[i].status = NDSP_WBUF_DONE;
    }

    ndspChnSetInterp(c->ndsp, NDSP_INTERP_POLYPHASE);
    ndspChnSetRate(c->ndsp, (float)c->rate);
    ndspChnSetFormat(c->ndsp, c->channels == 1 ? NDSP_FORMAT_MONO_PCM16 : NDSP_FORMAT_STEREO_PCM16);
    float vol = g_volume;
    float mix[12];
    memset(mix, 0, sizeof(mix));
    mix[0] = vol;
    mix[1] = vol;
    ndspChnSetMix(c->ndsp, mix);

    c->open = true;
    c->loop = loop;
    c->eof = false;
    c->active = true;
    return true;
}

static void decode_into(AudioCh *c, ndspWaveBuf *wb) {
    unsigned char *dst = (unsigned char *)wb->data_pcm16;
    size_t total = 0;
    bool eof = false;
    int loop_tries = 0;
    io_lock();
    while (total < c->buf_bytes) {
        int r = ov_read(&c->vf, (char *)(dst + total), (int)(c->buf_bytes - total), NULL);
        if (r <= 0) {
            // Бесшовный повтор: сразу перематываем в начало и продолжаем
            // добивать текущий буфер, не дожидаясь опустошения очереди NDSP.
            if (c->loop && !c->queue[0] && loop_tries < 2 && ov_pcm_seek(&c->vf, 0) == 0) {
                loop_tries++;
                continue;
            }
            eof = true;
            break;
        }
        total += (size_t)r;
    }
    io_unlock();
    if (eof) c->eof = true;
    if (total > 0) {
        wb->nsamples = (u32)(total / sizeof(s16));
        DSP_FlushDataCache(wb->data_pcm16, total);
        ndspChnWaveBufAdd(c->ndsp, wb);
    }
}

static void process_deferred_free(void) {
    if (g_defer_count <= 0) return;
    u64 now = osGetTime();
    int dst = 0;
    for (int i = 0; i < g_defer_count; i++) {
        if (now >= g_defer[i].when) {
            mem_lock();
            linearFree(g_defer[i].mem);
            mem_unlock();
        } else {
            g_defer[dst++] = g_defer[i];
        }
    }
    g_defer_count = dst;
}

static void process_cmd(const AudioCmd *cmd) {
    if (cmd->cmd == CMD_STOP_ALL) {
        for (int i = 0; i < MAX_AUDIO; i++) {
            close_stream(&g_ch[i]);
        }
        return;
    }
    if (cmd->chan < 0 || cmd->chan >= MAX_AUDIO) return;
    AudioCh *c = &g_ch[cmd->chan];
    if (cmd->cmd == CMD_PLAY) {
        c->queue[0] = 0;
        start_stream(c, cmd->path, cmd->loop != 0);
    } else if (cmd->cmd == CMD_STOP) {
        close_stream(c);
    } else if (cmd->cmd == CMD_QUEUE) {
        if (!cmd->path[0]) {
            if (c->open) c->queue[0] = 0;
        } else if (!c->open || !c->active) {
            start_stream(c, cmd->path, true);
        } else {
            snprintf(c->queue, sizeof(c->queue), "%s", cmd->path);
        }
    }
}

static void apply_volume_if_needed(void) {
    float vol = g_volume;
    if (vol == g_applied_volume) return;
    g_applied_volume = vol;
    for (int i = 0; i < MAX_AUDIO; i++) {
        float mix[12];
        memset(mix, 0, sizeof(mix));
        mix[0] = vol;
        mix[1] = vol;
        ndspChnSetMix(g_ch[i].ndsp, mix);
    }
}

static bool all_buffers_done(const AudioCh *c) {
    for (int b = 0; b < NUM_BUFS; b++) {
        if (c->wb[b].status != NDSP_WBUF_DONE) return false;
    }
    return true;
}

static void audio_thread(void *arg) {
    (void)arg;
    while (!g_quit) {
        process_deferred_free();
        apply_volume_if_needed();

        // 1. Обрабатываем одну команду (start/stop/queue), чтобы новый звук
        //    начинал играть без лишней задержки.
        bool did_cmd = false;
        bool more_cmds = false;
        AudioCmd cmd;
        LightLock_Lock(&g_lock);
        if (g_cmd_count > 0) {
            cmd = g_cmds[g_cmd_head];
            g_cmd_head = (g_cmd_head + 1) % CMD_QUEUE_LEN;
            g_cmd_count--;
            did_cmd = true;
            more_cmds = (g_cmd_count > 0);
        }
        LightLock_Unlock(&g_lock);
        if (did_cmd) process_cmd(&cmd);

        // 2. Подпитываем все активные потоки (включая только что запущенный).
        bool any_work = false;
        for (int i = 0; i < MAX_AUDIO; i++) {
            AudioCh *c = &g_ch[i];
            if (!c->open || !c->active) continue;
            any_work = true;
            if (c->eof) {
                if (all_buffers_done(c)) {
                    if (c->queue[0]) {
                        char next[QUEUE_PATH_LEN];
                        strcpy(next, c->queue);
                        c->queue[0] = 0;
                        if (!start_stream(c, next, true)) {
                            c->queue[0] = 0;
                        }
                    } else if (c->loop) {
                        io_lock();
                        bool ok = ov_pcm_seek(&c->vf, 0) == 0;
                        io_unlock();
                        if (ok) c->eof = false;
                        else c->active = false;
                    } else {
                        close_stream(c);
                    }
                }
                continue;
            }
            // За один проход подпитываем каждый канал максимум одним
            // буфером: так несколько одновременно играющих дорожек
            // (музыка/фон/эмбиент/голос) не ждут, пока другой канал
            // декодирует всю свою очередь целиком.
            for (int b = 0; b < NUM_BUFS; b++) {
                if (c->wb[b].status == NDSP_WBUF_DONE) {
                    decode_into(c, &c->wb[b]);
                    break;
                }
            }
        }

        if (more_cmds) continue;
        if (!any_work && !did_cmd) {
            LightEvent_WaitTimeout(&g_event, 25000000LL);
        } else if (any_work) {
            LightEvent_WaitTimeout(&g_event, 10000000LL);
        }
    }
}

static void audio_callback(void *user) {
    (void)user;
    if (!g_quit) {
        LightEvent_Signal(&g_event);
    }
}

void audio_init(void) {
    memset(g_ch, 0, sizeof(g_ch));
    g_cmd_head = g_cmd_tail = g_cmd_count = 0;
    g_volume = 1.0f;
    g_applied_volume = -1.0f;
    g_quit = false;
    LightLock_Init(&g_lock);
    LightEvent_Init(&g_event, RESET_ONESHOT);
    for (int i = 0; i < MAX_AUDIO; i++) {
        g_ch[i].ndsp = i;
    }
    ndspSetCallback(audio_callback, NULL);
    // Как в исходной версии: чуть выше главного потока, чтобы tremor
    // гарантированно успевал декодировать без щелчков/скрежета. Главный
    // поток теперь разгружен пропуском статичных экранов.
    s32 prio = 0x30;
    svcGetThreadPriority(&prio, CUR_THREAD_HANDLE);
    prio -= 1;
    if (prio < 0x18) prio = 0x18;
    if (prio > 0x3F) prio = 0x3F;
    g_thread = threadCreate(audio_thread, NULL, 64 * 1024, prio, -1, false);
}

void audio_exit(void) {
    g_quit = true;
    LightEvent_Signal(&g_event);
    if (g_thread) {
        threadJoin(g_thread, UINT64_MAX);
        threadFree(g_thread);
        g_thread = NULL;
    }
    for (int i = 0; i < MAX_AUDIO; i++) {
        close_stream(&g_ch[i]);
    }
    for (int i = 0; i < g_defer_count; i++) {
        mem_lock();
        linearFree(g_defer[i].mem);
        mem_unlock();
    }
    g_defer_count = 0;
}

static void enqueue_cmd_locked(int chan, AudioCmdType type, const char *path, int loop) {
    if (g_cmd_count >= CMD_QUEUE_LEN) {
        // Переполнение маловероятно; отбрасываем самую старую команду,
        // чтобы свежие play/stop всё равно применились.
        g_cmd_head = (g_cmd_head + 1) % CMD_QUEUE_LEN;
        g_cmd_count--;
    }
    AudioCmd *cmd = &g_cmds[g_cmd_tail];
    cmd->chan = chan;
    cmd->cmd = (int)type;
    cmd->loop = loop;
    if (path) snprintf(cmd->path, sizeof(cmd->path), "%s", path);
    else cmd->path[0] = 0;
    g_cmd_tail = (g_cmd_tail + 1) % CMD_QUEUE_LEN;
    g_cmd_count++;
}

void audio_play(const char *channel, const char *relpath, int loop) {
    int i = find_channel(channel);
    if (i < 0) return;
    LightLock_Lock(&g_lock);
    enqueue_cmd_locked(i, CMD_PLAY, relpath, loop != 0);
    LightLock_Unlock(&g_lock);
    LightEvent_Signal(&g_event);
}

void audio_stop(const char *channel) {
    int i = find_channel(channel);
    if (i < 0) return;
    LightLock_Lock(&g_lock);
    enqueue_cmd_locked(i, CMD_STOP, NULL, 0);
    LightLock_Unlock(&g_lock);
    LightEvent_Signal(&g_event);
}

void audio_stop_all(void) {
    LightLock_Lock(&g_lock);
    g_cmd_head = g_cmd_tail = g_cmd_count = 0;
    enqueue_cmd_locked(-1, CMD_STOP_ALL, NULL, 0);
    LightLock_Unlock(&g_lock);
    LightEvent_Signal(&g_event);
}

void audio_set_volume(float v) {
    if (v < 0.0f) v = 0.0f;
    if (v > 1.0f) v = 1.0f;
    g_volume = v;
    LightEvent_Signal(&g_event);
}

void audio_queue(const char *channel, const char *relpath) {
    int i = find_channel(channel);
    if (i < 0) return;
    LightLock_Lock(&g_lock);
    enqueue_cmd_locked(i, CMD_QUEUE, relpath, 1);
    LightLock_Unlock(&g_lock);
    LightEvent_Signal(&g_event);
}
