#pragma once

// Общий мьютекс для всех обращений к SD/файлам: newlib stdio и SD-контроллер
// на Old 3DS плохо переносят одновременное чтение из нескольких потоков.
void io_lock_init(void);
void io_lock(void);
void io_unlock(void);

// Отдельный мьютекс для linearAlloc/linearFree и C2D-текстур: в libctru
// аллокатор линейной памяти не потокобезопасен.
void mem_lock_init(void);
void mem_lock(void);
void mem_unlock(void);
