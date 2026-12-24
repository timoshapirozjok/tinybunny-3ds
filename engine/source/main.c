#include <citro2d.h>
#include <3ds.h>

#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "audio.h"
#include "io.h"

#define TOP_W 400
#define TOP_H 240
#define BOT_W 320
#define BOT_H 240
#define FRAME_W 400
#define FRAME_H 225
#define FRAME_Y ((TOP_H - FRAME_H) / 2)

#define MAX_TEXT_CP 2048
#define MAX_LINES 6
#define TYPE_SPEED 55.0f // символов в секунду
#define LINE_H 14.0f
#define MAX_FLAGS 1024
#define FLAG_LEN 96
#define MAX_MENU_OPTIONS 24
#define MENU_VISIBLE_ROWS 8
#define MENU_LIST_X 8
#define MENU_LIST_Y 44
#define MENU_ROW_H 21
#define MAX_CALL_DEPTH 32
#define SKIP_BTN_X 200
#define SKIP_BTN_Y 72
#define SKIP_BTN_W 110
#define SKIP_BTN_H 22
#define BACK_BTN_X 10
#define BACK_BTN_Y 72
#define BACK_BTN_W 110
#define BACK_BTN_H 22
#define HISTORY_SLOTS 8
#define HISTORY_MAX_FLAGS 256
#define MAIN_ROW_X 24
#define MAIN_ROW_Y0 54
#define MAIN_ROW_W 272
#define MAIN_ROW_H 30
#define MAIN_ROW_GAP 3

// ---------------------------------------------------------------------------
// События film.txt
// ---------------------------------------------------------------------------
typedef enum {
    EV_FRAME,
    EV_AUDIO,
    EV_TEXT,
    EV_CHOICE,
    EV_WAIT,
    EV_PAUSE,
    EV_END,
    EV_MENU,
    EV_OPT,
    EV_GOTO,
    EV_JFALSE,
    EV_CHK_HAS,
    EV_CHK_SEEN,
    EV_CHK_NOT,
    EV_CHK_AND,
    EV_CHK_OR,
    EV_SET,
    EV_DROP,
    EV_RESET,
    EV_CALL,
    EV_RET,
    EV_MINI,
    EV_PHONE,
    EV_PHONE_NUM
} EventType;

// Строковые поля указывают внутрь буфера film.txt: это позволяет держать
// в памяти сценарий целиком (десятки тысяч событий) без огромных структур.
typedef struct {
    EventType type;
    int frame_id;
    int fade_ms;
    int pause_ms;
    const char *fields[4];
} Event;

static Event *g_events = NULL;
static int g_event_count = 0;
static int g_event_cap = 0;
static char *g_film_buf = NULL;

// ---------------------------------------------------------------------------
// Шрифт
// ---------------------------------------------------------------------------
typedef struct {
    uint32_t cp;
    uint16_t x, y, w, h;
    int16_t xoff, yoff, adv;
} Glyph;

static C2D_SpriteSheet g_font_sheet = NULL;
static C2D_Image g_font_img;
static uint16_t g_atlas_w = 0, g_atlas_h = 0;
static Glyph g_glyphs[512];
static int g_glyph_count = 0;

// Шрифт интерфейса (оригинальный razor_k.ttf) и UI-ассеты
static C2D_SpriteSheet g_ui_font_sheet = NULL;
static C2D_Image g_ui_font_img;
static uint16_t g_ui_atlas_w = 0, g_ui_atlas_h = 0;
static Glyph g_ui_glyphs[512];
static int g_ui_glyph_count = 0;
static bool g_ui_font_ok = false;
static C2D_SpriteSheet g_ui_menu_sheet = NULL;
static C2D_SpriteSheet g_ui_menu_sheet_en = NULL;
static C2D_SpriteSheet g_ui_bottom_sheet = NULL;
static C2D_SpriteSheet g_ui_dialog_sheet = NULL;
static C2D_SpriteSheet g_ui_plaska_sheet = NULL;
#define UI_LINE_H 19.0f

// ---------------------------------------------------------------------------
// Кадры
// ---------------------------------------------------------------------------
static C2D_SpriteSheet g_cur_sheet = NULL;
static C2D_SpriteSheet g_prev_sheet = NULL;
static int g_cur_frame = -1;
static u64 g_fade_start = 0;
static int g_fade_ms = 0;
static char g_frame_fx[64] = "";
static char g_prev_fx[64] = "";
static int g_anim_start_id = -1;
static int g_anim_count = 0;
static int g_anim_delay_ms = 0;
static int g_anim_loop = 0;
static u64 g_anim_start_time = 0;
static unsigned char *g_frame_tmp_buf = NULL;
static int g_block_idx = 0;
static int g_call_stack[MAX_CALL_DEPTH];
static int g_call_depth = 0;
static char g_end_heading[192] = "Конец";
static char g_end_sub[256] = "";

// ---------------------------------------------------------------------------
// Сохранения и глобальное состояние (аудио для восстановления)
// ---------------------------------------------------------------------------
#define TRACKED_CHANNELS 21
static const char *kTrackedChannels[TRACKED_CHANNELS] = {
    "music", "music2", "fon", "ambient", "ambient2", "ambient3",
    "voice", "test_one", "test_two", "test_three", "test_four",
    "test_five", "test_six", "test_seven", "wtf", "sfx", "sound",
    "movie", "goose_1", "goose_2", "test_foure"
};
static char g_chan_path[TRACKED_CHANNELS][512];
static unsigned char g_chan_loop[TRACKED_CHANNELS];
static int g_last_autosave_block = -1;
static u64 g_last_autosave = 0;
static char g_toast[160] = "";
static u64 g_toast_until = 0;
static bool g_sys_open = false;
static int g_sys_sel = 0;
static u64 g_sys_opened_at = 0;
static const char *kSysItems[8] = {
    "Продолжить", "Сохранить: слот 1", "Сохранить: слот 2", "Сохранить: слот 3",
    "Загрузить: слот 1", "Загрузить: слот 2", "Загрузить: слот 3", "Загрузить автосохранение"
};
static const char *kSysItemsEn[8] = {
    "Continue", "Save: slot 1", "Save: slot 2", "Save: slot 3",
    "Load: slot 1", "Load: slot 2", "Load: slot 3", "Load autosave"
};
static bool g_lang_en = false;
static char g_save_paths[4][64] = {
    "sdmc:/tinybunny3ds_save1.sav",
    "sdmc:/tinybunny3ds_save2.sav",
    "sdmc:/tinybunny3ds_save3.sav",
    "sdmc:/tinybunny3ds_auto.sav"
};

static const char *L(const char *ru, const char *en) {
    return g_lang_en ? en : ru;
}

static void update_save_paths(void) {
    if (g_lang_en) {
        snprintf(g_save_paths[0], sizeof(g_save_paths[0]), "sdmc:/tinybunny3ds_en_save1.sav");
        snprintf(g_save_paths[1], sizeof(g_save_paths[1]), "sdmc:/tinybunny3ds_en_save2.sav");
        snprintf(g_save_paths[2], sizeof(g_save_paths[2]), "sdmc:/tinybunny3ds_en_save3.sav");
        snprintf(g_save_paths[3], sizeof(g_save_paths[3]), "sdmc:/tinybunny3ds_en_auto.sav");
    } else {
        snprintf(g_save_paths[0], sizeof(g_save_paths[0]), "sdmc:/tinybunny3ds_save1.sav");
        snprintf(g_save_paths[1], sizeof(g_save_paths[1]), "sdmc:/tinybunny3ds_save2.sav");
        snprintf(g_save_paths[2], sizeof(g_save_paths[2]), "sdmc:/tinybunny3ds_save3.sav");
        snprintf(g_save_paths[3], sizeof(g_save_paths[3]), "sdmc:/tinybunny3ds_auto.sav");
    }
}

static void load_language_config(void) {
    io_lock();
    FILE *f = fopen("sdmc:/tinybunny3ds_lang.cfg", "rb");
    if (f) {
        char buf[32] = "";
        if (fgets(buf, sizeof(buf), f)) {
            if (strncmp(buf, "en", 2) == 0) g_lang_en = true;
            else if (strncmp(buf, "ru", 2) == 0) g_lang_en = false;
        }
        fclose(f);
    }
    io_unlock();
    update_save_paths();
}

static void save_language_config(void) {
    io_lock();
    FILE *f = fopen("sdmc:/tinybunny3ds_lang.cfg", "wb");
    if (f) {
        fputs(g_lang_en ? "en\n" : "ru\n", f);
        fclose(f);
    }
    io_unlock();
}

// Асинхронное автосохранение: главный поток лишь копирует снимок, а запись
// на SD делает отдельный поток (на Old 3DS запись может занимать десятки мс).
typedef struct {
    int block;
    int frame;
    char fx[64];
    int scene_count;
    char scene_flags[MAX_FLAGS][FLAG_LEN];
    int global_count;
    char global_flags[MAX_FLAGS][FLAG_LEN];
    char chan_path[TRACKED_CHANNELS][512];
    unsigned char chan_loop[TRACKED_CHANNELS];
    int call_depth;
    int call_stack[MAX_CALL_DEPTH];
} AutoSaveSnap;

static AutoSaveSnap g_auto_snap;
static LightLock g_auto_lock;
static LightEvent g_auto_event;
static Thread g_auto_thread = NULL;
static volatile bool g_auto_quit = false;
static bool g_auto_busy = false;
static bool g_auto_ready = false;

// История реплик для кнопки «Назад» (rollback как в оригинале).
typedef struct {
    int event_idx;
    int frame_id;
    char fx[64];
    int scene_count;
    char scene_flags[HISTORY_MAX_FLAGS][FLAG_LEN];
    int global_count;
    char global_flags[HISTORY_MAX_FLAGS][FLAG_LEN];
} HistorySnap;

static HistorySnap g_history[HISTORY_SLOTS];
static int g_history_head = 0;
static int g_history_count = 0;
static bool g_history_restore = false;
static int g_bottom_last_hist = -1;

// ---------------------------------------------------------------------------
// Состояние сценария
// ---------------------------------------------------------------------------
typedef enum {
    MODE_NONE,
    MODE_PAUSE,
    MODE_TEXT,
    MODE_CHOICE,
    MODE_MENU,
    MODE_END,
    MODE_MINI,
    MODE_PHONE
} Mode;

static Mode g_mode = MODE_NONE;
static int g_event_idx = 0;
static u64 g_pause_start = 0;
static int g_pause_dur = 0;
static char g_choice_caption[512];
static bool g_skip_toggle = false;
static bool g_skip_held = false;
static bool g_in_main_menu = true;
static bool g_request_quit = false;
static int g_main_page = 0;
static int g_main_sel = 0;
static int g_volume_pct = 100;
static u64 g_menu_start = 0;
// Оптимизация для Old 3DS: нижний экран статичен в большинстве режимов,
// поэтому перерисовываем его только при изменениях (2 кадра — оба буфера).
static int g_bottom_redraw = 2;
static int g_bottom_last_mode = -1;
static bool g_bottom_last_skip = false;
static bool g_bottom_last_main = false;
static bool g_bottom_last_sys = false;
// Верхний экран тоже не перерисовываем каждый кадр, когда он статичен
// (обычный текст без анимаций/снега): это сильно снижает нагрузку на Old 3DS.
static int g_top_redraw = 2;
static int g_top_last_mode = -1;
static int g_top_last_frame = -1;
static int g_top_last_revealed = -1;
static int g_top_last_blink = -1;
static bool g_top_last_toast = false;
static bool g_top_last_sys = false;
static bool g_top_last_fading = false;

// Мини-игры (тайминг/ритм) и телефонный экран
static char g_mini_kind[16];
static char g_mini_title[128];
static char g_mini_hint[256];
static int g_mini_rounds = 1;
static int g_mini_hits = 0;
static int g_mini_lives = 1;
static int g_mini_lives_left = 1;
static int g_mini_speed = 500;
static int g_mini_width = 180;
static float g_mini_pos = 0.0f;
static int g_mini_dir = 1;
static int g_mini_zone = 500;
static int g_mini_success = -1;
static int g_mini_fail = -1;
static int g_mini_abort = -1;
static u64 g_mini_last = 0;
static u64 g_mini_flash_until = 0;
static bool g_mini_flash_ok = false;

#define PHONE_MAP_MAX 128
static int g_phone_wrong = -1;
static char g_phone_number[16] = "";
static int g_phone_sel = 0;
static char g_phone_keys[PHONE_MAP_MAX][12];
static int g_phone_targets[PHONE_MAP_MAX];
static int g_phone_map_count = 0;

// Тематические фоны мини-игр (загружаются только на время мини-игры)
static C2D_SpriteSheet g_mini_bg_sheet = NULL;
static C2D_SpriteSheet g_mini_extra_sheet = NULL;

// ---------------------------------------------------------------------------
// Флаги и условия (SceneFlags / Flags)
// ---------------------------------------------------------------------------
static char g_scene_flags[MAX_FLAGS][FLAG_LEN];
static int g_scene_flag_count = 0;
static char g_global_flags[MAX_FLAGS][FLAG_LEN];
static int g_global_flag_count = 0;
static bool g_cond_stack[64];
static int g_cond_top = 0;

// ---------------------------------------------------------------------------
// Интерактивное меню
// ---------------------------------------------------------------------------
typedef struct {
    char caption[192];
    int target;
} MenuOption;

static MenuOption g_menu_opts[MAX_MENU_OPTIONS];
static int g_menu_count = 0;
static int g_menu_sel = 0;
static char g_menu_title[128];

static uint32_t g_text_cp[MAX_TEXT_CP];
static int g_text_total_chars = 0;
static int g_line_start[MAX_LINES];
static int g_line_len[MAX_LINES];
static int g_line_count = 0;
static u64 g_text_start = 0;
static int g_revealed = 0;

static char g_speaker[128];
static bool g_ndsp_ok = false;

// ---------------------------------------------------------------------------
// Загрузка film.txt
// ---------------------------------------------------------------------------
// Полный порт не помещается в 3dsx, поэтому сначала ищем внешние ассеты
// на SD-карте (/3ds/tinybunny3ds/...), а при их отсутствии — во встроенном romfs.
static int g_asset_sd_mode = -1;

static bool resolve_asset_path(char *out, size_t out_size, const char *rel) {
    // Проверяем наличие SD-пакета один раз, а не fopen'ом на каждый кадр/звук:
    // на Old 3DS лишние обращения к SD заметно тормозят загрузку.
    if (g_asset_sd_mode < 0) {
        FILE *f = fopen("sdmc:/3ds/tinybunny3ds/film.txt", "rb");
        if (f) {
            fclose(f);
            g_asset_sd_mode = 1;
        } else {
            g_asset_sd_mode = 0;
        }
    }
    if (g_asset_sd_mode) {
        snprintf(out, out_size, "sdmc:/3ds/tinybunny3ds/%s", rel);
    } else {
        snprintf(out, out_size, "romfs:/%s", rel);
    }
    return true;
}

