/* vibe_app.h - single-header micro-app contract for Vibe OS ("vibe-app/1").
 * C99, libc only, LF-only. Include it once in main.c, implement handlers, call vibe_main().
 *
 * CLI contract (every Vibe C app gets this for free from vibe_main):
 *   app --vibe-manifest                 -> compact JSON metadata + actions
 *   app --vibe-health                   -> {"ok":true,"status":"ready"}
 *   app --vibe-call <action> [--args J] -> reads JSON object from --args or stdin (empty = {})
 *                                          stdout: {"ok":true,"result":...,"ui":{"blocks":[...]}}
 *                                              or  {"ok":false,"error":"..."}
 * Exit codes: 0 ok | 1 handler error | 2 usage/unknown action | 3 invalid/oversized args.
 * Environment: VIBE_DATA_DIR = private writable directory of the app (may be unset).
 *
 * JSON builders keep no state: a comma is inserted automatically unless the buffer
 * ends in one of { [ : ,  so values can simply be appended in order.
 */
#ifndef VIBE_APP_H
#define VIBE_APP_H

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdarg.h>
#include <errno.h>
#include <limits.h>
#if !defined(_WIN32)
#include <unistd.h>
#endif

#define VIBE_SCHEMA "vibe-app/1"
#define VIBE_ARGS_MAX (64 * 1024)
#define VIBE_OUT_MAX (1024 * 1024)
#define VIBE_REQ LLONG_MIN /* pass as default to make an argument required */

#if defined(__GNUC__)
#define VIBE_API static __attribute__((unused))
#else
#define VIBE_API static
#endif

/* ---------------------------------------------------------------- string builder */
typedef struct { char *p; size_t len, cap; int oom; } vibe_sb;

VIBE_API void vibe_sb_init(vibe_sb *b) { b->p = NULL; b->len = b->cap = 0; b->oom = 0; }
VIBE_API void vibe_sb_free(vibe_sb *b) { free(b->p); vibe_sb_init(b); }
VIBE_API int vibe_sb_grow(vibe_sb *b, size_t extra) {
    size_t need = b->len + extra + 1, nc;
    char *np;
    if (b->oom) return 0;
    if (need > VIBE_OUT_MAX) { b->oom = 1; return 0; }
    if (need <= b->cap) return 1;
    nc = b->cap ? b->cap : 256;
    while (nc < need) nc *= 2;
    np = (char *)realloc(b->p, nc);
    if (!np) { b->oom = 1; return 0; }
    b->p = np; b->cap = nc;
    return 1;
}
VIBE_API void vibe_sb_rawn(vibe_sb *b, const char *s, size_t n) {
    if (!vibe_sb_grow(b, n)) return;
    memcpy(b->p + b->len, s, n); b->len += n; b->p[b->len] = 0;
}
VIBE_API void vibe_sb_raw(vibe_sb *b, const char *s) { vibe_sb_rawn(b, s, strlen(s)); }
VIBE_API void vibe_sb_fmt(vibe_sb *b, const char *fmt, ...) {
    char tmp[512];
    va_list ap;
    int n;
    va_start(ap, fmt); n = vsnprintf(tmp, sizeof tmp, fmt, ap); va_end(ap);
    if (n < 0) return;
    if ((size_t)n < sizeof tmp) { vibe_sb_rawn(b, tmp, (size_t)n); return; }
    if (!vibe_sb_grow(b, (size_t)n)) return;
    va_start(ap, fmt); vsnprintf(b->p + b->len, (size_t)n + 1, fmt, ap); va_end(ap);
    b->len += (size_t)n;
}
VIBE_API const char *vibe_sb_cstr(vibe_sb *b) { return b->p ? b->p : ""; }

