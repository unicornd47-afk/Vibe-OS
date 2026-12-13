/* shader - native Vibe OS micro-app (vibe-app/1): tiny software renderer, ASCII output. */
#include "vibe_app.h"
#include <math.h>

static const char *RAMP = " .,:;irsXA253hMHGS#9B&@";

static char *render(vibe_ctx *c, int rows, int cols, int mode, int seed) {
    char *buf = (char *)malloc((size_t)rows * ((size_t)cols + 1) + 1);
    int r, cl, n = (int)strlen(RAMP);
    double ax, ay, scale;
    if (!buf) { vibe_fail(c, "out of memory"); return NULL; }
    ax = (double)cols / 2.0; ay = (double)rows / 2.0;
    scale = 2.0 / (ax < ay ? ax : ay);
    for (r = 0; r < rows; r++) {
        for (cl = 0; cl < cols; cl++) {
            double x = ((double)cl - ax + 0.5) * scale, y = ((double)r - ay + 0.5) * scale, v;
            if (mode == 0) { /* sphere: analytic ray-trace, light from upper left */
                double r2 = x * x + y * y, z, d;
                if (r2 > 1.0) { buf[r * (cols + 1) + cl] = ' '; continue; }
                z = sqrt(1.0 - r2);
                d = -0.45 * x - 0.65 * y + 0.61 * z;
                v = d < 0.0 ? 0.0 : d;
                v = v * 0.9 + 0.08;
            } else { /* plasma: layered sines */
                double t = 0.12 * x + 0.0021 * seed, u = 0.10 * y + 0.7;
                double w = 0.16 * sqrt(x * x + y * y) + 0.031 * seed;
                v = (sin(t) * sin(u) + sin(w)) * 0.35 + 0.5;
            }
            if (v < 0.0) v = 0.0;
            if (v > 1.0) v = 1.0;
            buf[r * (cols + 1) + cl] = RAMP[(int)(v * (n - 1) + 0.5)];
        }
        if (r + 1 < rows) buf[r * (cols + 1) + cols] = '\n';
    }
    buf[(size_t)rows * ((size_t)cols + 1)] = 0;
    return buf;
}

static int act_sphere(vibe_ctx *c) {
    long long rows, cols;
    char *art;
    if (vibe_arg_int(c, "rows", 32, 12, 80, &rows)) return 1;
    if (vibe_arg_int(c, "cols", 64, 20, 160, &cols)) return 1;
    art = render(c, (int)rows, (int)cols, 0, 0);
    if (!art) return 1;
    vibe_obj_begin(&c->res); vibe_kv_int(&c->res, "rows", rows); vibe_kv_int(&c->res, "cols", cols);
    vibe_kv_str(&c->res, "art", art); vibe_obj_end(&c->res);
    vibe_ui_heading(c, "Ray-traced sphere");
    vibe_ui_text(c, art);
    free(art);
    return 0;
}

static int act_plasma(vibe_ctx *c) {
    long long rows, cols, seed;
    char *art;
    if (vibe_arg_int(c, "rows", 32, 12, 80, &rows)) return 1;
    if (vibe_arg_int(c, "cols", 64, 20, 160, &cols)) return 1;
    if (vibe_arg_int(c, "seed", 1, 0, 1000000, &seed)) return 1;
    art = render(c, (int)rows, (int)cols, 1, (int)seed);
    if (!art) return 1;
    vibe_obj_begin(&c->res); vibe_kv_int(&c->res, "rows", rows); vibe_kv_int(&c->res, "cols", cols);
    vibe_kv_int(&c->res, "seed", seed); vibe_kv_str(&c->res, "art", art); vibe_obj_end(&c->res);
    vibe_ui_heading(c, "Plasma field");
    vibe_ui_text(c, art);
    free(art);
    return 0;
}

static const vibe_app APP = {"shader", "ASCII Shader", "1.0.0", "Tiny software renderer: ray-traced sphere and sinus plasma, drawn as ASCII art (works in the F12 app view)."};
static const vibe_action ACTIONS[] = {
    {"sphere", "Ray-traced sphere with directional light", "rows:int[12..80]=32 cols:int[20..160]=64", act_sphere},
    {"plasma", "Sinus plasma field", "rows:int[12..80]=32 cols:int[20..160]=64 seed:int[0..1000000]=1", act_plasma},
};
VIBE_MAIN(APP, ACTIONS)