static bool load_film(void) {
    char path[256];
    resolve_asset_path(path, sizeof(path), g_lang_en ? "film_en.txt" : "film.txt");
    io_lock();
    FILE *fp = fopen(path, "rb");
    if (!fp && g_lang_en) {
        // Английский сценарий мог не попасть на SD — откатываемся на русский.
        io_unlock();
        g_lang_en = false;
        update_save_paths();
        resolve_asset_path(path, sizeof(path), "film.txt");
        io_lock();
        fp = fopen(path, "rb");
    }
    if (!fp) {
        io_unlock();
        return false;
    }
    free(g_events);
    g_events = NULL;
    g_event_count = 0;
    g_event_cap = 0;
    free(g_film_buf);
    g_film_buf = NULL;

    if (fseek(fp, 0, SEEK_END) != 0) {
        fclose(fp);
        io_unlock();
        return false;
    }
    long size = ftell(fp);
    if (size < 0) {
        fclose(fp);
        io_unlock();
        return false;
    }
    rewind(fp);
    g_film_buf = (char *)malloc((size_t)size + 1);
    if (!g_film_buf) {
        fclose(fp);
        io_unlock();
        return false;
    }
    size_t got = fread(g_film_buf, 1, (size_t)size, fp);
    fclose(fp);
    io_unlock();
    g_film_buf[got] = 0;

    char *cursor = g_film_buf;
    char *end = g_film_buf + got;
    bool first = true;
    while (cursor < end) {
        char *line = cursor;
        char *nl = memchr(cursor, '\n', (size_t)(end - cursor));
        if (nl) {
            *nl = 0;
            cursor = nl + 1;
        } else {
            cursor = end;
        }
        size_t n = strlen(line);
        while (n > 0 && line[n - 1] == '\r') line[--n] = 0;
        if (first) {
            first = false;
            if (strncmp(line, "FILM1", 5) == 0) continue;
        }
        if (!line[0]) continue;

        // разбиваем по табуляции на команду и до 4 полей
        char *parts[5] = {0};
        int pc = 0;
        char *q = line;
        parts[pc++] = q;
        while (*q && pc < 5) {
            if (*q == '\t') {
                *q = 0;
                parts[pc++] = q + 1;
            }
            q++;
        }
        if (pc == 0) continue;

        if (g_event_count >= g_event_cap) {
            int new_cap = g_event_cap ? g_event_cap * 2 : 1024;
            Event *ne = (Event *)realloc(g_events, (size_t)new_cap * sizeof(Event));
            if (!ne) break;
            g_events = ne;
            g_event_cap = new_cap;
        }
        Event *ev = &g_events[g_event_count];
        memset(ev, 0, sizeof(*ev));
        ev->fields[0] = "";
        ev->fields[1] = "";
        ev->fields[2] = "";
        ev->fields[3] = "";

        if (strcmp(parts[0], "FRAME") == 0) {
            ev->type = EV_FRAME;
            ev->frame_id = pc > 1 ? atoi(parts[1]) : -1;
            ev->fade_ms = pc > 2 ? atoi(parts[2]) : 0;
            if (pc > 3) ev->fields[0] = parts[3];
            if (pc > 4) ev->fields[1] = parts[4];
        } else if (strcmp(parts[0], "AUDIO") == 0) {
            ev->type = EV_AUDIO;
            if (pc > 1) ev->fields[0] = parts[1];
            if (pc > 2) ev->fields[1] = parts[2];
            if (pc > 3) ev->fields[2] = parts[3];
            if (pc > 4) ev->fields[3] = parts[4];
        } else if (strcmp(parts[0], "TEXT") == 0) {
            ev->type = EV_TEXT;
            if (pc > 1) ev->fields[0] = parts[1]; // speaker
            if (pc > 2) ev->fields[1] = parts[2]; // text
        } else if (strcmp(parts[0], "CHOICE") == 0) {
            ev->type = EV_CHOICE;
            if (pc > 1) ev->fields[0] = parts[1];
        } else if (strcmp(parts[0], "WAIT") == 0) {
            ev->type = EV_WAIT;
            if (pc > 1) ev->fields[0] = parts[1];
        } else if (strcmp(parts[0], "PAUSE") == 0) {
            ev->type = EV_PAUSE;
            ev->pause_ms = pc > 1 ? atoi(parts[1]) : 0;
        } else if (strcmp(parts[0], "END") == 0) {
            ev->type = EV_END;
            if (pc > 1 && parts[1][0]) ev->fields[0] = parts[1];
            if (pc > 2) ev->fields[1] = parts[2];
        } else if (strcmp(parts[0], "MENU") == 0) {
            ev->type = EV_MENU;
            if (pc > 1) ev->fields[0] = parts[1];
        } else if (strcmp(parts[0], "OPT") == 0) {
            ev->type = EV_OPT;
            if (pc > 1) ev->fields[0] = parts[1];
            ev->frame_id = pc > 2 ? atoi(parts[2]) : 0;
            if (pc > 3) ev->fields[1] = parts[3];
        } else if (strcmp(parts[0], "GOTO") == 0 || strcmp(parts[0], "JFALSE") == 0 ||
                   strcmp(parts[0], "CALL") == 0) {
            if (parts[0][0] == 'G') ev->type = EV_GOTO;
            else if (parts[0][0] == 'C') ev->type = EV_CALL;
            else ev->type = EV_JFALSE;
            ev->frame_id = pc > 1 ? atoi(parts[1]) : 0;
        } else if (strcmp(parts[0], "RET") == 0) {
            ev->type = EV_RET;
        } else if (strcmp(parts[0], "CHK_HAS") == 0 || strcmp(parts[0], "CHK_SEEN") == 0) {
            ev->type = (parts[0][4] == 'H') ? EV_CHK_HAS : EV_CHK_SEEN;
            if (pc > 1) ev->fields[0] = parts[1];
            if (pc > 2) ev->fields[1] = parts[2];
        } else if (strcmp(parts[0], "CHK_NOT") == 0) {
            ev->type = EV_CHK_NOT;
        } else if (strcmp(parts[0], "CHK_AND") == 0) {
            ev->type = EV_CHK_AND;
        } else if (strcmp(parts[0], "CHK_OR") == 0) {
            ev->type = EV_CHK_OR;
        } else if (strcmp(parts[0], "SET") == 0 || strcmp(parts[0], "DROP") == 0) {
            ev->type = (parts[0][0] == 'S') ? EV_SET : EV_DROP;
            if (pc > 1) ev->fields[0] = parts[1];
            if (pc > 2) ev->fields[1] = parts[2];
        } else if (strcmp(parts[0], "RESET") == 0) {
            ev->type = EV_RESET;
            if (pc > 1) ev->fields[0] = parts[1];
        } else if (strcmp(parts[0], "MINI") == 0) {
            ev->type = EV_MINI;
            if (pc > 1) ev->fields[0] = parts[1];
            if (pc > 2) ev->fields[1] = parts[2];
            if (pc > 3) ev->fields[2] = parts[3];
            if (pc > 4) ev->fields[3] = parts[4];
        } else if (strcmp(parts[0], "PHONE") == 0) {
            ev->type = EV_PHONE;
            if (pc > 1) ev->fields[0] = parts[1];
        } else if (strcmp(parts[0], "PHONE_NUM") == 0) {
            ev->type = EV_PHONE_NUM;
            if (pc > 1) ev->fields[0] = parts[1];
            if (pc > 2) ev->fields[1] = parts[2];
        } else {
            continue;
        }
        g_event_count++;
    }
    return true;
}

// ---------------------------------------------------------------------------
// Фоновая предзагрузка и распаковка кадров (Old 3DS: убирает задержку
// смены сцен — SD-чтение и LZ11 выполняются в отдельном потоке, главный
// поток только загружает готовый RGB565-буфер в текстуру).
// ---------------------------------------------------------------------------
#define PF_SLOTS 4
#define PF_WANTS 4
#define PF_TEX_UNCOMP 262144u
#define PF_TEX_TOTAL (0x15u + PF_TEX_UNCOMP)

typedef struct {
    volatile int state; // 0 = свободен, 1 = загружается, 2 = готов, 3 = забирает главный поток
    int frame_id;
    unsigned char *buf;
    size_t len;
} PfSlot;

static PfSlot g_pf_slots[PF_SLOTS];
static int g_pf_want[PF_WANTS];
static LightLock g_pf_lock;
static LightEvent g_pf_event;
static Thread g_pf_thread = NULL;
static volatile bool g_pf_quit = false;
static bool g_pf_ready = false;

static void pf_build_path(char *out, size_t n, int id, bool flat) {
    const char *prefix = g_asset_sd_mode ? "sdmc:/3ds/tinybunny3ds/" : "romfs:/";
    if (!flat) {
        snprintf(out, n, "%sframes/%03d/f%04d.t3x", prefix, id / 100, id);
    } else {
        snprintf(out, n, "%sframes/f%04d.t3x", prefix, id);
    }
}

// Читает оригинальный (сжатый) t3x с SD/romfs в буфер слота.
static bool pf_load_into(int id, unsigned char *out, size_t *out_len) {
    char path[256];
    pf_build_path(path, sizeof(path), id, false);
    io_lock();
    FILE *f = fopen(path, "rb");
    if (!f) {
        pf_build_path(path, sizeof(path), id, true);
        f = fopen(path, "rb");
    }
    if (!f) {
        io_unlock();
        return false;
    }
    setvbuf(f, NULL, _IOFBF, 16384);
    if (fseek(f, 0, SEEK_END) != 0) {
        fclose(f);
        io_unlock();
        return false;
    }
    long sz = ftell(f);
    if (sz < 0x15 || (size_t)sz > PF_TEX_TOTAL) {
        fclose(f);
        io_unlock();
        return false;
    }
    rewind(f);
    io_unlock();
    size_t got = 0;
    while (got < (size_t)sz) {
        size_t chunk = (size_t)sz - got;
        if (chunk > 8192) chunk = 8192;
        io_lock();
        size_t r = fread(out + got, 1, chunk, f);
        io_unlock();
        if (r == 0) break;
        got += r;
        if (got < (size_t)sz) svcSleepThread(500000LL);
    }
    io_lock();
    fclose(f);
    io_unlock();
    if (got != (size_t)sz) return false;
    *out_len = got;
    return true;
}

static void pf_worker(void *arg) {
    (void)arg;
    while (true) {
        int id = -1, slot_idx = -1;
        LightLock_Lock(&g_pf_lock);
        if (g_pf_quit) {
            LightLock_Unlock(&g_pf_lock);
            break;
        }
        for (int w = 0; w < PF_WANTS && id < 0; w++) {
            int want = g_pf_want[w];
            if (want < 0) continue;
            g_pf_want[w] = -1;
            bool present = false;
            for (int s = 0; s < PF_SLOTS; s++) {
                if (g_pf_slots[s].frame_id == want && g_pf_slots[s].state != 0) {
                    present = true;
                    break;
                }
            }
            if (present) continue;
            int free_slot = -1;
            for (int s = 0; s < PF_SLOTS; s++) {
                if (g_pf_slots[s].state == 0) { free_slot = s; break; }
            }
            if (free_slot < 0) {
                for (int s = 0; s < PF_SLOTS; s++) {
                    if (g_pf_slots[s].state == 2) { free_slot = s; break; }
                }
            }
            if (free_slot < 0) continue;
            g_pf_slots[free_slot].state = 1;
            g_pf_slots[free_slot].frame_id = want;
            g_pf_slots[free_slot].len = 0;
            id = want;
            slot_idx = free_slot;
        }
        LightLock_Unlock(&g_pf_lock);

        if (id < 0) {
            LightEvent_WaitTimeout(&g_pf_event, 50000000LL);
            continue;
        }
        size_t len = 0;
        bool ok = pf_load_into(id, g_pf_slots[slot_idx].buf, &len);
        LightLock_Lock(&g_pf_lock);
        if (ok && !g_pf_quit) {
            g_pf_slots[slot_idx].len = len;
            g_pf_slots[slot_idx].state = 2;
        } else {
            g_pf_slots[slot_idx].state = 0;
            g_pf_slots[slot_idx].frame_id = -1;
        }
        LightLock_Unlock(&g_pf_lock);
        // Даём SD-контроллеру и аудио-потоку передышку между кадрами.
        svcSleepThread(3000000LL);
    }
}

static void frame_prefetch_init(void) {
    if (g_pf_ready) return;
    LightLock_Init(&g_pf_lock);
    LightEvent_Init(&g_pf_event, RESET_ONESHOT);
    for (int i = 0; i < PF_SLOTS; i++) {
        g_pf_slots[i].state = 0;
        g_pf_slots[i].frame_id = -1;
        g_pf_slots[i].len = 0;
        g_pf_slots[i].buf = (unsigned char *)malloc(PF_TEX_TOTAL);
        if (!g_pf_slots[i].buf) {
            for (int j = 0; j < i; j++) { free(g_pf_slots[j].buf); g_pf_slots[j].buf = NULL; }
            return;
        }
    }
    for (int i = 0; i < PF_WANTS; i++) g_pf_want[i] = -1;
    g_pf_quit = false;
    s32 prio = 0x30;
    svcGetThreadPriority(&prio, CUR_THREAD_HANDLE);
    prio += 4;
    if (prio < 0x18) prio = 0x18;
    if (prio > 0x3F) prio = 0x3F;
    g_pf_thread = threadCreate(pf_worker, NULL, 64 * 1024, prio, -1, false);
    g_pf_ready = (g_pf_thread != NULL);
    if (!g_pf_ready) {
        for (int i = 0; i < PF_SLOTS; i++) { free(g_pf_slots[i].buf); g_pf_slots[i].buf = NULL; }
    }
}

static void frame_prefetch_shutdown(void) {
    if (!g_pf_ready) return;
    LightLock_Lock(&g_pf_lock);
    g_pf_quit = true;
    LightLock_Unlock(&g_pf_lock);
    LightEvent_Signal(&g_pf_event);
    if (g_pf_thread) {
        threadJoin(g_pf_thread, UINT64_MAX);
        threadFree(g_pf_thread);
        g_pf_thread = NULL;
    }
    for (int i = 0; i < PF_SLOTS; i++) {
        free(g_pf_slots[i].buf);
        g_pf_slots[i].buf = NULL;
        g_pf_slots[i].state = 0;
        g_pf_slots[i].frame_id = -1;
    }
    g_pf_ready = false;
}

static void frame_prefetch_set(const int *ids, int n) {
    if (!g_pf_ready) return;
    LightLock_Lock(&g_pf_lock);
    for (int i = 0; i < PF_WANTS; i++) g_pf_want[i] = -1;
    int k = 0;
    for (int i = 0; i < n && k < PF_WANTS; i++) {
        int id = ids[i];
        if (id < 0 || id == g_cur_frame) continue;
        bool dup = false;
        for (int j = 0; j < k; j++) if (g_pf_want[j] == id) { dup = true; break; }
        if (!dup) g_pf_want[k++] = id;
    }
    LightLock_Unlock(&g_pf_lock);
    if (k > 0) LightEvent_Signal(&g_pf_event);
}

static int g_pf_scan_idx = -1;
static int g_pf_scan_frame = -1;
static int g_pf_scan_mode = -1;
static int g_pf_scan_sel = -1;

static void pf_collect_from(int start, int *ids, int max_ids, int *count) {
    int idx = start;
    int steps = 0;
    int jumps = 0;
    while (idx >= 0 && idx < g_event_count && steps < 160 && *count < max_ids) {
        steps++;
        const Event *ev = &g_events[idx];
        if (ev->type == EV_FRAME) {
            int fid = ev->frame_id;
            if (fid >= 0 && fid != g_cur_frame) {
                bool dup = false;
                for (int i = 0; i < *count; i++) if (ids[i] == fid) { dup = true; break; }
                if (!dup) ids[(*count)++] = fid;
            }
            idx++;
        } else if (ev->type == EV_GOTO || ev->type == EV_CALL) {
            if (++jumps > 4) break;
            idx = ev->frame_id;
        } else if (ev->type == EV_MENU || ev->type == EV_MINI ||
                   ev->type == EV_PHONE || ev->type == EV_END) {
            break;
        } else {
            idx++;
        }
    }
}

static void frame_prefetch_poll(void) {
    if (!g_pf_ready || g_in_main_menu || g_sys_open) return;
    if (g_event_idx == g_pf_scan_idx && g_cur_frame == g_pf_scan_frame &&
        (int)g_mode == g_pf_scan_mode &&
        (g_mode != MODE_MENU || g_menu_sel == g_pf_scan_sel)) {
        return;
    }
    g_pf_scan_idx = g_event_idx;
    g_pf_scan_frame = g_cur_frame;
    g_pf_scan_mode = (int)g_mode;
    g_pf_scan_sel = g_menu_sel;
    int ids[PF_WANTS];
    int count = 0;
    if (g_anim_count > 1) {
        int cur_idx = g_cur_frame - g_anim_start_id;
        if (cur_idx < 0) cur_idx = 0;
        for (int k = 1; k <= PF_WANTS && count < PF_WANTS; k++) {
            int ni = cur_idx + k;
            if (g_anim_loop) ni %= g_anim_count;
            else if (ni >= g_anim_count) break;
            ids[count++] = g_anim_start_id + ni;
        }
    } else if (g_mode == MODE_MENU) {
        if (g_menu_sel >= 0 && g_menu_sel < g_menu_count) {
            pf_collect_from(g_menu_opts[g_menu_sel].target, ids, 1, &count);
        }
    } else if (g_mode != MODE_MINI && g_mode != MODE_PHONE && g_mode != MODE_END) {
        // Для обычного текста достаточно одного следующего кадра — меньше
        // нагрузки на SD, звук не конкурирует с предзагрузкой.
        pf_collect_from(g_event_idx, ids, 1, &count);
    }
    frame_prefetch_set(ids, count);
}

// ---------------------------------------------------------------------------
static int glyph_cmp(const void *a, const void *b) {
    uint32_t ca = ((const Glyph *)a)->cp;
    uint32_t cb = ((const Glyph *)b)->cp;
    return (ca > cb) - (ca < cb);
}

static bool load_atlas_font(const char *atlas_rel, const char *bin_rel,
                            C2D_SpriteSheet *out_sheet, C2D_Image *out_img,
                            uint16_t *out_w, uint16_t *out_h,
                            Glyph *glyphs, int *out_count) {
    char path[256];
    resolve_asset_path(path, sizeof(path), atlas_rel);
    C2D_SpriteSheet sheet = C2D_SpriteSheetLoad(path);
    if (!sheet) return false;
    C2D_Image img = C2D_SpriteSheetGetImage(sheet, 0);
    resolve_asset_path(path, sizeof(path), bin_rel);
    FILE *fp = fopen(path, "rb");
    if (!fp) {
        C2D_SpriteSheetFree(sheet);
        return false;
    }
    uint16_t hdr[3];
    if (fread(hdr, sizeof(uint16_t), 3, fp) != 3) {
        fclose(fp);
        C2D_SpriteSheetFree(sheet);
        return false;
    }
    *out_w = hdr[0];
    *out_h = hdr[1];
    int count = hdr[2];
    if (count > 512) count = 512;
    *out_count = 0;
    for (int i = 0; i < count; i++) {
        uint32_t cp;
        uint16_t x, y, w, h, pad;
        int16_t xoff, yoff, adv;
        if (fread(&cp, 4, 1, fp) != 1) break;
        if (fread(&x, 2, 1, fp) != 1) break;
        if (fread(&y, 2, 1, fp) != 1) break;
        if (fread(&w, 2, 1, fp) != 1) break;
        if (fread(&h, 2, 1, fp) != 1) break;
        if (fread(&xoff, 2, 1, fp) != 1) break;
        if (fread(&yoff, 2, 1, fp) != 1) break;
        if (fread(&adv, 2, 1, fp) != 1) break;
        if (fread(&pad, 2, 1, fp) != 1) break;
        Glyph *g = &glyphs[(*out_count)++];
        g->cp = cp;
        g->x = x;
        g->y = y;
        g->w = w;
        g->h = h;
        g->xoff = xoff;
        g->yoff = yoff;
        g->adv = adv;
    }
    fclose(fp);
    qsort(glyphs, *out_count, sizeof(Glyph), glyph_cmp);
    *out_sheet = sheet;
    *out_img = img;
    return true;
}

static bool load_font(void) {
    return load_atlas_font("font_atlas.t3x", "font.bin",
                           &g_font_sheet, &g_font_img, &g_atlas_w, &g_atlas_h,
                           g_glyphs, &g_glyph_count);
}

static bool load_ui_font(void) {
    g_ui_font_ok = load_atlas_font("font_ui_atlas.t3x", "font_ui.bin",
                                   &g_ui_font_sheet, &g_ui_font_img,
                                   &g_ui_atlas_w, &g_ui_atlas_h,
                                   g_ui_glyphs, &g_ui_glyph_count);
    return g_ui_font_ok;
}

static C2D_SpriteSheet load_ui_sheet(const char *rel) {
    char path[256];
    resolve_asset_path(path, sizeof(path), rel);
    io_lock();
    mem_lock();
    C2D_SpriteSheet s = C2D_SpriteSheetLoad(path);
    mem_unlock();
    io_unlock();
    return s;
}

static void free_sheet_safe(C2D_SpriteSheet sheet) {
    if (!sheet) return;
    mem_lock();
    C2D_SpriteSheetFree(sheet);
    mem_unlock();
}

static void load_ui_assets(void) {
    g_ui_menu_sheet = load_ui_sheet("ui/menu_bg.t3x");
    g_ui_menu_sheet_en = load_ui_sheet("ui/menu_bg_en.t3x");
    g_ui_bottom_sheet = load_ui_sheet("ui/bottom_bg.t3x");
    g_ui_dialog_sheet = load_ui_sheet("ui/dialog_panel.t3x");
    g_ui_plaska_sheet = load_ui_sheet("ui/plaska.t3x");
    load_ui_font();
}