/* ---------------------------------------------------------------- JSON writing */
VIBE_API void vibe_sep(vibe_sb *b) {
    char c;
    if (!b->len) return;
    c = b->p[b->len - 1];
    if (c != '{' && c != '[' && c != ':' && c != ',') vibe_sb_rawn(b, ",", 1);
}
/* Appends s as a quoted JSON string; escapes control chars, replaces invalid UTF-8 by U+FFFD. */
VIBE_API void vibe_sb_jstr(vibe_sb *b, const char *s) {
    const unsigned char *p = (const unsigned char *)s;
    vibe_sb_rawn(b, "\"", 1);
    while (*p) {
        unsigned char c = *p;
        if (c == '"') { vibe_sb_rawn(b, "\\\"", 2); p++; }
        else if (c == '\\') { vibe_sb_rawn(b, "\\\\", 2); p++; }
        else if (c == '\n') { vibe_sb_rawn(b, "\\n", 2); p++; }
        else if (c == '\r') { vibe_sb_rawn(b, "\\r", 2); p++; }
        else if (c == '\t') { vibe_sb_rawn(b, "\\t", 2); p++; }
        else if (c < 0x20 || c == 0x7f) { vibe_sb_fmt(b, "\\u%04x", c); p++; }
        else if (c < 0x80) { vibe_sb_rawn(b, (const char *)p, 1); p++; }
        else {
            int n = (c >= 0xF0 && c < 0xF5) ? 3 : (c >= 0xE0) ? 2 : (c >= 0xC2 && c < 0xE0) ? 1 : 0, i, ok = n > 0;
            unsigned long cp = n == 1 ? (c & 0x1Fu) : n == 2 ? (c & 0x0Fu) : (c & 0x07u);
            if (c >= 0xF5) ok = 0;
            for (i = 1; ok && i <= n; i++) {
                if ((p[i] & 0xC0) != 0x80) ok = 0; else cp = (cp << 6) | (p[i] & 0x3Fu);
            }
            if (ok && ((n == 2 && cp < 0x800) || (n == 3 && (cp < 0x10000 || cp > 0x10FFFF)) || (cp >= 0xD800 && cp <= 0xDFFF))) ok = 0;
            if (ok) { vibe_sb_rawn(b, (const char *)p, (size_t)n + 1); p += n + 1; }
            else { vibe_sb_raw(b, "\xEF\xBF\xBD"); p++; }
        }
    }
    vibe_sb_rawn(b, "\"", 1);
}
VIBE_API void vibe_obj_begin(vibe_sb *b) { vibe_sep(b); vibe_sb_rawn(b, "{", 1); }
VIBE_API void vibe_obj_end(vibe_sb *b) { vibe_sb_rawn(b, "}", 1); }
VIBE_API void vibe_arr_begin(vibe_sb *b) { vibe_sep(b); vibe_sb_rawn(b, "[", 1); }
VIBE_API void vibe_arr_end(vibe_sb *b) { vibe_sb_rawn(b, "]", 1); }
VIBE_API void vibe_key(vibe_sb *b, const char *k) { vibe_sep(b); vibe_sb_jstr(b, k); vibe_sb_rawn(b, ":", 1); }
/* values (usable in arrays, or right after vibe_key) */
VIBE_API void vibe_v_int(vibe_sb *b, long long v) { vibe_sep(b); vibe_sb_fmt(b, "%lld", v); }
VIBE_API void vibe_v_u64(vibe_sb *b, unsigned long long v) { vibe_sep(b); vibe_sb_fmt(b, "%llu", v); }
VIBE_API void vibe_v_dbl(vibe_sb *b, double v) {
    vibe_sep(b);
    if (v != v || v > 1.7e308 || v < -1.7e308) vibe_sb_raw(b, "null"); else vibe_sb_fmt(b, "%.15g", v);
}
VIBE_API void vibe_v_bool(vibe_sb *b, int v) { vibe_sep(b); vibe_sb_raw(b, v ? "true" : "false"); }
VIBE_API void vibe_v_null(vibe_sb *b) { vibe_sep(b); vibe_sb_raw(b, "null"); }
VIBE_API void vibe_v_str(vibe_sb *b, const char *s) { vibe_sep(b); vibe_sb_jstr(b, s ? s : ""); }
VIBE_API void vibe_v_raw(vibe_sb *b, const char *json) { vibe_sep(b); vibe_sb_raw(b, json); }
/* "key":value shortcuts for objects */
VIBE_API void vibe_kv_int(vibe_sb *b, const char *k, long long v) { vibe_key(b, k); vibe_v_int(b, v); }
VIBE_API void vibe_kv_u64(vibe_sb *b, const char *k, unsigned long long v) { vibe_key(b, k); vibe_v_u64(b, v); }
VIBE_API void vibe_kv_dbl(vibe_sb *b, const char *k, double v) { vibe_key(b, k); vibe_v_dbl(b, v); }
VIBE_API void vibe_kv_bool(vibe_sb *b, const char *k, int v) { vibe_key(b, k); vibe_v_bool(b, v); }
VIBE_API void vibe_kv_str(vibe_sb *b, const char *k, const char *v) { vibe_key(b, k); vibe_v_str(b, v); }
VIBE_API void vibe_kv_raw(vibe_sb *b, const char *k, const char *j) { vibe_key(b, k); vibe_v_raw(b, j); }

