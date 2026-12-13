#define _POSIX_C_SOURCE 200809L
/* probe - test-only Vibe micro-app exercising runner guards (timeout, memory, data dir, escaping). */
#include "vibe_app.h"
#include <time.h>

static int act_echo(vibe_ctx *c) {
    char s[1024];
    if (vibe_arg_str(c, "text", NULL, s, sizeof s)) return 1;
    vibe_obj_begin(&c->res); vibe_kv_str(&c->res, "text", s); vibe_kv_int(&c->res, "len", (long long)strlen(s)); vibe_obj_end(&c->res);
    vibe_ui_text(c, s);
    return 0;
}
static int act_sleep(vibe_ctx *c) {
    long long ms;
    struct timespec ts;
    if (vibe_arg_int(c, "ms", 100, 0, 600000, &ms)) return 1;
    ts.tv_sec = (time_t)(ms / 1000); ts.tv_nsec = (long)(ms % 1000) * 1000000L;
    nanosleep(&ts, NULL);
    vibe_obj_begin(&c->res); vibe_kv_int(&c->res, "slept_ms", ms); vibe_obj_end(&c->res);
    return 0;
}
static int act_spin(vibe_ctx *c) {
    long long ms;
    volatile unsigned long long x = 0;
    struct timespec a, b;
    if (vibe_arg_int(c, "ms", 100, 0, 600000, &ms)) return 1;
    clock_gettime(CLOCK_MONOTONIC, &a);
    do { x += 1; clock_gettime(CLOCK_MONOTONIC, &b); }
    while ((b.tv_sec - a.tv_sec) * 1000 + (b.tv_nsec - a.tv_nsec) / 1000000 < ms);
    vibe_obj_begin(&c->res); vibe_kv_int(&c->res, "spun_ms", ms); vibe_obj_end(&c->res);
    return 0;
}
static int act_alloc(vibe_ctx *c) {
    long long mb;
    char *p;
    if (vibe_arg_int(c, "mb", 1, 1, 8192, &mb)) return 1;
    p = (char *)malloc((size_t)mb << 20);
    if (!p) return vibe_fail(c, "out of memory");
    { /* touch every page through a volatile pointer: clang/zig would otherwise delete an unused malloc+memset+free */
        volatile char *v = p;
        size_t i, n = (size_t)mb << 20;
        unsigned long long sum = 0;
        for (i = 0; i < n; i += 4096) { v[i] = (char)(i >> 12); sum += (unsigned char)v[i]; }
        free(p);
        vibe_obj_begin(&c->res); vibe_kv_int(&c->res, "allocated_mb", mb); vibe_kv_u64(&c->res, "checksum", sum); vibe_obj_end(&c->res);
    }
    return 0;
}
static int act_datadir(vibe_ctx *c) {
    char path[600], val[200], got[200] = "";
    FILE *f;
    int write = 0;
    vibe_arg_bool(c, "write", 0, &write);
    vibe_arg_str(c, "value", "none", val, sizeof val);
    if (!c->data_dir[0]) return vibe_fail(c, "VIBE_DATA_DIR not set");
    snprintf(path, sizeof path, "%s/marker.txt", c->data_dir);
    if (write) { f = fopen(path, "w"); if (!f) return vibe_fail(c, "cannot write data dir"); fputs(val, f); fclose(f); }
    f = fopen(path, "r");
    if (f) { if (!fgets(got, sizeof got, f)) got[0] = 0; fclose(f); }
    vibe_obj_begin(&c->res); vibe_kv_str(&c->res, "data_dir", c->data_dir); vibe_kv_bool(&c->res, "marker_exists", f != NULL); vibe_kv_str(&c->res, "marker", got);
    {   char cwd[512]; vibe_kv_str(&c->res, "cwd", getcwd(cwd, sizeof cwd) ? cwd : ""); }
    vibe_obj_end(&c->res);
    return 0;
}
static int act_getenv(vibe_ctx *c) {
    char name[64];
    const char *v;
    if (vibe_arg_str(c, "name", NULL, name, sizeof name)) return 1;
    v = getenv(name);
    vibe_obj_begin(&c->res); vibe_kv_str(&c->res, "name", name); vibe_kv_bool(&c->res, "set", v != NULL); vibe_kv_str(&c->res, "value", v ? v : ""); vibe_obj_end(&c->res);
    return 0;
}
static int act_big(vibe_ctx *c) {
    long long kb, i;
    if (vibe_arg_int(c, "kb", 1, 1, 900, &kb)) return 1;
    vibe_obj_begin(&c->res); vibe_key(&c->res, "data"); vibe_sep(&c->res); vibe_sb_raw(&c->res, "\"");
    for (i = 0; i < kb * 1024; i++) vibe_sb_raw(&c->res, "x");
    vibe_sb_raw(&c->res, "\""); vibe_obj_end(&c->res);
    return 0;
}
static int act_crash(vibe_ctx *c) { (void)c; abort(); return 0; }
static int act_fail(vibe_ctx *c) { return vibe_fail(c, "intentional failure with \"quotes\" and a\nnewline"); }

static const vibe_app APP = {"probe", "Probe", "0.1.0", "Test-only app for runner guards."};
static const vibe_action ACTIONS[] = {
    {"echo", "Echo a string", "text:str!", act_echo},
    {"sleep", "Sleep for ms milliseconds", "ms:int[0..600000]=100", act_sleep},
    {"spin", "Busy loop for ms milliseconds", "ms:int[0..600000]=100", act_spin},
    {"alloc", "Allocate and touch mb megabytes", "mb:int[1..8192]=1", act_alloc},
    {"datadir", "Read/write marker in VIBE_DATA_DIR", "write:bool=false value:str=none", act_datadir},
    {"getenv", "Read an environment variable", "name:str!", act_getenv},
    {"big", "Return a string of kb kilobytes", "kb:int[1..900]=1", act_big},
    {"crash", "abort()", "", act_crash},
    {"fail", "Return an error", "", act_fail},
};
VIBE_MAIN(APP, ACTIONS)