static void free_ui_assets(void) {
    if (g_ui_menu_sheet) free_sheet_safe(g_ui_menu_sheet);
    if (g_ui_menu_sheet_en) free_sheet_safe(g_ui_menu_sheet_en);
    if (g_ui_bottom_sheet) free_sheet_safe(g_ui_bottom_sheet);
    if (g_ui_dialog_sheet) free_sheet_safe(g_ui_dialog_sheet);
    if (g_ui_plaska_sheet) free_sheet_safe(g_ui_plaska_sheet);
    if (g_ui_font_sheet) free_sheet_safe(g_ui_font_sheet);
    g_ui_menu_sheet = g_ui_menu_sheet_en = g_ui_bottom_sheet = g_ui_dialog_sheet = g_ui_plaska_sheet = NULL;
    g_ui_font_sheet = NULL;
}

static const Glyph *find_glyph(uint32_t cp) {
    int lo = 0, hi = g_glyph_count - 1;
    while (lo <= hi) {
        int mid = (lo + hi) / 2;
        if (g_glyphs[mid].cp == cp) return &g_glyphs[mid];
        if (g_glyphs[mid].cp < cp) lo = mid + 1;
        else hi = mid - 1;
    }
    return NULL;
}

static int glyph_adv(uint32_t cp) {
    const Glyph *g = find_glyph(cp);
    return g ? g->adv : 7;
}

static const char *utf8_decode(const char *s, uint32_t *cp) {
    unsigned char c = (unsigned char)*s;
    if (c == 0) {
        *cp = 0;
        return s;
    }
    if (c < 0x80) {
        *cp = c;
        return s + 1;
    }
    if ((c & 0xE0) == 0xC0 && s[1]) {
        *cp = ((uint32_t)(c & 0x1F) << 6) | (uint32_t)(s[1] & 0x3F);
        return s + 2;
    }
    if ((c & 0xF0) == 0xE0 && s[1] && s[2]) {
        *cp = ((uint32_t)(c & 0x0F) << 12) | ((uint32_t)(s[1] & 0x3F) << 6) | (uint32_t)(s[2] & 0x3F);
        return s + 3;
    }
    if ((c & 0xF8) == 0xF0 && s[1] && s[2] && s[3]) {
        *cp = ((uint32_t)(c & 0x07) << 18) | ((uint32_t)(s[1] & 0x3F) << 12) |
              ((uint32_t)(s[2] & 0x3F) << 6) | (uint32_t)(s[3] & 0x3F);
        return s + 4;
    }
    *cp = '?';
    return s + 1;
}

static void draw_glyph_color(uint32_t cp, float x, float y, u32 color) {
    const Glyph *g = find_glyph(cp);
    if (!g) g = find_glyph('?');
    if (!g) return;
    if (g->w == 0 || g->h == 0 || g->cp == ' ') return;
    C2D_Image img = g_font_img;
    Tex3DS_SubTexture st;
    st.width = g->w;
    st.height = g->h;
    float bw = img.subtex->right - img.subtex->left;
    float bh = img.subtex->bottom - img.subtex->top;
    st.left = img.subtex->left + bw * ((float)g->x / (float)g_atlas_w);
    st.right = img.subtex->left + bw * ((float)(g->x + g->w) / (float)g_atlas_w);
    st.top = img.subtex->top + bh * ((float)g->y / (float)g_atlas_h);
    st.bottom = img.subtex->top + bh * ((float)(g->y + g->h) / (float)g_atlas_h);
    img.subtex = &st;
    C2D_ImageTint tint;
    C2D_PlainImageTint(&tint, color, 1.0f);
    C2D_DrawImageAt(img, x + g->xoff, y + g->yoff, 0.0f, &tint, 1.0f, 1.0f);
}

static void draw_glyph(uint32_t cp, float x, float y) {
    draw_glyph_color(cp, x, y, C2D_Color32(255, 255, 255, 255));
}

static float text_width(const char *s) {
    float w = 0;
    uint32_t cp;
    while (*s) {
        s = utf8_decode(s, &cp);
        w += glyph_adv(cp);
    }
    return w;
}

static void draw_text_color(float x, float y, const char *s, u32 color) {
    uint32_t cp;
    float cx = x;
    while (*s) {
        s = utf8_decode(s, &cp);
        if (cp == '\n') {
            cx = x;
            y += LINE_H;
            continue;
        }
        draw_glyph_color(cp, cx, y, color);
        cx += glyph_adv(cp);
    }
}

static void draw_text(float x, float y, const char *s) {
    draw_text_color(x, y, s, C2D_Color32(255, 255, 255, 255));
}

static void draw_text_centered_color(float cx, float y, const char *s, u32 color) {
    float w = text_width(s);
    draw_text_color(cx - w * 0.5f, y, s, color);
}

static void draw_text_centered(float cx, float y, const char *s) {
    draw_text_centered_color(cx, y, s, C2D_Color32(255, 255, 255, 255));
}

// ---------------------------------------------------------------------------
// Шрифт и отрисовка интерфейса (оригинальный razor_k)
// ---------------------------------------------------------------------------
static const Glyph *ui_find_glyph(uint32_t cp) {
    if (!g_ui_font_ok) return find_glyph(cp);
    int lo = 0, hi = g_ui_glyph_count - 1;
    while (lo <= hi) {
        int mid = (lo + hi) / 2;
        if (g_ui_glyphs[mid].cp == cp) return &g_ui_glyphs[mid];
        if (g_ui_glyphs[mid].cp < cp) lo = mid + 1;
        else hi = mid - 1;
    }
    return NULL;
}

static int ui_glyph_adv(uint32_t cp) {
    const Glyph *g = ui_find_glyph(cp);
    return g ? g->adv : 8;
}

static void ui_draw_glyph_color(uint32_t cp, float x, float y, u32 color) {
    if (!g_ui_font_ok) {
        draw_glyph(cp, x, y);
        return;
    }
    const Glyph *g = ui_find_glyph(cp);
    if (!g) g = ui_find_glyph('?');
    if (!g) return;
    if (g->w == 0 || g->h == 0 || g->cp == ' ') return;
    C2D_Image img = g_ui_font_img;
    Tex3DS_SubTexture st;
    st.width = g->w;
    st.height = g->h;
    float bw = img.subtex->right - img.subtex->left;
    float bh = img.subtex->bottom - img.subtex->top;
    st.left = img.subtex->left + bw * ((float)g->x / (float)g_ui_atlas_w);
    st.right = img.subtex->left + bw * ((float)(g->x + g->w) / (float)g_ui_atlas_w);
    st.top = img.subtex->top + bh * ((float)g->y / (float)g_ui_atlas_h);
    st.bottom = img.subtex->top + bh * ((float)(g->y + g->h) / (float)g_ui_atlas_h);
    img.subtex = &st;
    C2D_ImageTint tint;
    C2D_PlainImageTint(&tint, color, 1.0f);
    C2D_DrawImageAt(img, x + g->xoff, y + g->yoff, 0.0f, &tint, 1.0f, 1.0f);
}

static float ui_text_width(const char *s) {
    float w = 0;
    uint32_t cp;
    while (*s) {
        s = utf8_decode(s, &cp);
        w += ui_glyph_adv(cp);
    }
    return w;
}

static void ui_draw_text_color(float x, float y, const char *s, u32 color) {
    uint32_t cp;
    float cx = x;
    while (*s) {
        s = utf8_decode(s, &cp);
        if (cp == '\n') {
            cx = x;
            y += UI_LINE_H;
            continue;
        }
        ui_draw_glyph_color(cp, cx, y, color);
        cx += ui_glyph_adv(cp);
    }
}

static void ui_draw_text_centered_color(float cx, float y, const char *s, u32 color) {
    float w = ui_text_width(s);
    ui_draw_text_color(cx - w * 0.5f, y, s, color);
}

static void ui_draw_text_centered(float cx, float y, const char *s) {
    ui_draw_text_centered_color(cx, y, s, C2D_Color32(255, 255, 255, 255));
}

static void draw_sheet_rect(C2D_SpriteSheet sheet, float x, float y, float w, float h) {
    if (!sheet || C2D_SpriteSheetCount(sheet) < 1) return;
    C2D_Image img = C2D_SpriteSheetGetImage(sheet, 0);
    float iw = (float)img.subtex->width;
    float ih = (float)img.subtex->height;
    if (iw <= 0 || ih <= 0) return;
    C2D_DrawImageAt(img, x, y, 0.0f, NULL, w / iw, h / ih);
}

static void draw_brush(float x, float y, float w, float h) {
    if (g_ui_plaska_sheet) {
        draw_sheet_rect(g_ui_plaska_sheet, x, y, w, h);
    } else {
        C2D_DrawRectSolid(x, y, 0.0f, w, h, C2D_Color32(225, 225, 225, 235));
    }
}

// ---------------------------------------------------------------------------
// Кадры
// ---------------------------------------------------------------------------
static void set_frame_plain(int id, int fade_ms, const char *fx, u64 now) {
    if (id < 0) return;
    if (id == g_cur_frame) {
        if (fx) {
            snprintf(g_prev_fx, sizeof(g_prev_fx), "%s", g_frame_fx);
            snprintf(g_frame_fx, sizeof(g_frame_fx), "%s", fx);
        }
        return;
    }
    char fx_copy[64];
    if (fx) {
        snprintf(fx_copy, sizeof(fx_copy), "%s", fx);
        snprintf(g_prev_fx, sizeof(g_prev_fx), "%s", g_frame_fx);
        snprintf(g_frame_fx, sizeof(g_frame_fx), "%s", fx_copy);
    }
    char rel[64];
    char path[256];
    C2D_SpriteSheet ns = NULL;
    // Сначала берём уже прочитанный фоновым потоком кадр.
    if (g_pf_ready) {
        int slot_idx = -1;
        LightLock_Lock(&g_pf_lock);
        for (int s = 0; s < PF_SLOTS; s++) {
            if (g_pf_slots[s].state == 2 && g_pf_slots[s].frame_id == id) {
                slot_idx = s;
                g_pf_slots[s].state = 3;
                break;
            }
        }
        LightLock_Unlock(&g_pf_lock);
        if (slot_idx >= 0) {
            mem_lock();
            ns = C2D_SpriteSheetLoadFromMem(g_pf_slots[slot_idx].buf,
                                            g_pf_slots[slot_idx].len);
            mem_unlock();
            LightLock_Lock(&g_pf_lock);
            g_pf_slots[slot_idx].state = 0;
            g_pf_slots[slot_idx].frame_id = -1;
            LightLock_Unlock(&g_pf_lock);
        }
    }
    if (!ns) {
        // Fallback: читаем t3x с SD кусками (не держим io_lock во время
        // распаковки/загрузки текстуры, чтобы не прерывать звук).
        if (!g_frame_tmp_buf) g_frame_tmp_buf = (unsigned char *)malloc(PF_TEX_TOTAL);
        if (g_frame_tmp_buf) {
            size_t len = 0;
            if (pf_load_into(id, g_frame_tmp_buf, &len)) {
                mem_lock();
                ns = C2D_SpriteSheetLoadFromMem(g_frame_tmp_buf, len);
                mem_unlock();
            }
        }
    }
    if (!ns) {
        // Крайний fallback — штатная загрузка из файла.
        snprintf(rel, sizeof(rel), "frames/%03d/f%04d.t3x", id / 100, id);
        resolve_asset_path(path, sizeof(path), rel);
        io_lock();
        mem_lock();
        ns = C2D_SpriteSheetLoad(path);
        if (!ns) {
            snprintf(rel, sizeof(rel), "frames/f%04d.t3x", id);
            resolve_asset_path(path, sizeof(path), rel);
            ns = C2D_SpriteSheetLoad(path);
        }
        mem_unlock();
        io_unlock();
    }
    if (!ns) return;
    if (g_prev_sheet) {
        free_sheet_safe(g_prev_sheet);
        g_prev_sheet = NULL;
    }
    g_prev_sheet = g_cur_sheet;
    g_cur_sheet = ns;
    g_cur_frame = id;
    g_fade_start = now;
    g_fade_ms = fade_ms;
    if (g_fade_ms <= 0 && g_prev_sheet) {
        free_sheet_safe(g_prev_sheet);
        g_prev_sheet = NULL;
    }
}

static void set_frame(int id, int fade_ms, const char *fx, const char *anim, u64 now) {
    set_frame_plain(id, fade_ms, fx, now);
    g_anim_count = 0;
    g_anim_start_id = -1;
    g_anim_delay_ms = 0;
    g_anim_loop = 0;
    if (anim && anim[0]) {
        int count = 0, delay = 0, loop = 0;
        if (sscanf(anim, "%d,%d,%d", &count, &delay, &loop) >= 2 &&
            count > 1 && delay > 0) {
            g_anim_start_id = id;
            g_anim_count = count;
            g_anim_delay_ms = delay;
            g_anim_loop = loop;
            g_anim_start_time = now;
        }
    }
}

static void animation_update(u64 now_vis, u64 now) {
    if (g_anim_count <= 1 || g_anim_delay_ms <= 0) return;
    if (now_vis < g_anim_start_time) return;
    u64 elapsed = now_vis - g_anim_start_time;
    long idx = (long)(elapsed / (u64)g_anim_delay_ms);
    if (g_anim_loop) {
        idx %= g_anim_count;
    } else if (idx >= g_anim_count) {
        idx = g_anim_count - 1;
    }
    int want = g_anim_start_id + (int)idx;
    if (want != g_cur_frame) set_frame_plain(want, 0, NULL, now);
    if (!g_anim_loop && elapsed >= (u64)g_anim_delay_ms * (u64)g_anim_count) {
        int last = g_anim_start_id + g_anim_count - 1;
        if (last != g_cur_frame) set_frame_plain(last, 0, NULL, now);
        g_anim_count = 0;
    }
}

static void free_frames(void) {
    if (g_cur_sheet) free_sheet_safe(g_cur_sheet);
    if (g_prev_sheet) free_sheet_safe(g_prev_sheet);
    g_cur_sheet = g_prev_sheet = NULL;
}

static void draw_frame_image(C2D_SpriteSheet sheet, float y) {
    if (!sheet || C2D_SpriteSheetCount(sheet) < 1) return;
    C2D_Image img = C2D_SpriteSheetGetImage(sheet, 0);
    C2D_DrawImageAt(img, 0, y, 0.0f, NULL, 1.0f, 1.0f);
}

static void draw_frame_image_alpha(C2D_SpriteSheet sheet, float y, float alpha) {
    if (!sheet || C2D_SpriteSheetCount(sheet) < 1 || alpha <= 0.001f) return;
    C2D_Image img = C2D_SpriteSheetGetImage(sheet, 0);
    C2D_ImageTint tint;
    C2D_AlphaImageTint(&tint, alpha);
    C2D_DrawImageAt(img, 0, y, 0.0f, &tint, 1.0f, 1.0f);
}

// ATL-подобные runtime-эффекты: тряска, панорама, медленный наезд камеры.
static void draw_frame_animated(C2D_SpriteSheet sheet, float y, u64 now, const char *fx) {
    if (!sheet || C2D_SpriteSheetCount(sheet) < 1) return;
    bool shake = fx && strstr(fx, "shake");
    bool pan = fx && strstr(fx, "pan");
    bool drift = fx && strstr(fx, "drift");
    bool bob = fx && strstr(fx, "bob");
    bool pulse = fx && strstr(fx, "pulse");
    bool spin = fx && strstr(fx, "spin");
    if (!shake && !pan && !drift && !bob && !pulse && !spin) {
        draw_frame_image(sheet, y);
        return;
    }
    float t = (float)(now % 1000000ULL) / 1000.0f;
    float sx = 1.0f, sy = 1.0f, dx = 0.0f, dy = 0.0f, angle = 0.0f;
    if (shake) {
        sx = sy = 1.035f;
        dx = sinf(t * 34.0f) * 1.6f;
        dy = cosf(t * 27.0f) * 1.2f;
    }
    if (pan) {
        sx = sy = 1.05f;
        dx += sinf(t * 0.75f) * 6.0f;
        dy += sinf(t * 0.43f) * 2.0f;
    }
    if (bob) {
        if (sx < 1.02f) sx = sy = 1.02f;
        dy += sinf(t * 3.2f) * 2.4f;
    }
    if (pulse) {
        float sc = 1.015f + 0.02f * (0.5f + 0.5f * sinf(t * 2.4f));
        if (sc > sx) sx = sy = sc;
    }
    if (drift) {
        float sc = 1.02f + 0.025f * (0.5f + 0.5f * sinf(t * 0.45f));
        if (sc > sx) sx = sy = sc;
    }
    if (spin) {
        if (sx < 1.06f) sx = sy = 1.06f;
        angle = sinf(t * 0.8f) * 0.03f;
    }
    C2D_Image img = C2D_SpriteSheetGetImage(sheet, 0);
    if (angle != 0.0f) {
        C2D_DrawImageAtRotated(img, (float)FRAME_W * 0.5f + dx,
                               y + (float)FRAME_H * 0.5f + dy,
                               0.0f, angle, NULL, sx, sy);
    } else {
        float px = -(float)FRAME_W * (sx - 1.0f) * 0.5f + dx;
        float py = y - (float)FRAME_H * (sy - 1.0f) * 0.5f + dy;
        C2D_DrawImageAt(img, px, py, 0.0f, NULL, sx, sy);
    }
}

static bool mini_in_zone(void) {
    float left = (float)g_mini_zone - (float)g_mini_width * 0.5f;
    float right = (float)g_mini_zone + (float)g_mini_width * 0.5f;
    return g_mini_pos >= left && g_mini_pos <= right;
}