/* ---------------------------------------------------------------- JSON reading */
VIBE_API const char *vibe__ws(const char *p) {
    while (*p == ' ' || *p == '\t' || *p == '\n' || *p == '\r') p++;
    return p;
}
VIBE_API const char *vibe__skip_str(const char *p) { /* p at opening quote; returns just after the closing quote or NULL */
    p++;
    while (*p) {
        if (*p == '"') return p + 1;
        if (*p == '\\') {
            if (p[1] == 'u') {
                int i;
                for (i = 2; i < 6; i++) {
                    char h = p[i];
                    if (!((h >= '0' && h <= '9') || (h >= 'a' && h <= 'f') || (h >= 'A' && h <= 'F'))) return NULL;
                }
                p += 6; continue;
            }
            if (!p[1] || !strchr("\"\\/bfnrt", p[1])) return NULL;
            p += 2; continue;
        }
        if ((unsigned char)*p < 0x20) return NULL;
        p++;
    }
    return NULL;
}
VIBE_API const char *vibe__skip_val(const char *p, int depth) { /* validating skip of one JSON value */
    p = vibe__ws(p);
    if (depth > 32) return NULL;
    if (*p == '"') return vibe__skip_str(p);
    if (*p == '{' || *p == '[') {
        char close = *p == '{' ? '}' : ']';
        int obj = *p == '{';
        p = vibe__ws(p + 1);
        if (*p == close) return p + 1;
        for (;;) {
            p = vibe__ws(p);
            if (obj) {
                if (*p != '"') return NULL;
                p = vibe__skip_str(p); if (!p) return NULL;
                p = vibe__ws(p); if (*p != ':') return NULL;
                p++;
            }
            p = vibe__skip_val(p, depth + 1); if (!p) return NULL;
            p = vibe__ws(p);
            if (*p == ',') { p++; continue; }
            if (*p == close) return p + 1;
            return NULL;
        }
    }
    if (!strncmp(p, "true", 4)) return p + 4;
    if (!strncmp(p, "false", 5)) return p + 5;
    if (!strncmp(p, "null", 4)) return p + 4;
    if (*p == '-') p++;
    if (*p < '0' || *p > '9') return NULL;
    if (*p == '0') p++; else while (*p >= '0' && *p <= '9') p++;
    if (*p == '.') { p++; if (*p < '0' || *p > '9') return NULL; while (*p >= '0' && *p <= '9') p++; }
    if (*p == 'e' || *p == 'E') {
        p++; if (*p == '+' || *p == '-') p++;
        if (*p < '0' || *p > '9') return NULL;
        while (*p >= '0' && *p <= '9') p++;
    }
    return p;
}
/* 1 if s is exactly one valid JSON value */
VIBE_API int vibe_json_valid(const char *s) {
    const char *p = vibe__skip_val(s, 0);
    return p && *vibe__ws(p) == 0;
}
/* Finds the top-level key in a JSON object; returns pointer to its value or NULL. */
VIBE_API const char *vibe_json_find(const char *json, const char *key) {
    const char *p = vibe__ws(json);
    size_t kl = strlen(key);
    if (*p != '{') return NULL;
    p = vibe__ws(p + 1);
    while (*p == '"') {
        const char *ks = p + 1, *ke = vibe__skip_str(p), *v;
        if (!ke) return NULL;
        p = vibe__ws(ke);
        if (*p != ':') return NULL;
        v = vibe__ws(p + 1);
        if ((size_t)(ke - 1 - ks) == kl && !memcmp(ks, key, kl)) return v;
        p = vibe__skip_val(v, 1); if (!p) return NULL;
        p = vibe__ws(p);
        if (*p == ',') p = vibe__ws(p + 1); else break;
    }
    return NULL;
}
/* All getters: 1 = found and valid, 0 = key absent (or null), -1 = wrong type / out of range / too long. */
VIBE_API int vibe_json_get_raw(const char *json, const char *key, const char **start, size_t *len) {
    const char *v = vibe_json_find(json, key), *e;
    if (!v) return 0;
    e = vibe__skip_val(v, 1);
    if (!e) return -1;
    if (!strncmp(v, "null", 4)) return 0;
    *start = v; *len = (size_t)(e - v);
    return 1;
}
VIBE_API int vibe_json_get_int(const char *json, const char *key, long long *out) {
    const char *v = vibe_json_find(json, key), *q;
    char *end;
    long long r;
    if (!v) return 0;
    if (!strncmp(v, "null", 4)) return 0;
    q = (*v == '"') ? v + 1 : v; /* a quoted integer such as "42" is accepted too */
    if (*q != '-' && (*q < '0' || *q > '9')) return -1;
    errno = 0;
    r = strtoll(q, &end, 10);
    if (errno || end == q) return -1;
    if (*v == '"') { if (*end != '"') return -1; }
    else if (*end == '.' || *end == 'e' || *end == 'E') return -1;
    *out = r;
    return 1;
}
VIBE_API int vibe_json_get_dbl(const char *json, const char *key, double *out) {
    const char *v = vibe_json_find(json, key), *q;
    char *end;
    double r;
    if (!v) return 0;
    if (!strncmp(v, "null", 4)) return 0;
    q = (*v == '"') ? v + 1 : v;
    if (*q != '-' && (*q < '0' || *q > '9')) return -1;
    r = strtod(q, &end);
    if (end == q || (*v == '"' && *end != '"')) return -1;
    *out = r;
    return 1;
}
VIBE_API int vibe_json_get_bool(const char *json, const char *key, int *out) {
    const char *v = vibe_json_find(json, key);
    if (!v) return 0;
    if (!strncmp(v, "true", 4)) { *out = 1; return 1; }
    if (!strncmp(v, "false", 5)) { *out = 0; return 1; }
    if (!strncmp(v, "null", 4)) return 0;
    return -1;
}
VIBE_API int vibe__hex4(const char *p, unsigned *out) {
    unsigned v = 0;
    int i;
    for (i = 0; i < 4; i++) {
        char h = p[i];
        v <<= 4;
        if (h >= '0' && h <= '9') v |= (unsigned)(h - '0');
        else if (h >= 'a' && h <= 'f') v |= (unsigned)(h - 'a' + 10);
        else if (h >= 'A' && h <= 'F') v |= (unsigned)(h - 'A' + 10);
        else return 0;
    }
    *out = v;
    return 1;
}
/* Decodes the JSON string (escapes, \uXXXX, surrogate pairs) into buf as UTF-8. -1 if too long. */
VIBE_API int vibe_json_get_str(const char *json, const char *key, char *buf, size_t cap) {
    const char *p = vibe_json_find(json, key);
    size_t n = 0;
    if (!p) return 0;
    if (!strncmp(p, "null", 4)) return 0;
    if (*p != '"' || cap == 0) return -1;
    p++;
    while (*p && *p != '"') {
        unsigned cp = 0, lo = 0;
        char tmp[4];
        size_t tl = 0, i;
        if (*p == '\\') {
            char e = p[1];
            p += 2;
            if (e == 'n') cp = '\n'; else if (e == 't') cp = '\t'; else if (e == 'r') cp = '\r';
            else if (e == 'b') cp = '\b'; else if (e == 'f') cp = '\f';
            else if (e == 'u') {
                if (!vibe__hex4(p, &cp)) return -1;
                p += 4;
                if (cp >= 0xD800 && cp < 0xDC00 && p[0] == '\\' && p[1] == 'u' && vibe__hex4(p + 2, &lo) && lo >= 0xDC00 && lo < 0xE000) {
                    cp = 0x10000 + ((cp - 0xD800) << 10) + (lo - 0xDC00); p += 6;
                } else if (cp >= 0xD800 && cp < 0xE000) cp = 0xFFFD;
            } else cp = (unsigned char)e; /* \" \\ \/ */
            if (cp < 0x80) tmp[tl++] = (char)cp;
            else if (cp < 0x800) { tmp[tl++] = (char)(0xC0 | (cp >> 6)); tmp[tl++] = (char)(0x80 | (cp & 0x3F)); }
            else if (cp < 0x10000) { tmp[tl++] = (char)(0xE0 | (cp >> 12)); tmp[tl++] = (char)(0x80 | ((cp >> 6) & 0x3F)); tmp[tl++] = (char)(0x80 | (cp & 0x3F)); }
            else { tmp[tl++] = (char)(0xF0 | (cp >> 18)); tmp[tl++] = (char)(0x80 | ((cp >> 12) & 0x3F)); tmp[tl++] = (char)(0x80 | ((cp >> 6) & 0x3F)); tmp[tl++] = (char)(0x80 | (cp & 0x3F)); }
        } else { tmp[0] = *p++; tl = 1; }
        if (n + tl + 1 > cap) return -1;
        for (i = 0; i < tl; i++) buf[n++] = tmp[i];
    }
    if (*p != '"') return -1;
    buf[n] = 0;
    return 1;
}

