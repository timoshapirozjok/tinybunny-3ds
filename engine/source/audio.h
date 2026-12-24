#pragma once

// Потоковый OGG-плеер для NDSP (libvorbisidec / tremor).
void audio_init(void);
void audio_exit(void);
void audio_play(const char *channel, const char *relpath, int loop);
void audio_stop(const char *channel);
void audio_stop_all(void);
void audio_queue(const char *channel, const char *relpath);
void audio_set_volume(float v);