// Отрисовка тематического экрана мини-игры поверх кадра.
static void draw_mini_top(u64 now) {
    const float fy = (float)FRAME_Y;
    double t = (double)(now % 1000000ULL) / 1000.0;
    if (g_mini_bg_sheet) {
        draw_sheet_rect(g_mini_bg_sheet, 0.0f, fy, (float)FRAME_W, (float)FRAME_H);
    } else {
        C2D_DrawRectSolid(0, fy, 0.0f, TOP_W, FRAME_H, C2D_Color32(8, 9, 13, 90));
    }
    bool in_zone = mini_in_zone();

    if (strcmp(g_mini_kind, "case") == 0) {
        // Папка с уликой прячется/дрожит, пока милиционер отвернулся.
        float bob = sinf((float)t * 4.0f) * 3.0f;
        if (g_mini_extra_sheet) {
            float fx = 165.0f;
            float fyy = fy + 82.0f + bob;
            draw_sheet_rect(g_mini_extra_sheet, fx, fyy, 78.0f, 78.0f);
        } else {
            C2D_DrawRectSolid(170, fy + 86 + bob, 0.0f, 64, 48,
                              C2D_Color32(190, 180, 150, 240));
            C2D_DrawRectSolid(170, fy + 86 + bob, 0.0f, 64, 8,
                              C2D_Color32(150, 140, 110, 255));
        }
        // индикатор внимания милиционера
        u32 guard_col = in_zone ? C2D_Color32(90, 210, 110, 230)
                               : C2D_Color32(225, 70, 70, 230);
        C2D_DrawRectSolid(8, fy + 8, 0.0f, 72, 16, C2D_Color32(8, 10, 14, 210));
        C2D_DrawRectSolid(8, fy + 8, 0.0f, 4, 16, guard_col);
        draw_text_centered_color(46.0f, fy + 11.0f,
                                  in_zone ? L("ТИХО", "QUIET") : L("ОПАСНО", "DANGER"), guard_col);
    } else if (strcmp(g_mini_kind, "shot") == 0) {
        // Летящие гуси и прицел.
        for (int i = 0; i < 3; i++) {
            if (i < g_mini_hits) continue;
            float gx = (float)fmod((t * (55.0 + i * 12.0) + i * 137.0), 470.0) - 35.0f;
            float gy = fy + 58.0f + i * 34.0f + sinf((float)t * 2.6f + i * 1.7f) * 7.0f;
            if (g_mini_extra_sheet) {
                draw_sheet_rect(g_mini_extra_sheet, gx, gy, 54.0f, 54.0f);
            } else {
                C2D_DrawRectSolid(gx, gy, 0.0f, 34, 18, C2D_Color32(235, 235, 235, 220));
            }
        }
        float cx = 28.0f + (float)g_mini_pos / 1000.0f * 344.0f;
        float cy = fy + 112.0f;
        u32 cc = in_zone ? C2D_Color32(255, 110, 90, 255) : C2D_Color32(245, 245, 245, 225);
        C2D_DrawRectSolid(cx - 12, cy - 1, 0.0f, 8, 2, cc);
        C2D_DrawRectSolid(cx + 4, cy - 1, 0.0f, 8, 2, cc);
        C2D_DrawRectSolid(cx - 1, cy - 12, 0.0f, 2, 8, cc);
        C2D_DrawRectSolid(cx - 1, cy + 4, 0.0f, 2, 8, cc);
        C2D_DrawRectSolid(cx - 3, cy - 3, 0.0f, 6, 6, cc);
        for (int i = 0; i < g_mini_lives_left; i++) {
            C2D_DrawRectSolid(10 + i * 12, fy + 10, 0.0f, 8, 8,
                              C2D_Color32(235, 200, 90, 240));
        }
    } else if (strcmp(g_mini_kind, "rhythm") == 0) {
        // Шесть струн и бегунок по грифу.
        for (int i = 0; i < 6; i++) {
            float sy = fy + 52.0f + i * 21.0f;
            u32 col = C2D_Color32(225, 225, 225, 105);
            if (in_zone && (g_mini_hits % 6) == i) col = C2D_Color32(255, 225, 150, 235);
            C2D_DrawRectSolid(44, sy, 0.0f, 312, 2, col);
        }
        float cx = 44.0f + (float)g_mini_pos / 1000.0f * 312.0f;
        int string_idx = g_mini_hits % 6;
        float ny = fy + 52.0f + string_idx * 21.0f;
        C2D_DrawRectSolid(cx - 5, ny - 5, 0.0f, 11, 11,
                          in_zone ? C2D_Color32(255, 210, 120, 255)
                                  : C2D_Color32(235, 235, 235, 215));
        C2D_DrawRectSolid(cx - 1, fy + 40.0f, 0.0f, 2, 140,
                          C2D_Color32(255, 255, 255, 150));
    } else if (strcmp(g_mini_kind, "stove") == 0) {
        // Зона готовности и ползунок температуры.
        const float bx = 64.0f, by = fy + 186.0f, bw = 272.0f, bh = 16.0f;
        C2D_DrawRectSolid(bx, by, 0.0f, bw, bh, C2D_Color32(10, 12, 16, 205));
        float zl = (float)g_mini_zone - (float)g_mini_width * 0.5f;
        float zr = (float)g_mini_zone + (float)g_mini_width * 0.5f;
        if (zl < 0) zl = 0;
        if (zr > 1000) zr = 1000;
        C2D_DrawRectSolid(bx + bw * zl / 1000.0f, by + 2, 0.0f,
                          bw * (zr - zl) / 1000.0f, bh - 4,
                          C2D_Color32(220, 220, 220, 220));
        float mx = bx + bw * g_mini_pos / 1000.0f;
        C2D_DrawRectSolid(mx - 2, by - 4, 0.0f, 4, bh + 8,
                          C2D_Color32(255, 245, 220, 255));
        for (int i = 0; i < g_mini_lives_left; i++) {
            C2D_DrawRectSolid(10 + i * 14, fy + 10, 0.0f, 10, 10,
                              C2D_Color32(220, 70, 70, 235));
        }
    } else if (strcmp(g_mini_kind, "save") == 0) {
        // Полоса борьбы и подсказка об опасности.
        const float bx = 46.0f, by = fy + 194.0f, bw = 308.0f, bh = 12.0f;
        C2D_DrawRectSolid(bx, by, 0.0f, bw, bh, C2D_Color32(10, 12, 16, 210));
        float zl = (float)g_mini_zone - (float)g_mini_width * 0.5f;
        float zr = (float)g_mini_zone + (float)g_mini_width * 0.5f;
        if (zl < 0) zl = 0;
        if (zr > 1000) zr = 1000;
        C2D_DrawRectSolid(bx + bw * zl / 1000.0f, by + 2, 0.0f,
                          bw * (zr - zl) / 1000.0f, bh - 4,
                          C2D_Color32(225, 225, 225, 205));
        float mx = bx + bw * g_mini_pos / 1000.0f;
        C2D_DrawRectSolid(mx - 2, by - 4, 0.0f, 4, bh + 8,
                          C2D_Color32(255, 240, 225, 255));
        if (!in_zone) {
            u8 a = (u8)(35 + 20 * (0.5 + 0.5 * sinf((float)t * 8.0f)));
            C2D_DrawRectSolid(0, fy, 0.0f, TOP_W, FRAME_H, C2D_Color32(180, 20, 20, a));
        }
    } else {
        // Фото/пазл: видоискатель.
        float mx = 60.0f + (float)g_mini_pos / 1000.0f * 280.0f;
        float my = fy + 112.0f;
        u32 vc = in_zone ? C2D_Color32(255, 255, 255, 235) : C2D_Color32(200, 200, 200, 185);
        const int l = 22;
        C2D_DrawRectSolid(30, fy + 28, 0.0f, l, 2, vc);
        C2D_DrawRectSolid(30, fy + 28, 0.0f, 2, l, vc);
        C2D_DrawRectSolid(370 - l, fy + 28, 0.0f, l, 2, vc);
        C2D_DrawRectSolid(368, fy + 28, 0.0f, 2, l, vc);
        C2D_DrawRectSolid(30, fy + 197, 0.0f, l, 2, vc);
        C2D_DrawRectSolid(30, fy + 175, 0.0f, 2, l, vc);
        C2D_DrawRectSolid(370 - l, fy + 197, 0.0f, l, 2, vc);
        C2D_DrawRectSolid(368, fy + 175, 0.0f, 2, l, vc);
        C2D_DrawRectSolid(mx - 14, my - 1, 0.0f, 28, 2, vc);
        C2D_DrawRectSolid(mx - 1, my - 14, 0.0f, 2, 28, vc);
    }

    if (now < g_mini_flash_until) {
        u8 a = g_mini_flash_ok ? 70 : 100;
        u32 fc = g_mini_flash_ok ? C2D_Color32(255, 255, 255, a)
                                 : C2D_Color32(255, 70, 70, a);
        C2D_DrawRectSolid(0, fy, 0.0f, TOP_W, FRAME_H, fc);
    }
}

// ---------------------------------------------------------------------------
// Текст
// ---------------------------------------------------------------------------
static void wrap_text(const char *utf8) {
    g_text_total_chars = 0;
    while (*utf8 && g_text_total_chars < MAX_TEXT_CP) {
        uint32_t cp;
        utf8 = utf8_decode(utf8, &cp);
        g_text_cp[g_text_total_chars++] = cp;
    }
    const float maxw = 366.0f;
    g_line_count = 0;
    int start = 0;
    while (start < g_text_total_chars && g_line_count < MAX_LINES) {
        float width = 0;
        int i = start;
        int last_space = -1;
        while (i < g_text_total_chars && g_text_cp[i] != '\n') {
            int adv = glyph_adv(g_text_cp[i]);
            if (width + adv > maxw && i > start) break;
            if (g_text_cp[i] == ' ') last_space = i;
            width += adv;
            i++;
        }
        int end = i;
        int next = i;
        if (i < g_text_total_chars && g_text_cp[i] == '\n') {
            next = i + 1;
        } else if (end < g_text_total_chars && last_space > start) {
            end = last_space;
            next = last_space + 1;
        }
        g_line_start[g_line_count] = start;
        g_line_len[g_line_count] = end - start;
        g_line_count++;
        start = next;
    }
    int total = 0;
    for (int l = 0; l < g_line_count; l++) total += g_line_len[l];
    g_text_total_chars = total;
}

static void history_reset(void) {
    g_history_head = 0;
    g_history_count = 0;
}

static void history_push(int event_idx) {
    if (g_history_restore) return;
    int top = (g_history_head - 1 + HISTORY_SLOTS) % HISTORY_SLOTS;
    if (g_history_count > 0 && g_history[top].event_idx == event_idx) return;
    HistorySnap *snap = &g_history[g_history_head];
    snap->event_idx = event_idx;
    snap->frame_id = g_cur_frame;
    snprintf(snap->fx, sizeof(snap->fx), "%s", g_frame_fx);
    int sc = g_scene_flag_count;
    if (sc > HISTORY_MAX_FLAGS) sc = HISTORY_MAX_FLAGS;
    snap->scene_count = sc;
    for (int i = 0; i < sc; i++) memcpy(snap->scene_flags[i], g_scene_flags[i], FLAG_LEN);
    int gc = g_global_flag_count;
    if (gc > HISTORY_MAX_FLAGS) gc = HISTORY_MAX_FLAGS;
    snap->global_count = gc;
    for (int i = 0; i < gc; i++) memcpy(snap->global_flags[i], g_global_flags[i], FLAG_LEN);
    g_history_head = (g_history_head + 1) % HISTORY_SLOTS;
    if (g_history_count < HISTORY_SLOTS) g_history_count++;
}

static void start_text_event(const Event *ev) {
    snprintf(g_speaker, sizeof(g_speaker), "%s", ev->fields[0]);
    wrap_text(ev->fields[1]);
    g_revealed = 0;
    g_text_start = osGetTime();
    g_mode = MODE_TEXT;
    history_push(g_block_idx);
}

static void draw_wrapped_text(int revealed) {
    float x = 16.0f;
    float y = 168.0f;
    int rem = revealed;
    for (int l = 0; l < g_line_count; l++) {
        int len = g_line_len[l];
        int take = rem < len ? rem : len;
        float cx = x;
        for (int k = 0; k < take; k++) {
            uint32_t cp = g_text_cp[g_line_start[l] + k];
            draw_glyph(cp, cx, y + l * LINE_H);
            cx += glyph_adv(cp);
        }
        rem -= take;
        if (rem <= 0) break;
    }
}

// ---------------------------------------------------------------------------
// Логика событий
// ---------------------------------------------------------------------------
static bool is_scene_vault(const char *vault) {
    return strcmp(vault, "scene") == 0;
}

static bool flag_has(bool scene, const char *name) {
    char (*arr)[FLAG_LEN] = scene ? g_scene_flags : g_global_flags;
    int count = scene ? g_scene_flag_count : g_global_flag_count;
    for (int i = 0; i < count; i++) {
        if (strcmp(arr[i], name) == 0) return true;
    }
    return false;
}

static void flag_add(bool scene, const char *name) {
    if (!name[0] || flag_has(scene, name)) return;
    if (scene) {
        if (g_scene_flag_count >= MAX_FLAGS) return;
        snprintf(g_scene_flags[g_scene_flag_count++], FLAG_LEN, "%s", name);
    } else {
        if (g_global_flag_count >= MAX_FLAGS) return;
        snprintf(g_global_flags[g_global_flag_count++], FLAG_LEN, "%s", name);
    }
}

static void flag_drop(bool scene, const char *name) {
    char (*arr)[FLAG_LEN] = scene ? g_scene_flags : g_global_flags;
    int *count = scene ? &g_scene_flag_count : &g_global_flag_count;
    for (int i = 0; i < *count; i++) {
        if (strcmp(arr[i], name) == 0) {
            if (i + 1 < *count) memmove(arr[i], arr[i + 1], (size_t)(*count - i - 1) * FLAG_LEN);
            (*count)--;
            return;
        }
    }
}

static void flags_reset(bool scene) {
    if (scene) g_scene_flag_count = 0;
    else g_global_flag_count = 0;
}

static void cond_push(bool v) {
    if (g_cond_top < (int)(sizeof(g_cond_stack) / sizeof(g_cond_stack[0]))) {
        g_cond_stack[g_cond_top++] = v;
    }
}

static bool cond_pop(void) {
    if (g_cond_top <= 0) return false;
    return g_cond_stack[--g_cond_top];
}

static bool option_condition(const char *cond) {
    if (!cond || !cond[0] || strcmp(cond, "-") == 0) return true;
    if (cond[0] == '@') {
        // Постфиксная запись условий меню: @g:flag;!;s:other;&
        bool stack[32];
        int sp = 0;
        const char *p = cond + 1;
        while (*p) {
            char tok[256];
            int n = 0;
            while (*p && *p != ';' && *p < '\x80' && n < (int)sizeof(tok) - 1) {
                tok[n++] = *p++;
            }
            // Флаги могут содержать кириллицу/пробелы — копируем до ';' побайтно.
            while (*p && *p != ';' && n < (int)sizeof(tok) - 1) {
                tok[n++] = *p++;
            }
            tok[n] = 0;
            if (*p == ';') p++;
            if (!tok[0]) continue;
            if (strcmp(tok, "!") == 0) {
                bool v = sp > 0 ? stack[--sp] : false;
                if (sp < 32) stack[sp++] = !v;
            } else if (strcmp(tok, "&") == 0) {
                bool b = sp > 0 ? stack[--sp] : false;
                bool a = sp > 0 ? stack[--sp] : false;
                if (sp < 32) stack[sp++] = a && b;
            } else if (strcmp(tok, "|") == 0) {
                bool b = sp > 0 ? stack[--sp] : false;
                bool a = sp > 0 ? stack[--sp] : false;
                if (sp < 32) stack[sp++] = a || b;
            } else if (strcmp(tok, "t") == 0) {
                if (sp < 32) stack[sp++] = true;
            } else if (strcmp(tok, "f") == 0) {
                if (sp < 32) stack[sp++] = false;
            } else if (tok[0] == 'g' && tok[1] == ':') {
                if (sp < 32) stack[sp++] = flag_has(false, tok + 2);
            } else if (tok[0] == 's' && tok[1] == ':') {
                if (sp < 32) stack[sp++] = flag_has(true, tok + 2);
            } else if (tok[0] == 'G' && tok[1] == ':') {
                if (sp < 32) stack[sp++] = flag_has(false, tok + 2);
            } else if (tok[0] == 'S' && tok[1] == ':') {
                if (sp < 32) stack[sp++] = flag_has(true, tok + 2);
            } else {
                if (sp < 32) stack[sp++] = false;
            }
        }
        return sp > 0 ? stack[sp - 1] : false;
    }
    if ((cond[0] != '+' && cond[0] != '-') || (cond[1] != 's' && cond[1] != 'g')) return true;
    const char *flag = cond[2] == ':' ? cond + 3 : cond + 2;
    bool has = flag_has(cond[1] == 's', flag);
    return cond[0] == '-' ? !has : has;
}

static bool is_loop_channel(const char *ch) {
    return strcmp(ch, "music") == 0 || strcmp(ch, "music2") == 0 ||
           strcmp(ch, "fon") == 0 || strncmp(ch, "ambient", 7) == 0;
}

static int tracked_channel_index(const char *name) {
    for (int i = 0; i < TRACKED_CHANNELS; i++) {
        if (strcmp(kTrackedChannels[i], name) == 0) return i;
    }
    return -1;
}

static void handle_audio_event(const Event *ev) {
    if (!g_ndsp_ok) return;
    const char *chan = ev->fields[0];
    const char *act = ev->fields[1];
    const char *path = ev->fields[2];
    int ti = tracked_channel_index(chan);
    if (strcmp(act, "play") == 0) {
        int loop = is_loop_channel(chan);
        if (ev->fields[3][0] == '1') loop = 1;
        else if (ev->fields[3][0] == '0') loop = 0;
        if (ti >= 0) {
            snprintf(g_chan_path[ti], sizeof(g_chan_path[ti]), "%s", path);
            g_chan_loop[ti] = loop ? 1 : 0;
        }
        audio_play(chan, path, loop);
    } else if (strcmp(act, "stop") == 0) {
        if (ti >= 0) {
            g_chan_path[ti][0] = 0;
            g_chan_loop[ti] = 0;
        }
        audio_stop(chan);
    } else if (strcmp(act, "queue") == 0) {
        audio_queue(chan, path);
    }
}

static void play_ui_sfx(const char *rel);

static void mini_free_assets(void) {
    if (g_mini_bg_sheet) free_sheet_safe(g_mini_bg_sheet);
    if (g_mini_extra_sheet) free_sheet_safe(g_mini_extra_sheet);
    g_mini_bg_sheet = NULL;
    g_mini_extra_sheet = NULL;
}