/* ---------------------------------------------------------------- app description */
typedef struct vibe_ctx {
    const char *args;      /* the call arguments: always a valid JSON object text ("{}" when none) */
    const char *data_dir;  /* VIBE_DATA_DIR or "" */
    vibe_sb res;           /* handler writes ONE JSON value here (object recommended) */
    vibe_sb ui;            /* handler appends ui blocks here via vibe_ui_* */
    char err[256];
} vibe_ctx;

typedef int (*vibe_handler)(vibe_ctx *c); /* return 0 = ok, nonzero = failed (use vibe_fail) */

typedef struct {
    const char *name;     /* [a-z][a-z0-9_]{0,31} */
    const char *title;    /* short human description */
    const char *params;   /* param DSL, see below; "" or NULL = no params */
    vibe_handler fn;
} vibe_action;

typedef struct { const char *id, *name, *version, *description; } vibe_app;

/* Param DSL: space separated  name:type[min..max]=default!   type = int|num|str|bool
 *   "n:int[2..1000000]=97!"   required int 2..1000000, default 97 (the form pre-fills it)
 *   "label:str=hello limit:int[1..100]=10"                                                */
VIBE_API int vibe_fail(vibe_ctx *c, const char *fmt, ...) {
    va_list ap;
    va_start(ap, fmt); vsnprintf(c->err, sizeof c->err, fmt, ap); va_end(ap);
    return 1;
}
VIBE_API void vibe__emit_params(vibe_sb *b, const char *dsl) {
    const char *p = dsl ? dsl : "";
    vibe_arr_begin(b);
    for (;;) {
        char name[48], type[8], mn[32], mx[32], def[96];
        size_t n;
        int req = 0, hasr = 0;
        while (*p == ' ') p++;
        if (!*p) break;
        n = 0; while (*p && *p != ':' && *p != ' ' && n < sizeof name - 1) name[n++] = *p++;
        name[n] = 0; type[0] = mn[0] = mx[0] = def[0] = 0;
        if (*p == ':') {
            p++; n = 0;
            while (*p && *p != '[' && *p != '=' && *p != '!' && *p != ' ' && n < sizeof type - 1) type[n++] = *p++;
            type[n] = 0;
        }
        if (*p == '[') {
            p++; n = 0; while (*p && *p != '.' && *p != ']' && n < sizeof mn - 1) mn[n++] = *p++;
            mn[n] = 0;
            if (p[0] == '.' && p[1] == '.') p += 2;
            n = 0; while (*p && *p != ']' && n < sizeof mx - 1) mx[n++] = *p++;
            mx[n] = 0;
            if (*p == ']') p++;
            hasr = 1;
        }
        if (*p == '=') { p++; n = 0; while (*p && *p != '!' && *p != ' ' && n < sizeof def - 1) def[n++] = *p++; def[n] = 0; }
        if (*p == '!') { req = 1; p++; }
        if (!type[0]) strcpy(type, "str");
        vibe_obj_begin(b);
        vibe_kv_str(b, "name", name); vibe_kv_str(b, "type", type);
        if (req) vibe_kv_bool(b, "required", 1);
        if (hasr && mn[0]) vibe_kv_raw(b, "min", mn);
        if (hasr && mx[0]) vibe_kv_raw(b, "max", mx);
        if (def[0]) {
            if (!strcmp(type, "int") || !strcmp(type, "num") || !strcmp(type, "bool")) vibe_kv_raw(b, "default", def);
            else vibe_kv_str(b, "default", def);
        }
        vibe_obj_end(b);
    }
    vibe_arr_end(b);
}
VIBE_API void vibe__emit_manifest(vibe_sb *b, const vibe_app *a, const vibe_action *acts, int n) {
    int i;
    vibe_obj_begin(b);
    vibe_kv_str(b, "schema", VIBE_SCHEMA); vibe_kv_str(b, "id", a->id); vibe_kv_str(b, "name", a->name);
    vibe_kv_str(b, "version", a->version); vibe_kv_str(b, "description", a->description);
    vibe_key(b, "actions"); vibe_arr_begin(b);
    for (i = 0; i < n; i++) {
        vibe_obj_begin(b);
        vibe_kv_str(b, "name", acts[i].name); vibe_kv_str(b, "title", acts[i].title);
        vibe_key(b, "params"); vibe__emit_params(b, acts[i].params);
        vibe_obj_end(b);
    }
    vibe_arr_end(b); vibe_obj_end(b);
}

