/* Platform core: boot, frame pacing, console model / memory mode. */
#pragma once
#include <stdbool.h>
#include <stdint.h>

/* Implemented by the game (source/game) or by the model viewer (tools/modelview). */
void app_init(void);
/* One 60 Hz simulation tick; `render` is true on the tick whose output is presented. */
void app_tick(bool render);
void app_exit(void);

bool sys_is_new3ds(void);
/* True when running as the installed CIA (not the .3dsx). */
bool sys_is_cia(void);
/* Application memory region in bytes. The CIA gets 64 MB on Old 3DS and 178 MB on New 3DS
 * (meta/app.rsf); a .3dsx gets what its launcher has. */
uint32_t sys_app_mem(void);
/* Target frames per second: 60 on New 3DS, 30 on Old 3DS (simulation stays at 60 Hz). */
int sys_render_hz(void);
/* Milliseconds since boot. */
uint32_t sys_ms(void);
/* Ask the main loop to quit (returns to HOME Menu / hbmenu). */
void sys_quit(void);
/* Debug log to sdmc:/PixelRacing_debug.txt (CIA) or sdmc:/3ds/PixelRacing_debug.txt (.3dsx),
 * time-stamped; the previous run is kept as PixelRacing_debug_prev.txt. Off unless
 * sdmc:/3ds/PixelRacing3D/config.txt says "debug_log 1"; `make DEBUG=0` builds it out. */
void sys_log(const char *fmt, ...) __attribute__((format(printf, 1, 2)));
/* Names what the main loop is doing right now ("game", "render", ...). A watchdog thread logs
 * it if the main loop stops advancing, so a freeze on hardware can be placed. */
void sys_stage(const char *what);
/* True when the debug log is on (config.txt); the debug-only test hooks check it too. */
bool sys_debug(void);

/* What heapcfg.c had to share out at boot (avail) and what the linear and malloc heaps got, in
 * bytes; linear_tries counts the attempts at the linear heap. */
typedef struct {
    uint32_t avail, linear, heap, linear_tries;
} HeapInfo;
extern HeapInfo g_heap_info;