static void mini_load_assets(const char *kind) {
    mini_free_assets();
    const char *bg = NULL, *extra = NULL;
    if (strcmp(kind, "case") == 0) {
        bg = "ui/mini_case.t3x";
        extra = "ui/mini_case_fold.t3x";
    } else if (strcmp(kind, "shot") == 0) {
        bg = "ui/mini_goose.t3x";
        extra = "ui/mini_goose_spr.t3x";
    } else if (strcmp(kind, "rhythm") == 0) {
        bg = "ui/mini_guitar.t3x";
    } else if (strcmp(kind, "stove") == 0) {
        bg = "ui/mini_stove.t3x";
    } else if (strcmp(kind, "save") == 0) {
        bg = "ui/mini_save.t3x";
    }
    if (bg) g_mini_bg_sheet = load_ui_sheet(bg);
    if (extra) g_mini_extra_sheet = load_ui_sheet(extra);
}

static void mini_pick_zone(void) {
    int margin = g_mini_width / 2 + 30;
    int span = 1000 - 2 * margin;
    if (span < 1) {
        g_mini_zone = 500;
        return;
    }
    uint32_t h = (uint32_t)(g_mini_hits * 7919u + 12345u);
    g_mini_zone = margin + (int)(h % (uint32_t)span);
}

static void start_mini(const Event *ev, u64 now) {
    snprintf(g_mini_kind, sizeof(g_mini_kind), "%s", ev->fields[0][0] ? ev->fields[0] : "timing");
    mini_load_assets(g_mini_kind);
    snprintf(g_mini_title, sizeof(g_mini_title), "%s", ev->fields[1]);
    snprintf(g_mini_hint, sizeof(g_mini_hint), "%s", ev->fields[2]);
    int rounds = 1, speed = 500, width = 180, lives = 1;
    int succ = -1, fail = -1, abort = -1;
    sscanf(ev->fields[3], "%d,%d,%d,%d,%d,%d,%d",
           &rounds, &speed, &width, &lives, &succ, &fail, &abort);
    if (rounds < 1) rounds = 1;
    if (lives < 1) lives = 1;
    if (width < 40) width = 40;
    if (width > 800) width = 800;
    if (speed < 100) speed = 100;
    g_mini_rounds = rounds;
    g_mini_hits = 0;
    g_mini_lives = lives;
    g_mini_lives_left = lives;
    g_mini_speed = speed;
    g_mini_width = width;
    g_mini_success = succ;
    g_mini_fail = fail;
    g_mini_abort = abort;
    g_mini_pos = 0.0f;
    g_mini_dir = 1;
    g_mini_last = now;
    g_mini_flash_until = 0;
    g_mini_flash_ok = false;
    mini_pick_zone();
    g_skip_toggle = false;
    g_skip_held = false;
    g_mode = MODE_MINI;
}

static void start_phone(const Event *ev) {
    g_phone_wrong = atoi(ev->fields[0]);
    g_phone_number[0] = 0;
    g_phone_sel = 0;
    g_phone_map_count = 0;
    while (g_event_idx < g_event_count && g_events[g_event_idx].type == EV_PHONE_NUM) {
        if (g_phone_map_count < PHONE_MAP_MAX) {
            snprintf(g_phone_keys[g_phone_map_count], sizeof(g_phone_keys[0]),
                     "%s", g_events[g_event_idx].fields[0]);
            g_phone_targets[g_phone_map_count] = atoi(g_events[g_event_idx].fields[1]);
            g_phone_map_count++;
        }
        g_event_idx++;
    }
    g_skip_toggle = false;
    g_skip_held = false;
    g_mode = MODE_PHONE;
}

static void process_until_block(u64 now) {
    g_mode = MODE_NONE;
    g_cond_top = 0;
    while (g_event_idx < g_event_count) {
        int this_idx = g_event_idx;
        Event *ev = &g_events[g_event_idx++];
        switch (ev->type) {
            case EV_FRAME:
                set_frame(ev->frame_id, ev->fade_ms, ev->fields[0], ev->fields[1], now);
                break;
            case EV_AUDIO:
                handle_audio_event(ev);
                break;
            case EV_MINI:
                g_block_idx = this_idx;
                start_mini(ev, now);
                return;
            case EV_PHONE:
                g_block_idx = this_idx;
                start_phone(ev);
                return;
            case EV_PHONE_NUM:
                break;
            case EV_PAUSE:
                g_block_idx = this_idx;
                g_pause_start = now;
                g_pause_dur = ev->pause_ms;
                g_mode = MODE_PAUSE;
                return;
            case EV_TEXT:
                g_block_idx = this_idx;
                start_text_event(ev);
                return;
            case EV_CHOICE:
            case EV_WAIT:
                g_block_idx = this_idx;
                snprintf(g_choice_caption, sizeof(g_choice_caption), "%s", ev->fields[0]);
                g_mode = MODE_CHOICE;
                return;
            case EV_MENU:
                g_block_idx = this_idx;
                snprintf(g_menu_title, sizeof(g_menu_title), "%s", ev->fields[0]);
                g_menu_count = 0;
                g_menu_sel = 0;
                for (int j = g_event_idx; j < g_event_count && g_events[j].type == EV_OPT; j++) {
                    const Event *opt = &g_events[j];
                    if (!option_condition(opt->fields[1])) continue;
                    if (g_menu_count >= MAX_MENU_OPTIONS) break;
                    snprintf(g_menu_opts[g_menu_count].caption,
                             sizeof(g_menu_opts[g_menu_count].caption), "%s", opt->fields[0]);
                    g_menu_opts[g_menu_count].target = opt->frame_id;
                    g_menu_count++;
                }
                if (g_menu_count <= 0) {
                    g_block_idx = this_idx;
                    g_mode = MODE_END;
                    return;
                }
                g_mode = MODE_MENU;
                return;
            case EV_OPT:
                break;
            case EV_GOTO:
                g_event_idx = ev->frame_id;
                break;
            case EV_CALL:
                if (g_call_depth < MAX_CALL_DEPTH) g_call_stack[g_call_depth++] = g_event_idx;
                g_event_idx = ev->frame_id;
                break;
            case EV_RET:
                if (g_call_depth > 0) {
                    g_event_idx = g_call_stack[--g_call_depth];
                } else if (g_event_count > 0 && g_events[g_event_count - 1].type == EV_END) {
                    g_event_idx = g_event_count - 1;
                } else {
                    g_event_idx = g_event_count;
                    snprintf(g_end_heading, sizeof(g_end_heading), "%s", L("Конец истории", "End of Story"));
                    snprintf(g_end_sub, sizeof(g_end_sub), "%s", L("Спасибо за игру!", "Thanks for playing!"));
                }
                break;
            case EV_JFALSE:
                if (!cond_pop()) g_event_idx = ev->frame_id;
                break;
            case EV_CHK_HAS: {
                bool scene = is_scene_vault(ev->fields[0]);
                cond_push(flag_has(scene, ev->fields[1]));
                break;
            }
            case EV_CHK_SEEN: {
                bool scene = is_scene_vault(ev->fields[0]);
                bool seen = flag_has(scene, ev->fields[1]);
                flag_add(scene, ev->fields[1]);
                cond_push(seen);
                break;
            }
            case EV_CHK_NOT:
                cond_push(!cond_pop());
                break;
            case EV_CHK_AND: {
                bool b = cond_pop();
                bool a = cond_pop();
                cond_push(a && b);
                break;
            }
            case EV_CHK_OR: {
                bool b = cond_pop();
                bool a = cond_pop();
                cond_push(a || b);
                break;
            }
            case EV_SET:
                flag_add(is_scene_vault(ev->fields[0]), ev->fields[1]);
                break;
            case EV_DROP:
                flag_drop(is_scene_vault(ev->fields[0]), ev->fields[1]);
                break;
            case EV_RESET:
                flags_reset(is_scene_vault(ev->fields[0]));
                break;
            case EV_END:
                g_block_idx = this_idx;
                snprintf(g_end_heading, sizeof(g_end_heading), "%s",
                         ev->fields[0][0] ? ev->fields[0] : L("Конец", "End"));
                snprintf(g_end_sub, sizeof(g_end_sub), "%s", ev->fields[1]);
                g_mode = MODE_END;
                return;
        }
    }
    g_block_idx = g_event_count;
    g_mode = MODE_END;
}

static bool back_available(void) {
    if (g_in_main_menu || g_sys_open) return false;
    if (g_mode == MODE_TEXT) return g_history_count >= 2;
    if (g_mode == MODE_PAUSE || g_mode == MODE_CHOICE) return g_history_count >= 1;
    return false;
}

static bool back_button_at(int px, int py) {
    return px >= BACK_BTN_X && px < BACK_BTN_X + BACK_BTN_W &&
           py >= BACK_BTN_Y && py < BACK_BTN_Y + BACK_BTN_H;
}

static void restore_history_snap(const HistorySnap *snap, u64 now) {
    g_history_restore = true;
    g_cond_top = 0;
    g_scene_flag_count = snap->scene_count;
    for (int i = 0; i < snap->scene_count; i++) {
        memcpy(g_scene_flags[i], snap->scene_flags[i], FLAG_LEN);
    }
    g_global_flag_count = snap->global_count;
    for (int i = 0; i < snap->global_count; i++) {
        memcpy(g_global_flags[i], snap->global_flags[i], FLAG_LEN);
    }
    if (snap->frame_id >= 0) {
        set_frame(snap->frame_id, 0, snap->fx, NULL, now);
    }
    if (g_ndsp_ok) audio_stop("voice");
    g_skip_toggle = false;
    g_skip_held = false;
    g_event_idx = snap->event_idx;
    g_mode = MODE_NONE;
    process_until_block(now);
    g_history_restore = false;
}

static bool history_back(u64 now) {
    if (!back_available()) return false;
    int idx;
    if (g_mode == MODE_TEXT) {
        if (g_history_count < 2) return false;
        // убираем текущую реплику, возвращаемся на предыдущую
        g_history_head = (g_history_head - 1 + HISTORY_SLOTS) % HISTORY_SLOTS;
        g_history_count--;
        idx = (g_history_head - 1 + HISTORY_SLOTS) % HISTORY_SLOTS;
    } else {
        if (g_history_count < 1) return false;
        idx = (g_history_head - 1 + HISTORY_SLOTS) % HISTORY_SLOTS;
    }
    restore_history_snap(&g_history[idx], now);
    return true;
}

static void mini_update(u64 now) {
    if (g_mode != MODE_MINI) return;
    if (g_mini_last == 0) {
        g_mini_last = now;
        return;
    }
    u64 dt_ms = now >= g_mini_last ? now - g_mini_last : 0;
    g_mini_last = now;
    if (dt_ms > 100) dt_ms = 100;
    float dt = (float)dt_ms / 1000.0f;
    g_mini_pos += (float)g_mini_dir * (float)g_mini_speed * dt;
    if (g_mini_pos >= 1000.0f) {
        g_mini_pos = 1000.0f;
        g_mini_dir = -1;
    } else if (g_mini_pos <= 0.0f) {
        g_mini_pos = 0.0f;
        g_mini_dir = 1;
    }
}

static void mini_jump(int target, u64 now) {
    mini_free_assets();
    g_mode = MODE_NONE;
    if (target >= 0 && target < g_event_count) {
        g_event_idx = target;
        process_until_block(now);
    } else if (g_event_idx < g_event_count) {
        process_until_block(now);
    } else {
        g_mode = MODE_END;
    }
}

static void handle_mini_input(u32 kDown, bool confirm, u64 now) {
    if (g_mode != MODE_MINI) return;
    if (kDown & KEY_B) {
        if (g_mini_abort >= 0) {
            mini_jump(g_mini_abort, now);
        }
        return;
    }
    if (!confirm) return;
    float left = (float)g_mini_zone - (float)g_mini_width * 0.5f;
    float right = (float)g_mini_zone + (float)g_mini_width * 0.5f;
    if (g_mini_pos >= left && g_mini_pos <= right) {
        g_mini_hits++;
        g_mini_flash_until = now + 140;
        g_mini_flash_ok = true;
        play_ui_sfx("sounds/menu/menu-button-click-1.ogg");
        if (g_mini_hits >= g_mini_rounds) {
            mini_jump(g_mini_success, now);
            return;
        }
        mini_pick_zone();
        g_mini_dir = -g_mini_dir;
    } else {
        g_mini_lives_left--;
        g_mini_flash_until = now + 180;
        g_mini_flash_ok = false;
        if (g_mini_lives_left <= 0) {
            mini_jump(g_mini_fail, now);
            return;
        }
    }
}

static void phone_jump(int target, u64 now) {
    g_mode = MODE_NONE;
    if (target >= 0 && target < g_event_count) {
        g_event_idx = target;
        process_until_block(now);
    }
}

static bool phone_check_done(u64 now) {
    for (int i = 0; i < g_phone_map_count; i++) {
        if (strcmp(g_phone_keys[i], g_phone_number) == 0) {
            phone_jump(g_phone_targets[i], now);
            return true;
        }
    }
    int len = (int)strlen(g_phone_number);
    if (len == 5 && strcmp(g_phone_number, "10050") == 0) return false;
    if (len >= 5) {
        phone_jump(g_phone_wrong, now);
        return true;
    }
    return false;
}

static void phone_add_digit(int digit, u64 now) {
    int len = (int)strlen(g_phone_number);
    if (len < 10) {
        g_phone_number[len] = (char)('0' + digit);
        g_phone_number[len + 1] = 0;
    }
    play_ui_sfx("sounds/menu/menu-button-click-1.ogg");
    phone_check_done(now);
}

static void phone_clear(void) {
    g_phone_number[0] = 0;
}

static void handle_phone_input(u32 kDown, u64 now) {
    if (g_mode != MODE_PHONE) return;
    if (kDown & KEY_B) {
        int len = (int)strlen(g_phone_number);
        if (len > 0) g_phone_number[len - 1] = 0;
        return;
    }
    bool moved = false;
    if (kDown & KEY_RIGHT) {
        if (g_phone_sel == 9) g_phone_sel = 10;
        else if (g_phone_sel == 10) g_phone_sel = 9;
        else if (g_phone_sel < 9) g_phone_sel = (g_phone_sel / 3) * 3 + (g_phone_sel % 3 + 1) % 3;
        moved = true;
    } else if (kDown & KEY_LEFT) {
        if (g_phone_sel == 9) g_phone_sel = 10;
        else if (g_phone_sel == 10) g_phone_sel = 9;
        else if (g_phone_sel < 9) g_phone_sel = (g_phone_sel / 3) * 3 + (g_phone_sel % 3 + 2) % 3;
        moved = true;
    } else if (kDown & KEY_DOWN) {
        if (g_phone_sel < 9) {
            int r = g_phone_sel / 3, c = g_phone_sel % 3;
            g_phone_sel = (r < 2) ? (r + 1) * 3 + c : (c == 0 ? 9 : 10);
        }
        moved = true;
    } else if (kDown & KEY_UP) {
        if (g_phone_sel == 9) g_phone_sel = 6;
        else if (g_phone_sel == 10) g_phone_sel = 7;
        else if (g_phone_sel >= 3) g_phone_sel -= 3;
        moved = true;
    }
    if (moved) play_ui_sfx("sounds/menu/menu-button-select-3.ogg");

    bool activate = (kDown & KEY_A) != 0;
    if (kDown & KEY_TOUCH) {
        touchPosition touch;
        hidTouchRead(&touch);
        int tx = (int)touch.px, ty = (int)touch.py;
        const int gx = 18, gy = 76, cw = 92, ch = 30, gap = 4;
        int col = -1, row = -1;
        if (ty >= gy && tx >= gx) {
            row = (ty - gy) / (ch + gap);
            col = (tx - gx) / (cw + gap);
        }
        if (row >= 0 && row < 4 && col >= 0 && col < 3) {
            int cell_y = gy + row * (ch + gap);
            if (ty >= cell_y && ty < cell_y + ch) {
                if (row < 3) {
                    g_phone_sel = row * 3 + col;
                    activate = true;
                } else if (col == 0) {
                    g_phone_sel = 9;
                    activate = true;
                } else {
                    g_phone_sel = 10;
                    activate = true;
                }
            }
        }
    }
    if (!activate) return;
    if (g_phone_sel >= 0 && g_phone_sel <= 8) {
        phone_add_digit(g_phone_sel + 1, now);
    } else if (g_phone_sel == 9) {
        phone_add_digit(0, now);
    } else {
        phone_clear();
        play_ui_sfx("sounds/menu/menu-button-click-1.ogg");
    }
}

static void menu_activate(u64 now) {
    if (g_mode != MODE_MENU || g_menu_count <= 0) return;
    int sel = g_menu_sel;
    if (sel < 0) sel = 0;
    if (sel >= g_menu_count) sel = g_menu_count - 1;
    g_event_idx = g_menu_opts[sel].target;
    process_until_block(now);
}

// ---------------------------------------------------------------------------
// Сохранение / загрузка
// ---------------------------------------------------------------------------
static void copy_str(char *dst, size_t dst_size, const char *src) {
    if (dst_size == 0) return;
    size_t i = 0;
    while (i + 1 < dst_size && src[i]) {
        dst[i] = src[i];
        i++;
    }
    dst[i] = 0;
}

static bool save_game_path(const char *path) {
    io_lock();
    FILE *f = fopen(path, "wb");
    if (!f) { io_unlock(); return false; }
    fprintf(f, "TB3S1\n");
    fprintf(f, "block %d\n", g_block_idx);
    fprintf(f, "frame %d\n", g_cur_frame);
    fprintf(f, "fx %s\n", g_frame_fx[0] ? g_frame_fx : "-");
    for (int i = 0; i < g_scene_flag_count; i++) {
        fprintf(f, "scene %s\n", g_scene_flags[i]);
    }
    for (int i = 0; i < g_global_flag_count; i++) {
        fprintf(f, "global %s\n", g_global_flags[i]);
    }
    for (int i = 0; i < TRACKED_CHANNELS; i++) {
        if (g_chan_path[i][0] && g_chan_loop[i]) {
            fprintf(f, "audio %s %s\n", kTrackedChannels[i], g_chan_path[i]);
        }
    }
    for (int i = 0; i < g_call_depth; i++) {
        fprintf(f, "call %d\n", g_call_stack[i]);
    }
    bool ok = ferror(f) == 0;
    if (fclose(f) != 0) ok = false;
    io_unlock();
    return ok;
}