/* ---------------------------------------------------------------- argument helpers (set c->err on failure, return 1) */
VIBE_API int vibe_arg_int(vibe_ctx *c, const char *key, long long def, long long lo, long long hi, long long *out) {
    int r = vibe_json_get_int(c->args, key, out);
    if (r < 0) return vibe_fail(c, "'%s' must be an integer", key);
    if (r == 0) {
        if (def == VIBE_REQ) return vibe_fail(c, "missing required argument '%s'", key);
        *out = def;
    }
    if (*out < lo || *out > hi) return vibe_fail(c, "'%s' must be between %lld and %lld", key, lo, hi);
    return 0;
}
VIBE_API int vibe_arg_dbl(vibe_ctx *c, const char *key, double def, int required, double *out) {
    int r = vibe_json_get_dbl(c->args, key, out);
    if (r < 0) return vibe_fail(c, "'%s' must be a number", key);
    if (r == 0) { if (required) return vibe_fail(c, "missing required argument '%s'", key); *out = def; }
    return 0;
}
VIBE_API int vibe_arg_bool(vibe_ctx *c, const char *key, int def, int *out) {
    int r = vibe_json_get_bool(c->args, key, out);
    if (r < 0) return vibe_fail(c, "'%s' must be true or false", key);
    if (r == 0) *out = def;
    return 0;
}
/* def == NULL makes the argument required */
VIBE_API int vibe_arg_str(vibe_ctx *c, const char *key, const char *def, char *buf, size_t cap) {
    int r = vibe_json_get_str(c->args, key, buf, cap);
    if (r < 0) return vibe_fail(c, "'%s' must be a string of at most %lu bytes", key, (unsigned long)cap - 1);
    if (r == 0) {
        if (!def) return vibe_fail(c, "missing required argument '%s'", key);
        snprintf(buf, cap, "%s", def);
    }
    return 0;
}

/* ---------------------------------------------------------------- declarative UI blocks (render-only, no GUI linking)
 * ui = {"blocks":[ {"type":"heading","text":..} | {"type":"text","text":..}
 *                | {"type":"metrics","items":[{"label":..,"value":..,"unit":..}]}
 *                | {"type":"table","columns":[..],"rows":[[..],..]}
 *                | {"type":"form","action":..,"submit":..,"fields":[param descriptors]} ] }
 */
VIBE_API void vibe_ui_heading(vibe_ctx *c, const char *t) { vibe_obj_begin(&c->ui); vibe_kv_str(&c->ui, "type", "heading"); vibe_kv_str(&c->ui, "text", t); vibe_obj_end(&c->ui); }
VIBE_API void vibe_ui_text(vibe_ctx *c, const char *t) { vibe_obj_begin(&c->ui); vibe_kv_str(&c->ui, "type", "text"); vibe_kv_str(&c->ui, "text", t); vibe_obj_end(&c->ui); }
VIBE_API void vibe_ui_metrics_begin(vibe_ctx *c) { vibe_obj_begin(&c->ui); vibe_kv_str(&c->ui, "type", "metrics"); vibe_key(&c->ui, "items"); vibe_arr_begin(&c->ui); }
VIBE_API void vibe_ui_metric_str(vibe_ctx *c, const char *label, const char *value, const char *unit) {
    vibe_obj_begin(&c->ui); vibe_kv_str(&c->ui, "label", label); vibe_kv_str(&c->ui, "value", value);
    if (unit) vibe_kv_str(&c->ui, "unit", unit);
    vibe_obj_end(&c->ui);
}
VIBE_API void vibe_ui_metric_int(vibe_ctx *c, const char *label, long long value, const char *unit) {
    vibe_obj_begin(&c->ui); vibe_kv_str(&c->ui, "label", label); vibe_kv_int(&c->ui, "value", value);
    if (unit) vibe_kv_str(&c->ui, "unit", unit);
    vibe_obj_end(&c->ui);
}
VIBE_API void vibe_ui_metric_dbl(vibe_ctx *c, const char *label, double value, const char *unit) {
    vibe_obj_begin(&c->ui); vibe_kv_str(&c->ui, "label", label); vibe_kv_dbl(&c->ui, "value", value);
    if (unit) vibe_kv_str(&c->ui, "unit", unit);
    vibe_obj_end(&c->ui);
}
VIBE_API void vibe_ui_metrics_end(vibe_ctx *c) { vibe_arr_end(&c->ui); vibe_obj_end(&c->ui); }
/* column names, terminated by NULL */
VIBE_API void vibe_ui_table_begin(vibe_ctx *c, ...) {
    va_list ap;
    const char *col;
    vibe_obj_begin(&c->ui); vibe_kv_str(&c->ui, "type", "table"); vibe_key(&c->ui, "columns"); vibe_arr_begin(&c->ui);
    va_start(ap, c);
    while ((col = va_arg(ap, const char *)) != NULL) vibe_v_str(&c->ui, col);
    va_end(ap);
    vibe_arr_end(&c->ui); vibe_key(&c->ui, "rows"); vibe_arr_begin(&c->ui);
}
VIBE_API void vibe_ui_row_begin(vibe_ctx *c) { vibe_arr_begin(&c->ui); }
VIBE_API void vibe_ui_cell_str(vibe_ctx *c, const char *s) { vibe_v_str(&c->ui, s); }
VIBE_API void vibe_ui_cell_int(vibe_ctx *c, long long v) { vibe_v_int(&c->ui, v); }
VIBE_API void vibe_ui_cell_u64(vibe_ctx *c, unsigned long long v) { vibe_v_u64(&c->ui, v); }
VIBE_API void vibe_ui_cell_dbl(vibe_ctx *c, double v) { vibe_v_dbl(&c->ui, v); }
VIBE_API void vibe_ui_row_end(vibe_ctx *c) { vibe_arr_end(&c->ui); }
VIBE_API void vibe_ui_table_end(vibe_ctx *c) { vibe_arr_end(&c->ui); vibe_obj_end(&c->ui); }
/* follow-up form: params use the same DSL as vibe_action.params */
VIBE_API void vibe_ui_form(vibe_ctx *c, const char *action, const char *submit, const char *params_dsl) {
    vibe_obj_begin(&c->ui); vibe_kv_str(&c->ui, "type", "form"); vibe_kv_str(&c->ui, "action", action); vibe_kv_str(&c->ui, "submit", submit);
    vibe_key(&c->ui, "fields"); vibe__emit_params(&c->ui, params_dsl); vibe_obj_end(&c->ui);
}