static bool load_game_path(const char *path, u64 now) {
    io_lock();
    FILE *f = fopen(path, "rb");
    if (!f) { io_unlock(); return false; }
    char line[1024];
    if (!fgets(line, sizeof(line), f) || strncmp(line, "TB3S1", 5) != 0) {
        fclose(f);
        io_unlock();
        return false;
    }
    int block = -1, fid = -1;
    char fx[64] = "";
    static char ns_flags[MAX_FLAGS][FLAG_LEN];
    static char ng_flags[MAX_FLAGS][FLAG_LEN];
    int ns = 0, ng = 0;
    static char na_path[TRACKED_CHANNELS][512];
    memset(na_path, 0, sizeof(na_path));
    int ncall[MAX_CALL_DEPTH];
    int ncall_n = 0;
    while (fgets(line, sizeof(line), f)) {
        size_t n = strlen(line);
        while (n > 0 && (line[n - 1] == '\n' || line[n - 1] == '\r')) line[--n] = 0;
        if (strncmp(line, "block ", 6) == 0) {
            block = atoi(line + 6);
        } else if (strncmp(line, "frame ", 6) == 0) {
            fid = atoi(line + 6);
        } else if (strncmp(line, "fx ", 3) == 0) {
            copy_str(fx, sizeof(fx), strcmp(line + 3, "-") == 0 ? "" : line + 3);
        } else if (strncmp(line, "scene ", 6) == 0) {
            if (ns < MAX_FLAGS && line[6]) copy_str(ns_flags[ns++], FLAG_LEN, line + 6);
        } else if (strncmp(line, "global ", 7) == 0) {
            if (ng < MAX_FLAGS && line[7]) copy_str(ng_flags[ng++], FLAG_LEN, line + 7);
        } else if (strncmp(line, "audio ", 6) == 0) {
            char tmp[640];
            copy_str(tmp, sizeof(tmp), line + 6);
            char *sp = strchr(tmp, ' ');
            if (sp) {
                *sp = 0;
                int ci = tracked_channel_index(tmp);
                if (ci >= 0) copy_str(na_path[ci], sizeof(na_path[ci]), sp + 1);
            }
        } else if (strncmp(line, "call ", 5) == 0) {
            if (ncall_n < MAX_CALL_DEPTH) ncall[ncall_n++] = atoi(line + 5);
        }
    }
    fclose(f);
    io_unlock();
    if (block < 0 || block >= g_event_count) return false;

    g_scene_flag_count = ns;
    for (int i = 0; i < ns; i++) copy_str(g_scene_flags[i], FLAG_LEN, ns_flags[i]);
    g_global_flag_count = ng;
    for (int i = 0; i < ng; i++) copy_str(g_global_flags[i], FLAG_LEN, ng_flags[i]);

    if (g_prev_sheet) {
        free_sheet_safe(g_prev_sheet);
        g_prev_sheet = NULL;
    }
    g_fade_ms = 0;
    if (fid >= 0) {
        set_frame(fid, 0, fx, NULL, now);
    }

    if (g_ndsp_ok) {
        audio_stop_all();
        memset(g_chan_path, 0, sizeof(g_chan_path));
        memset(g_chan_loop, 0, sizeof(g_chan_loop));
        for (int i = 0; i < TRACKED_CHANNELS; i++) {
            if (na_path[i][0]) {
                copy_str(g_chan_path[i], sizeof(g_chan_path[i]), na_path[i]);
                g_chan_loop[i] = 1;
                audio_play(kTrackedChannels[i], na_path[i], 1);
            }
        }
    }

    g_cond_top = 0;
    g_call_depth = ncall_n;
    for (int i = 0; i < ncall_n; i++) g_call_stack[i] = ncall[i];
    g_event_idx = block;
    g_mode = MODE_NONE;
    snprintf(g_end_heading, sizeof(g_end_heading), "%s", L("Конец", "End"));
    g_end_sub[0] = 0;
    g_last_autosave = now;
    history_reset();
    process_until_block(now);
    g_last_autosave_block = g_block_idx;
    return true;
}

static void show_toast(const char *msg, u64 now) {
    snprintf(g_toast, sizeof(g_toast), "%s", msg);
    g_toast_until = now + 2200;
}

static void autosave_worker(void *arg) {
    (void)arg;
    while (true) {
        bool do_write = false;
        LightLock_Lock(&g_auto_lock);
        if (g_auto_busy) {
            do_write = true;
        } else if (g_auto_quit) {
            LightLock_Unlock(&g_auto_lock);
            break;
        }
        LightLock_Unlock(&g_auto_lock);
        if (!do_write) {
            LightEvent_WaitTimeout(&g_auto_event, 50000000LL);
            continue;
        }
        io_lock();
        FILE *f = fopen(g_save_paths[3], "wb");
        if (f) {
            fprintf(f, "TB3S1\n");
            fprintf(f, "block %d\n", g_auto_snap.block);
            fprintf(f, "frame %d\n", g_auto_snap.frame);
            fprintf(f, "fx %s\n", g_auto_snap.fx[0] ? g_auto_snap.fx : "-");
            for (int i = 0; i < g_auto_snap.scene_count; i++) {
                fprintf(f, "scene %s\n", g_auto_snap.scene_flags[i]);
            }
            for (int i = 0; i < g_auto_snap.global_count; i++) {
                fprintf(f, "global %s\n", g_auto_snap.global_flags[i]);
            }
            for (int i = 0; i < TRACKED_CHANNELS; i++) {
                if (g_auto_snap.chan_path[i][0] && g_auto_snap.chan_loop[i]) {
                    fprintf(f, "audio %s %s\n", kTrackedChannels[i], g_auto_snap.chan_path[i]);
                }
            }
            for (int i = 0; i < g_auto_snap.call_depth; i++) {
                fprintf(f, "call %d\n", g_auto_snap.call_stack[i]);
            }
            fclose(f);
        }
        io_unlock();
        LightLock_Lock(&g_auto_lock);
        g_auto_busy = false;
        LightLock_Unlock(&g_auto_lock);
    }
}

static void autosave_init(void) {
    if (g_auto_ready) return;
    LightLock_Init(&g_auto_lock);
    LightEvent_Init(&g_auto_event, RESET_ONESHOT);
    g_auto_quit = false;
    g_auto_busy = false;
    s32 prio = 0x30;
    svcGetThreadPriority(&prio, CUR_THREAD_HANDLE);
    prio += 8;
    if (prio < 0x18) prio = 0x18;
    if (prio > 0x3F) prio = 0x3F;
    g_auto_thread = threadCreate(autosave_worker, NULL, 64 * 1024, prio, -1, false);
    g_auto_ready = (g_auto_thread != NULL);
}

static void autosave_shutdown(void) {
    if (!g_auto_ready) return;
    LightLock_Lock(&g_auto_lock);
    g_auto_quit = true;
    LightLock_Unlock(&g_auto_lock);
    LightEvent_Signal(&g_auto_event);
    if (g_auto_thread) {
        threadJoin(g_auto_thread, UINT64_MAX);
        threadFree(g_auto_thread);
        g_auto_thread = NULL;
    }
    g_auto_ready = false;
}

static bool autosave_queue_snapshot(void) {
    if (!g_auto_ready) return false;
    LightLock_Lock(&g_auto_lock);
    if (g_auto_busy) {
        LightLock_Unlock(&g_auto_lock);
        return false;
    }
    g_auto_snap.block = g_block_idx;
    g_auto_snap.frame = g_cur_frame;
    snprintf(g_auto_snap.fx, sizeof(g_auto_snap.fx), "%s", g_frame_fx);
    g_auto_snap.scene_count = g_scene_flag_count;
    for (int i = 0; i < g_scene_flag_count; i++) {
        memcpy(g_auto_snap.scene_flags[i], g_scene_flags[i], FLAG_LEN);
    }
    g_auto_snap.global_count = g_global_flag_count;
    for (int i = 0; i < g_global_flag_count; i++) {
        memcpy(g_auto_snap.global_flags[i], g_global_flags[i], FLAG_LEN);
    }
    for (int i = 0; i < TRACKED_CHANNELS; i++) {
        memcpy(g_auto_snap.chan_path[i], g_chan_path[i], 512);
        g_auto_snap.chan_loop[i] = g_chan_loop[i];
    }
    g_auto_snap.call_depth = g_call_depth;
    for (int i = 0; i < g_call_depth; i++) {
        g_auto_snap.call_stack[i] = g_call_stack[i];
    }
    g_auto_busy = true;
    LightLock_Unlock(&g_auto_lock);
    LightEvent_Signal(&g_auto_event);
    return true;
}

static void maybe_autosave(u64 now) {
    if (g_mode == MODE_NONE || g_mode == MODE_MINI || g_mode == MODE_PHONE) return;
    if (g_block_idx == g_last_autosave_block) return;
    // Не пишем на SD слишком часто; сама запись идёт в фоновом потоке.
    if (g_last_autosave != 0 && now >= g_last_autosave && now - g_last_autosave < 12000) return;
    if (autosave_queue_snapshot()) {
        g_last_autosave = now;
        g_last_autosave_block = g_block_idx;
    }
}

// ---------------------------------------------------------------------------
// Отрисовка
// ---------------------------------------------------------------------------
static uint32_t fx_hash(uint32_t x) {
    x ^= x >> 16;
    x *= 0x7feb352du;
    x ^= x >> 15;
    x *= 0x846ca68bu;
    x ^= x >> 16;
    return x;
}

static void draw_frame_effects(u64 now) {
    if (!g_frame_fx[0]) return;
    long t = (long)(now % 3600000ULL);
    if (strstr(g_frame_fx, "snow")) {
        for (int i = 0; i < 32; i++) {
            uint32_t h1 = fx_hash((uint32_t)i * 2654435761u + 11u);
            uint32_t h2 = fx_hash((uint32_t)i * 2246822519u + 37u);
            int sx = 14 + (int)(h1 % 34);
            int sy = 24 + (int)(h2 % 58);
            int x = ((int)((h1 >> 8) % FRAME_W) + (int)((t * sx) / 1000)) % FRAME_W;
            int y = ((int)((h2 >> 8) % FRAME_H) + (int)((t * sy) / 1000)) % FRAME_H + FRAME_Y;
            int sz = (i % 9 == 0) ? 2 : 1;
            u8 a = (u8)(95 + (h2 >> 4) % 130);
            C2D_DrawRectSolid((float)x, (float)y, 0.0f, (float)sz, (float)sz,
                              C2D_Color32(255, 255, 255, a));
        }
    }
    if (strstr(g_frame_fx, "grain")) {
        int frame = (int)(now / 75ULL);
        for (int i = 0; i < 14; i++) {
            uint32_t h = fx_hash((uint32_t)(frame * 131 + i * 977));
            int x = (int)(h % FRAME_W);
            int y = (int)((h >> 9) % FRAME_H) + FRAME_Y;
            u8 a = (u8)(22 + (h >> 20) % 38);
            C2D_DrawRectSolid((float)x, (float)y, 0.0f, 1.0f, 1.0f,
                              C2D_Color32(255, 255, 255, a));
        }
    }
}

static void draw_toast(u64 now) {
    if (!g_toast[0] || now >= g_toast_until) return;
    C2D_DrawRectSolid(50, 4, 0.0f, TOP_W - 100, 20, C2D_Color32(8, 8, 12, 225));
    draw_text_centered(TOP_W / 2.0f, 8, g_toast);
}

// ---------------------------------------------------------------------------
// Главное меню и UI в стиле оригинала
// ---------------------------------------------------------------------------
static void play_ui_sfx(const char *rel) {
    if (g_ndsp_ok) audio_play("sfx", rel, 0);
}

static int main_page_count(void) {
    switch (g_main_page) {
        case 0: return 5; // Новая игра, Загрузить, Настройки, Об авторах, Выход
        case 1: return 5; // 3 слота + автосейв + Назад
        case 2: return 3; // Громкость, Язык, Назад
        default: return 1; // Об авторах: Назад
    }
}

static const char *main_page_title(void) {
    switch (g_main_page) {
        case 1: return L("ЗАГРУЗИТЬ", "LOAD");
        case 2: return L("НАСТРОЙКИ", "SETTINGS");
        case 3: return L("ОБ АВТОРАХ", "ABOUT");
        default: return "TINY BUNNY";
    }
}

static int main_row_y0(void) {
    switch (g_main_page) {
        case 2: return 72;
        case 3: return 184;
        default: return MAIN_ROW_Y0;
    }
}

static int main_row_y(int idx) {
    return main_row_y0() + idx * (MAIN_ROW_H + MAIN_ROW_GAP);
}

static void main_item_label(int page, int idx, char *buf, size_t n) {
    buf[0] = 0;
    if (page == 0) {
        static const char *items[5] = {
            "Новая игра", "Загрузить", "Настройки", "Об авторах", "Выход"
        };
        static const char *items_en[5] = {
            "New Game", "Load", "Settings", "About", "Quit"
        };
        if (idx >= 0 && idx < 5) snprintf(buf, n, "%s", g_lang_en ? items_en[idx] : items[idx]);
    } else if (page == 1) {
        static const char *items[5] = {
            "Слот 1", "Слот 2", "Слот 3", "Автосохранение", "Назад"
        };
        static const char *items_en[5] = {
            "Slot 1", "Slot 2", "Slot 3", "Autosave", "Back"
        };
        if (idx >= 0 && idx < 5) snprintf(buf, n, "%s", g_lang_en ? items_en[idx] : items[idx]);
    } else if (page == 2) {
        if (idx == 0) snprintf(buf, n, L("Громкость: %d%%", "Volume: %d%%"), g_volume_pct);
        else if (idx == 1) snprintf(buf, n, L("Язык: %s", "Language: %s"),
                                    g_lang_en ? "English" : "Русский");
        else snprintf(buf, n, "%s", L("Назад", "Back"));
    } else {
        snprintf(buf, n, "%s", L("Назад", "Back"));
    }
}

static void cycle_volume(void) {
    static const int vals[5] = { 100, 75, 50, 25, 0 };
    int cur = 0;
    for (int i = 0; i < 5; i++) {
        if (vals[i] == g_volume_pct) { cur = i; break; }
    }
    g_volume_pct = vals[(cur + 1) % 5];
    if (g_ndsp_ok) audio_set_volume((float)g_volume_pct / 100.0f);
}

static void cycle_language(void) {
    g_lang_en = !g_lang_en;
    save_language_config();
    update_save_paths();
    free_frames();
    g_cur_frame = -1;
    g_fade_ms = 0;
    g_frame_fx[0] = 0;
    g_prev_fx[0] = 0;
    if (!load_film()) {
        g_lang_en = !g_lang_en;
        update_save_paths();
        load_film();
    }
}

static void start_new_game(u64 now) {
    g_in_main_menu = false;
    g_main_page = 0;
    g_main_sel = 0;
    g_scene_flag_count = 0;
    g_global_flag_count = 0;
    g_call_depth = 0;
    g_cond_top = 0;
    g_skip_toggle = false;
    g_skip_held = false;
    g_sys_open = false;
    if (g_prev_sheet) {
        free_sheet_safe(g_prev_sheet);
        g_prev_sheet = NULL;
    }
    if (g_cur_sheet) {
        free_sheet_safe(g_cur_sheet);
        g_cur_sheet = NULL;
    }
    g_cur_frame = -1;
    g_fade_ms = 0;
    g_frame_fx[0] = 0;
    g_event_idx = 0;
    g_mode = MODE_NONE;
    snprintf(g_end_heading, sizeof(g_end_heading), "%s", L("Конец", "End"));
    g_end_sub[0] = 0;
    if (g_ndsp_ok) {
        audio_stop_all();
        memset(g_chan_path, 0, sizeof(g_chan_path));
        memset(g_chan_loop, 0, sizeof(g_chan_loop));
    }
    history_reset();
    process_until_block(now);
    g_last_autosave = now;
    g_last_autosave_block = g_block_idx;
}

static void handle_main_menu_input(u32 kDown, u64 now) {
    int count = main_page_count();
    if (count <= 0) return;
    if (g_main_sel >= count) g_main_sel = count - 1;
    if (g_main_sel < 0) g_main_sel = 0;

    if (kDown & KEY_B) {
        if (g_main_page != 0) {
            g_main_page = 0;
            g_main_sel = 0;
            play_ui_sfx("sounds/menu/menu-button-click-1.ogg");
        }
        return;
    }

    bool moved = false;
    if (g_main_page == 2 && (kDown & (KEY_LEFT | KEY_RIGHT))) {
        if (g_main_sel == 0) {
            cycle_volume();
            play_ui_sfx("sounds/menu/menu-button-select-3.ogg");
        } else if (g_main_sel == 1) {
            cycle_language();
            play_ui_sfx("sounds/menu/menu-button-select-3.ogg");
        }
        return;
    }
    if (kDown & (KEY_DOWN | KEY_RIGHT)) {
        g_main_sel = (g_main_sel + 1) % count;
        moved = true;
    }
    if (kDown & (KEY_UP | KEY_LEFT)) {
        g_main_sel = (g_main_sel + count - 1) % count;
        moved = true;
    }
    if (moved) play_ui_sfx("sounds/menu/menu-button-select-3.ogg");

    bool activate = (kDown & KEY_A) != 0;
    if (kDown & KEY_TOUCH) {
        touchPosition touch;
        hidTouchRead(&touch);
        int tx = (int)touch.px, ty = (int)touch.py;
        for (int i = 0; i < count; i++) {
            int y = main_row_y(i);
            if (tx >= MAIN_ROW_X && tx < MAIN_ROW_X + MAIN_ROW_W &&
                ty >= y && ty < y + MAIN_ROW_H) {
                g_main_sel = i;
                activate = true;
                break;
            }
        }
    }
    if (!activate) return;
    play_ui_sfx("sounds/menu/menu-button-click-1.ogg");
    int sel = g_main_sel;

    if (g_main_page == 0) {
        if (sel == 0) {
            start_new_game(now);
        } else if (sel == 1) {
            g_main_page = 1;
            g_main_sel = 0;
        } else if (sel == 2) {
            g_main_page = 2;
            g_main_sel = 0;
        } else if (sel == 3) {
            g_main_page = 3;
            g_main_sel = 0;
        } else if (sel == 4) {
            g_request_quit = true;
        }
    } else if (g_main_page == 1) {
        if (sel < 4) {
            if (load_game_path(g_save_paths[sel], now)) {
                g_in_main_menu = false;
                g_main_page = 0;
                g_main_sel = 0;
                g_skip_toggle = false;
                g_sys_open = false;
            } else {
                show_toast(L("Слот пуст", "Slot is empty"), now);
            }
        } else {
            g_main_page = 0;
            g_main_sel = 1;
        }
    } else if (g_main_page == 2) {
        if (sel == 0) {
            cycle_volume();
        } else if (sel == 1) {
            cycle_language();
        } else {
            g_main_page = 0;
            g_main_sel = 2;
        }
    } else {
        g_main_page = 0;
        g_main_sel = 3;
    }
}