/* ---------------------------------------------------------------- entry point */
VIBE_API int vibe__out(const char *s) { fputs(s, stdout); fputc('\n', stdout); fflush(stdout); return 0; }
VIBE_API int vibe__error(int code, const char *msg) {
    vibe_sb b;
    vibe_sb_init(&b);
    vibe_obj_begin(&b); vibe_kv_bool(&b, "ok", 0); vibe_kv_str(&b, "error", msg); vibe_obj_end(&b);
    vibe__out(vibe_sb_cstr(&b));
    vibe_sb_free(&b);
    return code;
}
VIBE_API char *vibe__dup(const char *s) {
    size_t n = strlen(s);
    char *r = (char *)malloc(n + 1);
    if (r) memcpy(r, s, n + 1);
    return r;
}
VIBE_API char *vibe__read_stdin(void) {
    size_t cap = 4096, len = 0, n;
    char *buf;
#if !defined(_WIN32)
    if (isatty(0)) return vibe__dup("");
#endif
    buf = (char *)malloc(cap);
    if (!buf) return NULL;
    while ((n = fread(buf + len, 1, cap - len - 1, stdin)) > 0) {
        len += n;
        if (len > VIBE_ARGS_MAX) { free(buf); return NULL; }
        if (len + 1 >= cap) { char *nb = (char *)realloc(buf, cap *= 2); if (!nb) { free(buf); return NULL; } buf = nb; }
    }
    buf[len] = 0;
    return buf;
}