static void draw_top_screen(C3D_RenderTarget *top, u64 now) {
    C2D_TargetClear(top, C2D_Color32(0, 0, 0, 255));
    C2D_SceneBegin(top);

    if (g_in_main_menu) {
        C2D_SpriteSheet menu_sheet = (g_lang_en && g_ui_menu_sheet_en) ? g_ui_menu_sheet_en : g_ui_menu_sheet;
        if (menu_sheet) {
            draw_sheet_rect(menu_sheet, 0.0f, (float)FRAME_Y, (float)FRAME_W, (float)FRAME_H);
        } else {
            C2D_DrawRectSolid(0, 0, 0.0f, TOP_W, TOP_H, C2D_Color32(8, 9, 13, 255));
            draw_text_centered(TOP_W / 2.0f, 90, "TINY BUNNY");
        }
        // Лёгкие пылинки/снежинки в духе оригинального меню
        long t = (long)(now % 900000ULL);
        for (int i = 0; i < 34; i++) {
            uint32_t h1 = fx_hash((uint32_t)i * 2654435761u + 101u);
            uint32_t h2 = fx_hash((uint32_t)i * 2246822519u + 307u);
            int speed = 12 + (int)(h1 % 28);
            int x = ((int)((h1 >> 7) % FRAME_W) + (int)((t * speed) / 1000)) % FRAME_W;
            int y = (int)((h2 >> 7) % FRAME_H) + (int)((t * (3 + (int)(h2 % 5))) / 1000);
            y = (y % FRAME_H) + FRAME_Y;
            u8 a = (u8)(35 + (h2 >> 4) % 85);
            float sz = (i % 7 == 0) ? 2.0f : 1.0f;
            C2D_DrawRectSolid((float)x, (float)y, 0.0f, sz, sz,
                              C2D_Color32(235, 238, 245, a));
        }
        u64 el = now >= g_menu_start ? now - g_menu_start : 0;
        if (el < 1500) {
            u8 a = (u8)(255.0f * (1.0f - (float)el / 1500.0f));
            C2D_DrawRectSolid(0, 0, 0.0f, TOP_W, TOP_H, C2D_Color32(0, 0, 0, a));
        }
        draw_toast(now);
        return;
    }

    float p = 1.0f;
    if (g_fade_ms > 0 && g_prev_sheet && g_cur_sheet) {
        p = (float)(now - g_fade_start) / (float)g_fade_ms;
        if (p > 1.0f) p = 1.0f;
    }
    if (g_prev_sheet && p < 1.0f) {
        // Настоящий Dissolve: плавное наложение нового кадра на предыдущий.
        draw_frame_animated(g_prev_sheet, FRAME_Y, now, g_prev_fx);
        draw_frame_image_alpha(g_cur_sheet, FRAME_Y, p);
    } else {
        draw_frame_animated(g_cur_sheet, FRAME_Y, now, g_frame_fx);
    }

    draw_frame_effects(now);
    if (g_mode == MODE_MINI) draw_mini_top(now);

    if (g_mode == MODE_TEXT) {
        // панель реплики в стиле оригинальной interface/panel3.png
        if (g_ui_dialog_sheet) {
            draw_sheet_rect(g_ui_dialog_sheet, 6.0f, 160.0f, (float)(TOP_W - 12), 78.0f);
        } else {
            C2D_DrawRectSolid(6, 160, 0.0f, TOP_W - 12, 78, C2D_Color32(8, 8, 12, 215));
            C2D_DrawRectSolid(6, 160, 0.0f, TOP_W - 12, 1, C2D_Color32(170, 175, 185, 255));
            C2D_DrawRectSolid(6, 237, 0.0f, TOP_W - 12, 1, C2D_Color32(170, 175, 185, 255));
        }
        if (g_speaker[0]) {
            float sw = text_width(g_speaker);
            C2D_DrawRectSolid(12, 146, 0.0f, sw + 16, 20, C2D_Color32(8, 8, 12, 225));
            C2D_DrawRectSolid(12, 146, 0.0f, sw + 16, 1, C2D_Color32(200, 204, 214, 255));
            draw_text(20, 150, g_speaker);
        }
        draw_wrapped_text(g_revealed);
        if (g_revealed >= g_text_total_chars) {
            // мигающий маркер продолжения
            int blink = ((int)(now / 350)) % 2;
            if (blink) {
                C2D_DrawTriangle(382, 226, C2D_Color32(230, 220, 190, 255),
                                 389, 226, C2D_Color32(230, 220, 190, 255),
                                 385.5f, 231, C2D_Color32(230, 220, 190, 255), 0.0f);
            }
        }
    } else if (g_mode == MODE_END) {
        C2D_DrawRectSolid(16, 76, 0.0f, TOP_W - 32, 108, C2D_Color32(0, 0, 0, 210));
        C2D_DrawRectSolid(16, 76, 0.0f, TOP_W - 32, 1, C2D_Color32(150, 140, 120, 255));
        C2D_DrawRectSolid(16, 183, 0.0f, TOP_W - 32, 1, C2D_Color32(150, 140, 120, 255));
        const char *heading = g_end_heading[0] ? g_end_heading : L("Конец", "End");
        draw_text_centered(TOP_W / 2.0f, 84, heading);
        if (g_end_sub[0]) {
            draw_text_centered(TOP_W / 2.0f, 108, g_end_sub);
        } else {
            bool glove = flag_has(false, "glove");
            bool number = flag_has(false, "number");
            draw_text_centered(TOP_W / 2.0f, 108,
                               glove ? L("Варежка взята — мама увидит улику.",
                                         "You took the mitten — mom will notice.")
                                     : L("Вы убежали, не взяв варежку.",
                                         "You ran away without the mitten."));
            draw_text_centered(TOP_W / 2.0f, 126,
                               number ? L("Номер участкового спрятан.",
                                          "The officer's number is hidden.")
                                      : L("Номер остался на холодильнике.",
                                          "The number is still on the fridge."));
            draw_text_centered(TOP_W / 2.0f, 150,
                               L("Ваш выбор влияет на дальнейшие сцены.",
                                 "Your choices affect later scenes."));
        }
    }
    draw_toast(now);
}

static int menu_top_row(void) {
    int top = g_menu_sel - MENU_VISIBLE_ROWS + 1;
    if (top < 0) top = 0;
    if (top > g_menu_count - MENU_VISIBLE_ROWS) top = g_menu_count - MENU_VISIBLE_ROWS;
    if (top < 0) top = 0;
    return top;
}

static bool skip_button_at(int px, int py) {
    return px >= SKIP_BTN_X && px < SKIP_BTN_X + SKIP_BTN_W &&
           py >= SKIP_BTN_Y && py < SKIP_BTN_Y + SKIP_BTN_H;
}

static bool skip_mode_available(void) {
    return !g_sys_open && (g_mode == MODE_TEXT || g_mode == MODE_PAUSE ||
                           g_mode == MODE_CHOICE);
}

static void draw_bottom_screen(C3D_RenderTarget *bottom, u64 now) {
    C2D_TargetClear(bottom, C2D_Color32(8, 10, 14, 255));
    C2D_SceneBegin(bottom);

    if (g_ui_bottom_sheet) {
        draw_sheet_rect(g_ui_bottom_sheet, 0.0f, 0.0f, (float)BOT_W, (float)BOT_H);
    } else {
        C2D_DrawRectSolid(0, 0, 0.0f, BOT_W, BOT_H, C2D_Color32(12, 14, 20, 255));
    }

    const u32 col_white = C2D_Color32(242, 243, 248, 255);
    const u32 col_gray = C2D_Color32(176, 181, 194, 255);
    const u32 col_black = C2D_Color32(10, 11, 14, 255);
    const u32 col_line = C2D_Color32(190, 196, 212, 95);

    if (g_in_main_menu) {
        ui_draw_text_centered(BOT_W / 2.0f, 11, main_page_title());
        C2D_DrawRectSolid(34, 35, 0.0f, BOT_W - 68, 1, col_line);

        if (g_main_page == 3) {
            static const char *about[] = {
                "Tiny Bunny (Steam 5.1.5)",
                "Оригинал: Mold.FF",
                "Создатель порта: timoshapirozjok",
                "Нативный порт для Nintendo 3DS",
                "citro2d / citro3d / libctru",
                "Данные: ваша лицензионная копия",
                "Спасибо за игру!"
            };
            static const char *about_en[] = {
                "Tiny Bunny (Steam 5.1.5)",
                "Original: Mold.FF",
                "Port by timoshapirozjok",
                "Native port for Nintendo 3DS",
                "citro2d / citro3d / libctru",
                "Data: your licensed copy",
                "Thanks for playing!"
            };
            int ay = 50;
            for (int i = 0; i < (int)(sizeof(about) / sizeof(about[0])); i++) {
                ui_draw_text_centered(BOT_W / 2.0f, (float)ay, g_lang_en ? about_en[i] : about[i]);
                ay += 21;
            }
        } else if (g_main_page == 2) {
            ui_draw_text_centered_color(BOT_W / 2.0f, 190.0f,
                                        L("A / влево-вправо - изменить",
                                          "A / left-right - change"), col_gray);
        }

        int count = main_page_count();
        for (int i = 0; i < count; i++) {
            int y = main_row_y(i);
            bool sel = (i == g_main_sel);
            if (sel) {
                draw_brush((float)MAIN_ROW_X, (float)y, (float)MAIN_ROW_W, (float)MAIN_ROW_H);
            } else {
                C2D_DrawRectSolid((float)MAIN_ROW_X, (float)y, 0.0f,
                                  (float)MAIN_ROW_W, (float)MAIN_ROW_H - 1,
                                  C2D_Color32(8, 10, 15, 120));
            }
            char label[64];
            main_item_label(g_main_page, i, label, sizeof(label));
            ui_draw_text_centered_color(BOT_W / 2.0f, (float)(y + 5), label,
                                        sel ? col_black : col_white);
        }

        C2D_DrawRectSolid(20, 220, 0.0f, BOT_W - 40, 1, col_line);
        if (g_main_page == 0) {
            draw_text_centered_color(BOT_W / 2.0f, 224.0f,
                                     L("A / тач - выбрать / START - выход",
                                       "A / touch - select / START - exit"), col_gray);
        } else if (g_main_page == 1) {
            draw_text_centered_color(BOT_W / 2.0f, 224.0f,
                                     L("A / тач - загрузить / B - назад",
                                       "A / touch - load / B - back"), col_gray);
        } else {
            draw_text_centered_color(BOT_W / 2.0f, 224.0f,
                                     L("A / тач - выбрать / B - назад",
                                       "A / touch - select / B - back"), col_gray);
        }
        return;
    }

    if (g_sys_open) {
        draw_text_centered_color(BOT_W / 2.0f, 4.0f, L("СОХРАНЕНИЯ", "SAVES"), col_white);
        draw_text_centered_color(BOT_W / 2.0f, 20.0f, L("Меню игры", "Game menu"), col_gray);
        C2D_DrawRectSolid(34, 38, 0.0f, BOT_W - 68, 1, col_line);
        for (int i = 0; i < 8; i++) {
            int y = MENU_LIST_Y + i * MENU_ROW_H;
            int w = BOT_W - MENU_LIST_X * 2;
            bool sel = (i == g_sys_sel);
            if (sel) {
                draw_brush((float)MENU_LIST_X, (float)y, (float)w, (float)(MENU_ROW_H - 2));
            } else {
                C2D_DrawRectSolid(MENU_LIST_X, y, 0.0f, w, MENU_ROW_H - 2,
                                  C2D_Color32(8, 10, 15, 130));
            }
            draw_text_centered_color(BOT_W / 2.0f, (float)(y + 3), g_lang_en ? kSysItemsEn[i] : kSysItems[i],
                                     sel ? col_black : col_white);
        }
        draw_text_centered_color(BOT_W / 2.0f, 224.0f, L("A - выбрать / B - назад", "A - select / B - back"), col_gray);
        return;
    }

    if (g_mode == MODE_MENU) {
        draw_text_centered_color(BOT_W / 2.0f, 4.0f, "TINY BUNNY", col_white);
        draw_text_centered_color(BOT_W / 2.0f, 20.0f, g_menu_title, col_gray);
        C2D_DrawRectSolid(34, 38, 0.0f, BOT_W - 68, 1, col_line);
        int top = menu_top_row();
        int visible = g_menu_count - top;
        if (visible > MENU_VISIBLE_ROWS) visible = MENU_VISIBLE_ROWS;
        for (int r = 0; r < visible; r++) {
            int i = top + r;
            int y = MENU_LIST_Y + r * MENU_ROW_H;
            int w = BOT_W - MENU_LIST_X * 2;
            bool sel = (i == g_menu_sel);
            if (sel) {
                draw_brush((float)MENU_LIST_X, (float)y, (float)w, (float)(MENU_ROW_H - 2));
            } else {
                C2D_DrawRectSolid(MENU_LIST_X, y, 0.0f, w, MENU_ROW_H - 2,
                                  C2D_Color32(8, 10, 15, 130));
            }
            draw_text_centered_color(BOT_W / 2.0f, (float)(y + 3), g_menu_opts[i].caption,
                                     sel ? col_black : col_white);
        }
        if (g_menu_count > MENU_VISIBLE_ROWS) {
            char page[64];
            snprintf(page, sizeof(page), L("A - выбрать / %d/%d", "A - select / %d/%d"), g_menu_sel + 1, g_menu_count);
            draw_text_centered_color(BOT_W / 2.0f, 224.0f, page, col_gray);
        } else {
            draw_text_centered_color(BOT_W / 2.0f, 224.0f,
                                     L("A - выбрать / SELECT - сохранения",
                                       "A - select / SELECT - saves"), col_gray);
        }
        return;
    }

    if (g_mode == MODE_MINI) {
        ui_draw_text_centered(BOT_W / 2.0f, 10, g_mini_title);
        C2D_DrawRectSolid(34, 33, 0.0f, BOT_W - 68, 1, col_line);
        draw_text_centered_color(BOT_W / 2.0f, 40.0f, g_mini_hint, col_gray);
        char prog[96];
        snprintf(prog, sizeof(prog), L("Раунд %d/%d   Жизни %d", "Round %d/%d   Lives %d"),
                 g_mini_hits + 1 > g_mini_rounds ? g_mini_rounds : g_mini_hits + 1,
                 g_mini_rounds, g_mini_lives_left);
        draw_text_centered_color(BOT_W / 2.0f, 64.0f, prog, col_white);

        const float bx = 24.0f, by = 94.0f, bw = 272.0f, bh = 28.0f;
        C2D_DrawRectSolid(bx - 1, by - 1, 0.0f, bw + 2, bh + 2, col_gray);
        C2D_DrawRectSolid(bx, by, 0.0f, bw, bh, C2D_Color32(10, 12, 17, 230));
        float zl = (float)g_mini_zone - (float)g_mini_width * 0.5f;
        float zr = (float)g_mini_zone + (float)g_mini_width * 0.5f;
        if (zl < 0) zl = 0;
        if (zr > 1000) zr = 1000;
        float gx = bx + bw * zl / 1000.0f;
        float gw = bw * (zr - zl) / 1000.0f;
        C2D_DrawRectSolid(gx, by + 2, 0.0f, gw, bh - 4, C2D_Color32(225, 228, 235, 210));
        float cx = bx + bw * g_mini_pos / 1000.0f;
        C2D_DrawRectSolid(cx - 2.0f, by - 4, 0.0f, 4.0f, bh + 8, col_white);
        if (now < g_mini_flash_until) {
            u8 fa = g_mini_flash_ok ? 80 : 110;
            u32 fc = g_mini_flash_ok ? C2D_Color32(255, 255, 255, fa)
                                     : C2D_Color32(255, 80, 80, fa);
            C2D_DrawRectSolid(bx, by, 0.0f, bw, bh, fc);
        }
        // декоративные струны/насечки в стиле мини-игр
        for (int i = 1; i < 6; i++) {
            C2D_DrawRectSolid(bx + bw * (float)i / 6.0f, by + 2, 0.0f, 1.0f, bh - 4,
                              C2D_Color32(255, 255, 255, 24));
        }
        C2D_DrawRectSolid(20, 218, 0.0f, BOT_W - 40, 1, col_line);
        if (g_mini_abort >= 0) {
            draw_text_centered_color(BOT_W / 2.0f, 224.0f,
                                     L("A / касание - удар / B - пропуск",
                                       "A / touch - hit / B - skip"), col_gray);
        } else {
            draw_text_centered_color(BOT_W / 2.0f, 224.0f,
                                     L("A / касание - удар", "A / touch - hit"), col_gray);
        }
        return;
    }

    if (g_mode == MODE_PHONE) {
        ui_draw_text_centered(BOT_W / 2.0f, 10, L("ТЕЛЕФОН", "PHONE"));
        C2D_DrawRectSolid(34, 33, 0.0f, BOT_W - 68, 1, col_line);
        C2D_DrawRectSolid(24, 40, 0.0f, BOT_W - 48, 30, col_gray);
        C2D_DrawRectSolid(25, 41, 0.0f, BOT_W - 50, 28, C2D_Color32(8, 10, 15, 235));
        ui_draw_text_centered(BOT_W / 2.0f, 45, g_phone_number[0] ? g_phone_number : "---");

        static const char *keys[11] = {
            "1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "СБРОС"
        };
        static const char *keys_en[11] = {
            "1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "CLEAR"
        };
        const int gx = 18, gy = 76, cw = 92, ch = 30, gap = 4;
        for (int i = 0; i < 11; i++) {
            int r, c, w;
            if (i < 9) {
                r = i / 3;
                c = i % 3;
                w = cw;
            } else if (i == 9) {
                r = 3;
                c = 0;
                w = cw;
            } else {
                r = 3;
                c = 1;
                w = cw * 2 + gap;
            }
            int x = gx + c * (cw + gap);
            int y = gy + r * (ch + gap);
            bool sel = (i == g_phone_sel);
            if (sel) {
                draw_brush((float)x, (float)y, (float)w, (float)ch);
            } else {
                C2D_DrawRectSolid((float)x, (float)y, 0.0f, (float)w, (float)ch - 1,
                                  C2D_Color32(10, 12, 18, 190));
                C2D_DrawRectSolid((float)x, (float)y, 0.0f, (float)w, 1.0f,
                                  C2D_Color32(176, 181, 194, 110));
            }
            ui_draw_text_centered_color((float)x + (float)w / 2.0f, (float)(y + 5),
                                        (g_lang_en ? keys_en[i] : keys[i]), sel ? col_black : col_white);
        }
        C2D_DrawRectSolid(20, 218, 0.0f, BOT_W - 40, 1, col_line);
        draw_text_centered_color(BOT_W / 2.0f, 224.0f,
                                 L("A / тач - цифра / B - стереть",
                                   "A / touch - digit / B - erase"), col_gray);
        return;
    }

    ui_draw_text_centered(BOT_W / 2.0f, 11, "TINY BUNNY");
    draw_text_centered_color(BOT_W / 2.0f, 38.0f, L("Полная история", "Full story"), col_gray);
    C2D_DrawRectSolid(34, 56, 0.0f, BOT_W - 68, 1, col_line);

    if (g_mode == MODE_CHOICE) {
        C2D_DrawRectSolid(30, 132, 0.0f, BOT_W - 60, 62, C2D_Color32(170, 178, 196, 120));
        C2D_DrawRectSolid(31, 133, 0.0f, BOT_W - 62, 60, C2D_Color32(10, 12, 18, 222));
        draw_text_centered_color(BOT_W / 2.0f, 152.0f, g_choice_caption, col_white);
        draw_text_centered_color(BOT_W / 2.0f, 208.0f, L("A / касание", "A / touch"), col_gray);
    } else if (g_mode == MODE_TEXT) {
        draw_text_centered_color(BOT_W / 2.0f, 100.0f, L("A / касание - дальше", "A / touch - next"), col_white);
        draw_text_centered_color(BOT_W / 2.0f, 124.0f, L("Печать: мгновенно", "Text: instant"), col_gray);
    } else if (g_mode == MODE_PAUSE) {
        draw_text_centered_color(BOT_W / 2.0f, 100.0f, "...", col_white);
        draw_text_centered_color(BOT_W / 2.0f, 124.0f, L("A - пропустить паузу", "A - skip pause"), col_gray);
    } else if (g_mode == MODE_END) {
        draw_text_centered_color(BOT_W / 2.0f, 100.0f, L("Глава завершена", "Chapter complete"), col_white);
        draw_text_centered_color(BOT_W / 2.0f, 124.0f, L("START - выход", "START - exit"), col_gray);
    } else {
        draw_text_centered_color(BOT_W / 2.0f, 100.0f, L("Загрузка...", "Loading..."), col_gray);
    }

    if (back_available()) {
        C2D_DrawRectSolid((float)BACK_BTN_X, (float)BACK_BTN_Y, 0.0f,
                          (float)BACK_BTN_W, (float)BACK_BTN_H,
                          C2D_Color32(176, 181, 194, 180));
        C2D_DrawRectSolid((float)BACK_BTN_X + 1, (float)BACK_BTN_Y + 1, 0.0f,
                          (float)BACK_BTN_W - 2, (float)BACK_BTN_H - 2,
                          C2D_Color32(12, 14, 20, 230));
        draw_text_centered_color(BACK_BTN_X + BACK_BTN_W / 2.0f,
                                 BACK_BTN_Y + 4.0f, L("< НАЗАД", "< BACK"), col_white);
    }

    if (skip_mode_available()) {
        bool on = g_skip_toggle || g_skip_held;
        if (on) {
            draw_brush((float)SKIP_BTN_X, (float)SKIP_BTN_Y, (float)SKIP_BTN_W, (float)SKIP_BTN_H);
        } else {
            C2D_DrawRectSolid((float)SKIP_BTN_X, (float)SKIP_BTN_Y, 0.0f,
                              (float)SKIP_BTN_W, (float)SKIP_BTN_H,
                              C2D_Color32(176, 181, 194, 180));
            C2D_DrawRectSolid((float)SKIP_BTN_X + 1, (float)SKIP_BTN_Y + 1, 0.0f,
                              (float)SKIP_BTN_W - 2, (float)SKIP_BTN_H - 2,
                              C2D_Color32(12, 14, 20, 230));
        }
        draw_text_centered_color(SKIP_BTN_X + SKIP_BTN_W / 2.0f, SKIP_BTN_Y + 4.0f,
                                 on ? L("ПРОПУСК ВКЛ", "SKIP ON") : L("ПРОПУСК", "SKIP"),
                                 on ? col_black : col_white);
    }

    C2D_DrawRectSolid(20, 218, 0.0f, BOT_W - 40, 1, col_line);
    draw_text_centered_color(BOT_W / 2.0f, 224.0f,
                             L("R/B - пропуск / START - выход",
                               "R/B - skip / START - exit"), col_gray);
}