VIBE_API int vibe_main(int argc, char **argv, const vibe_app *app, const vibe_action *acts, int nacts) {
    const char *action = NULL, *args_opt = NULL;
    char *args_buf = NULL;
    const char *args;
    int i, rc, found = -1, mode = 0;
    vibe_ctx c;
    vibe_sb out;

    for (i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--vibe-manifest")) mode = 1;
        else if (!strcmp(argv[i], "--vibe-health")) mode = 2;
        else if (!strcmp(argv[i], "--vibe-call") && i + 1 < argc) { mode = 3; action = argv[++i]; }
        else if (!strcmp(argv[i], "--args") && i + 1 < argc) args_opt = argv[++i];
    }
    if (mode == 1) {
        vibe_sb_init(&out); vibe__emit_manifest(&out, app, acts, nacts);
        vibe__out(vibe_sb_cstr(&out)); vibe_sb_free(&out);
        return 0;
    }
    if (mode == 2) return vibe__out("{\"ok\":true,\"status\":\"ready\"}");
    if (mode != 3) return vibe__error(2, "usage: --vibe-manifest | --vibe-health | --vibe-call <action> [--args '{...}']");

    for (i = 0; i < nacts; i++) if (!strcmp(acts[i].name, action)) { found = i; break; }
    if (found < 0) {
        char msg[160];
        snprintf(msg, sizeof msg, "unknown action: %.100s", action);
        return vibe__error(2, msg);
    }
    if (args_opt) {
        if (strlen(args_opt) > VIBE_ARGS_MAX) return vibe__error(3, "arguments too large");
        args_buf = vibe__dup(args_opt);
    } else args_buf = vibe__read_stdin();
    if (!args_buf) return vibe__error(3, "arguments too large or unreadable");
    args = vibe__ws(args_buf);
    if (!*args) args = "{}";
    if (!vibe_json_valid(args) || *args != '{') { free(args_buf); return vibe__error(3, "invalid arguments: expected one JSON object"); }

    memset(&c, 0, sizeof c);
    c.args = args; c.data_dir = getenv("VIBE_DATA_DIR") ? getenv("VIBE_DATA_DIR") : "";
    vibe_sb_init(&c.res); vibe_sb_init(&c.ui);
    rc = acts[found].fn(&c);
    if (rc == 0 && (c.res.oom || c.ui.oom)) { rc = 1; vibe_fail(&c, "output too large"); }
    if (rc == 0 && c.res.len && !vibe_json_valid(vibe_sb_cstr(&c.res))) { rc = 1; vibe_fail(&c, "internal error: handler produced invalid JSON"); }
    if (rc == 0) {
        vibe_sb_init(&out);
        vibe_obj_begin(&out); vibe_kv_bool(&out, "ok", 1);
        vibe_key(&out, "result"); if (c.res.len) vibe_v_raw(&out, vibe_sb_cstr(&c.res)); else vibe_v_null(&out);
        if (c.ui.len) {
            vibe_key(&out, "ui"); vibe_obj_begin(&out); vibe_key(&out, "blocks"); vibe_arr_begin(&out);
            vibe_v_raw(&out, vibe_sb_cstr(&c.ui));
            vibe_arr_end(&out); vibe_obj_end(&out);
        }
        vibe_obj_end(&out);
        if (out.oom) rc = vibe__error(1, "output too large"); else { vibe__out(vibe_sb_cstr(&out)); rc = 0; }
        vibe_sb_free(&out);
    } else rc = vibe__error(1, c.err[0] ? c.err : "action failed");
    vibe_sb_free(&c.res); vibe_sb_free(&c.ui); free(args_buf);
    return rc;
}

/* Convenience: the usual main(). Needs: static const vibe_app APP; static const vibe_action ACTIONS[]; */
#define VIBE_MAIN(app, actions) \
    int main(int argc, char **argv) { return vibe_main(argc, argv, &(app), (actions), (int)(sizeof(actions) / sizeof((actions)[0]))); }

#endif /* VIBE_APP_H */