static void shift_game_timers(u64 delta) {
    if (g_text_start) g_text_start += delta;
    if (g_pause_start) g_pause_start += delta;
    if (g_fade_start) g_fade_start += delta;
    if (g_last_autosave) g_last_autosave += delta;
    if (g_toast_until) g_toast_until += delta;
    if (g_mini_last) g_mini_last += delta;
    if (g_mini_flash_until) g_mini_flash_until += delta;
}

static void sys_close_continue(u64 now) {
    if (!g_sys_open) return;
    if (now >= g_sys_opened_at) shift_game_timers(now - g_sys_opened_at);
    g_sys_open = false;
}

static void sys_activate_item(int item, u64 now) {
    if (item == 0) {
        sys_close_continue(now);
    } else if (item >= 1 && item <= 3) {
        sys_close_continue(now);
        bool ok = save_game_path(g_save_paths[item - 1]);
        show_toast(ok ? L("Сохранено", "Saved") : L("Ошибка SD-карты", "SD card error"), now);
    } else if (item >= 4 && item <= 7) {
        sys_close_continue(now);
        bool ok = load_game_path(g_save_paths[item - 4], now);
        show_toast(ok ? L("Загружено", "Loaded") : L("Слот пуст", "Slot is empty"), now);
    }
}

// ---------------------------------------------------------------------------
int main(int argc, char **argv) {
    (void)argc;
    (void)argv;

    io_lock_init();
    romfsInit();
    gfxInitDefault();
    gfxSet3D(false);
    C3D_Init(C3D_DEFAULT_CMDBUF_SIZE);
    C2D_Init(C2D_DEFAULT_MAX_OBJECTS);
    C2D_Prepare();

    g_ndsp_ok = R_SUCCEEDED(ndspInit());
    if (g_ndsp_ok) {
        ndspSetOutputMode(NDSP_OUTPUT_STEREO);
        audio_init();
    }

    C3D_RenderTarget *top = C2D_CreateScreenTarget(GFX_TOP, GFX_LEFT);
    C3D_RenderTarget *bottom = C2D_CreateScreenTarget(GFX_BOTTOM, GFX_LEFT);

    load_language_config();
    bool film_ok = load_film();
    load_font();
    load_ui_assets();
    if (film_ok) {
        frame_prefetch_init();
        autosave_init();
        int first_ids[1] = { 0 };
        frame_prefetch_set(first_ids, 1);
    }
    u64 now = osGetTime();
    if (!film_ok) {
        snprintf(g_end_heading, sizeof(g_end_heading), "%s", L("Нет данных игры", "Game data missing"));
        snprintf(g_end_sub, sizeof(g_end_sub), "%s", L("Скопируйте папку /3ds/tinybunny3ds на SD", "Copy /3ds/tinybunny3ds to your SD card"));
        g_mode = MODE_END;
        g_in_main_menu = false;
    } else {
        g_in_main_menu = true;
        g_main_page = 0;
        g_main_sel = 0;
        g_menu_start = now;
        g_volume_pct = 100;
        if (g_ndsp_ok) {
            audio_set_volume(1.0f);
            audio_play("music", "music/Menu_Tiny_Bunny.ogg", 1);
        }
    }

    while (aptMainLoop()) {
        // Синхронизация с предыдущим кадром до обработки событий: так можно
        // безопасно освобождать старые .t3x-листы, которые GPU уже не читает.
        C3D_FrameBegin(C3D_FRAME_SYNCDRAW);
        hidScanInput();
        u32 kDown = hidKeysDown();
        u32 kHeld = hidKeysHeld();
        bool quit = (kDown & KEY_START) != 0 || g_request_quit;

        now = osGetTime();
        g_skip_held = !g_in_main_menu && !g_sys_open && (kHeld & (KEY_R | KEY_B)) != 0;
        if (!g_sys_open) mini_update(now);
        if (!quit) {
            if (g_in_main_menu) {
                handle_main_menu_input(kDown, now);
            } else {
            if (kDown & KEY_SELECT) {
                if (g_sys_open) sys_close_continue(now);
                else {
                    g_sys_open = true;
                    g_sys_sel = 0;
                    g_sys_opened_at = now;
                }
            }

            if (g_sys_open) {
                if (kDown & KEY_B) {
                    sys_close_continue(now);
                } else {
                    if (kDown & (KEY_DOWN | KEY_RIGHT)) {
                        g_sys_sel = (g_sys_sel + 1) % 8;
                    }
                    if (kDown & (KEY_UP | KEY_LEFT)) {
                        g_sys_sel = (g_sys_sel + 7) % 8;
                    }
                    bool activate = false;
                    if (kDown & KEY_A) activate = true;
                    if (kDown & KEY_TOUCH) {
                        touchPosition touch;
                        hidTouchRead(&touch);
                        int row = ((int)touch.py - MENU_LIST_Y) / MENU_ROW_H;
                        if ((int)touch.py >= MENU_LIST_Y &&
                            touch.px >= MENU_LIST_X && touch.px < BOT_W - MENU_LIST_X &&
                            row >= 0 && row < 8) {
                            g_sys_sel = row;
                            activate = true;
                        }
                    }
                    if (activate) sys_activate_item(g_sys_sel, now);
                }
            } else {
                // Быстрые сохранение/загрузка слота 1.
                if (kDown & KEY_Y) {
                    bool ok = save_game_path(g_save_paths[0]);
                    show_toast(ok ? L("Сохранено в слот 1", "Saved to slot 1") : L("Ошибка SD-карты", "SD card error"), now);
                }
                if (kDown & KEY_X) {
                    bool ok = load_game_path(g_save_paths[0], now);
                    show_toast(ok ? L("Загружен слот 1", "Slot 1 loaded") : L("Слот 1 пуст", "Slot 1 is empty"), now);
                }

                bool touch_skip = false;
                bool touch_confirm = false;
                bool touch_back = false;
                if (kDown & KEY_TOUCH) {
                    touchPosition touch;
                    hidTouchRead(&touch);
                    if (skip_mode_available() && skip_button_at((int)touch.px, (int)touch.py)) {
                        touch_skip = true;
                    } else if (back_available() && back_button_at((int)touch.px, (int)touch.py)) {
                        touch_back = true;
                    } else {
                        touch_confirm = true;
                    }
                }
                bool back_pressed = touch_back || ((kDown & KEY_L) != 0);
                if (touch_skip) {
                    g_skip_toggle = !g_skip_toggle;
                } else if (g_skip_toggle && (touch_confirm || (kDown & KEY_A))) {
                    // Тап/A во время активного пропуска останавливает его,
                    // не пролистывая текущую реплику.
                    g_skip_toggle = false;
                    touch_confirm = false;
                    if (kDown & KEY_A) kDown &= ~KEY_A;
                }
                bool confirm = ((kDown & KEY_A) != 0) || touch_confirm;
                bool skipping = (g_skip_toggle || g_skip_held) && skip_mode_available();

                if (g_mode == MODE_MENU || g_mode == MODE_END) {
                    g_skip_toggle = false;
                }

                if (back_pressed && back_available()) {
                    history_back(now);
                    if (kDown & KEY_A) kDown &= ~KEY_A;
                } else if (g_mode == MODE_MINI) {
                    handle_mini_input(kDown, confirm, now);
                } else if (g_mode == MODE_PHONE) {
                    handle_phone_input(kDown, now);
                } else if (skipping) {
                    int budget = 32;
                    while (budget-- > 0 && skip_mode_available() &&
                           (g_skip_toggle || g_skip_held)) {
                        if (g_mode == MODE_PAUSE) {
                            process_until_block(now);
                        } else if (g_mode == MODE_TEXT) {
                            g_revealed = g_text_total_chars;
                            if (g_ndsp_ok) audio_stop("voice");
                            process_until_block(now);
                        } else if (g_mode == MODE_CHOICE) {
                            process_until_block(now);
                        } else {
                            break;
                        }
                        if (g_mode == MODE_MENU || g_mode == MODE_END) {
                            g_skip_toggle = false;
                            break;
                        }
                    }
                } else if (g_mode == MODE_PAUSE) {
                    if (confirm || (int)(now - g_pause_start) >= g_pause_dur) {
                        process_until_block(now);
                    }
                } else if (g_mode == MODE_TEXT) {
                    int elapsed_ms = (int)(now - g_text_start);
                    g_revealed = (int)(elapsed_ms * TYPE_SPEED / 1000.0f);
                    if (g_revealed > g_text_total_chars) g_revealed = g_text_total_chars;
                    if (confirm) {
                        if (g_revealed < g_text_total_chars) {
                            g_text_start = now - (u64)(g_text_total_chars * 1000.0f / TYPE_SPEED) - 1;
                            g_revealed = g_text_total_chars;
                        } else {
                            if (g_ndsp_ok) audio_stop("voice");
                            process_until_block(now);
                        }
                    }
                } else if (g_mode == MODE_CHOICE) {
                    if (confirm) {
                        process_until_block(now);
                    }
                } else if (g_mode == MODE_MENU) {
                    if (kDown & (KEY_DOWN | KEY_RIGHT)) {
                        g_menu_sel = (g_menu_sel + 1) % g_menu_count;
                    }
                    if (kDown & (KEY_UP | KEY_LEFT)) {
                        g_menu_sel = (g_menu_sel + g_menu_count - 1) % g_menu_count;
                    }
                    bool activate = false;
                    if (kDown & KEY_A) activate = true;
                    if (kDown & KEY_TOUCH) {
                        touchPosition touch;
                        hidTouchRead(&touch);
                        int row = ((int)touch.py - MENU_LIST_Y) / MENU_ROW_H;
                        int top = menu_top_row();
                        if ((int)touch.py >= MENU_LIST_Y &&
                            touch.px >= MENU_LIST_X && touch.px < BOT_W - MENU_LIST_X &&
                            row >= 0 && row < MENU_VISIBLE_ROWS &&
                            top + row < g_menu_count) {
                            g_menu_sel = top + row;
                            activate = true;
                        }
                    }
                    if (activate) menu_activate(now);
                }

                if (g_prev_sheet && g_fade_ms > 0 && (int)(now - g_fade_start) >= g_fade_ms) {
                    free_sheet_safe(g_prev_sheet);
                    g_prev_sheet = NULL;
                }
            }
            }
            if (g_request_quit) quit = true;
        }

        if (!quit && !g_sys_open && !g_in_main_menu) maybe_autosave(now);
        if (!quit) frame_prefetch_poll();
        u64 draw_now = g_sys_open ? g_sys_opened_at : now;
        if (!quit) animation_update(draw_now, now);
        bool fading = g_prev_sheet && g_fade_ms > 0 &&
                      (int)(draw_now - g_fade_start) < g_fade_ms;
        bool typing = (g_mode == MODE_TEXT && g_revealed < g_text_total_chars);
        int blink = (g_mode == MODE_TEXT && g_revealed >= g_text_total_chars)
                        ? (int)((draw_now / 350) % 2) : 0;
        int revealed_state = (g_mode == MODE_TEXT) ? g_revealed : -1;
        bool toast_active = g_toast[0] && draw_now < g_toast_until;
        if (kDown != 0 ||
            (int)g_mode != g_top_last_mode ||
            g_cur_frame != g_top_last_frame ||
            revealed_state != g_top_last_revealed ||
            blink != g_top_last_blink ||
            toast_active != g_top_last_toast ||
            g_sys_open != g_top_last_sys ||
            fading != g_top_last_fading) {
            g_top_redraw = 2;
        }
        bool top_force = !g_sys_open && (g_in_main_menu || g_mode == MODE_MINI ||
                                         fading || typing || g_frame_fx[0] != 0 ||
                                         g_anim_count > 1);
        if (top_force || g_top_redraw > 0) {
            draw_top_screen(top, draw_now);
            if (!top_force && g_top_redraw > 0) g_top_redraw--;
        }
        g_top_last_mode = (int)g_mode;
        g_top_last_frame = g_cur_frame;
        g_top_last_revealed = revealed_state;
        g_top_last_blink = blink;
        g_top_last_toast = toast_active;
        g_top_last_sys = g_sys_open;
        g_top_last_fading = fading;

        bool bottom_changed = kDown != 0 ||
            (int)g_mode != g_bottom_last_mode ||
            g_skip_held != g_bottom_last_skip ||
            g_in_main_menu != g_bottom_last_main ||
            g_sys_open != g_bottom_last_sys ||
            g_history_count != g_bottom_last_hist;
        if (bottom_changed) g_bottom_redraw = 2;
        if (g_mode == MODE_MINI || g_bottom_redraw > 0) {
            draw_bottom_screen(bottom, draw_now);
            if (g_mode != MODE_MINI && g_bottom_redraw > 0) g_bottom_redraw--;
        }
        g_bottom_last_mode = (int)g_mode;
        g_bottom_last_skip = g_skip_held;
        g_bottom_last_main = g_in_main_menu;
        g_bottom_last_sys = g_sys_open;
        g_bottom_last_hist = g_history_count;
        C3D_FrameEnd(0);
        if (quit) break;
    }

    // Даём GPU завершить последний кадр до освобождения текстур.
    C3D_FrameSync();
    if (g_ndsp_ok) {
        audio_exit();
        ndspExit();
    }
    autosave_shutdown();
    frame_prefetch_shutdown();
    mini_free_assets();
    free_frames();
    if (g_frame_tmp_buf) { free(g_frame_tmp_buf); g_frame_tmp_buf = NULL; }
    free_ui_assets();
    if (g_font_sheet) free_sheet_safe(g_font_sheet);
    free(g_events);
    free(g_film_buf);
    g_events = NULL;
    g_film_buf = NULL;
    C2D_Fini();
    C3D_Fini();
    gfxExit();
    romfsExit();
    return 0;
}
