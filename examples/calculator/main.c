/* calculator - native Vibe OS micro-app (vibe-app/1). Exact 64-bit arithmetic. */
#include "vibe_app.h"
#include <math.h>

#if defined(__SIZEOF_INT128__)
__extension__ typedef __int128 i128;
#define I128MAX ((i128)((((unsigned __int128)1) << 127) - 1))
#else
#error "calculator needs __int128 (zig cc)"
#endif

static int act_add(vibe_ctx *c) {
    long long a, b; i128 s;
    if (vibe_arg_int(c, "a", 2, LLONG_MIN, LLONG_MAX, &a)) return 1;
    if (vibe_arg_int(c, "b", 3, LLONG_MIN, LLONG_MAX, &b)) return 1;
    s = (i128)a + b;
    if (s > (i128)LLONG_MAX || s < (i128)LLONG_MIN) return vibe_fail(c, "result overflows 64-bit integers");
    vibe_obj_begin(&c->res); vibe_kv_int(&c->res, "a", a); vibe_kv_int(&c->res, "b", b);
    vibe_kv_int(&c->res, "sum", (long long)s); vibe_obj_end(&c->res);
    vibe_ui_metrics_begin(c); vibe_ui_metric_int(c, "Sum", (long long)s, NULL); vibe_ui_metrics_end(c);
    return 0;
}
static int act_sub(vibe_ctx *c) {
    long long a, b; i128 s;
    if (vibe_arg_int(c, "a", 10, LLONG_MIN, LLONG_MAX, &a)) return 1;
    if (vibe_arg_int(c, "b", 4, LLONG_MIN, LLONG_MAX, &b)) return 1;
    s = (i128)a - b;
    if (s > (i128)LLONG_MAX || s < (i128)LLONG_MIN) return vibe_fail(c, "result overflows 64-bit integers");
    vibe_obj_begin(&c->res); vibe_kv_int(&c->res, "a", a); vibe_kv_int(&c->res, "b", b);
    vibe_kv_int(&c->res, "difference", (long long)s); vibe_obj_end(&c->res);
    vibe_ui_metrics_begin(c); vibe_ui_metric_int(c, "Difference", (long long)s, NULL); vibe_ui_metrics_end(c);
    return 0;
}
static int act_mul(vibe_ctx *c) {
    long long a, b; i128 s;
    if (vibe_arg_int(c, "a", 6, LLONG_MIN, LLONG_MAX, &a)) return 1;
    if (vibe_arg_int(c, "b", 7, LLONG_MIN, LLONG_MAX, &b)) return 1;
    s = (i128)a * b;
    if (s > (i128)LLONG_MAX || s < (i128)LLONG_MIN) return vibe_fail(c, "result overflows 64-bit integers");
    vibe_obj_begin(&c->res); vibe_kv_int(&c->res, "a", a); vibe_kv_int(&c->res, "b", b);
    vibe_kv_int(&c->res, "product", (long long)s); vibe_obj_end(&c->res);
    vibe_ui_metrics_begin(c); vibe_ui_metric_int(c, "Product", (long long)s, NULL); vibe_ui_metrics_end(c);
    return 0;
}
static int act_div(vibe_ctx *c) {
    long long a, b;
    if (vibe_arg_int(c, "a", 100, LLONG_MIN, LLONG_MAX, &a)) return 1;
    if (vibe_arg_int(c, "b", 7, LLONG_MIN, LLONG_MAX, &b)) return 1;
    if (b == 0) return vibe_fail(c, "division by zero");
    if (a == LLONG_MIN && b == -1) return vibe_fail(c, "division overflows 64-bit integers");
    vibe_obj_begin(&c->res); vibe_kv_int(&c->res, "a", a); vibe_kv_int(&c->res, "b", b);
    vibe_kv_int(&c->res, "quotient", a / b); vibe_kv_int(&c->res, "remainder", a % b);
    vibe_kv_dbl(&c->res, "decimal", (double)a / (double)b); vibe_obj_end(&c->res);
    vibe_ui_metrics_begin(c);
    vibe_ui_metric_int(c, "Quotient", a / b, NULL); vibe_ui_metric_int(c, "Remainder", a % b, NULL);
    vibe_ui_metric_dbl(c, "Decimal", (double)a / (double)b, NULL);
    vibe_ui_metrics_end(c);
    return 0;
}
static int act_mod(vibe_ctx *c) {
    long long a, b;
    if (vibe_arg_int(c, "a", 100, LLONG_MIN, LLONG_MAX, &a)) return 1;
    if (vibe_arg_int(c, "b", 7, LLONG_MIN, LLONG_MAX, &b)) return 1;
    if (b == 0) return vibe_fail(c, "division by zero");
    if (a == LLONG_MIN && b == -1) return vibe_fail(c, "division overflows 64-bit integers");
    vibe_obj_begin(&c->res); vibe_kv_int(&c->res, "a", a); vibe_kv_int(&c->res, "b", b);
    vibe_kv_int(&c->res, "remainder", a % b); vibe_obj_end(&c->res);
    vibe_ui_metrics_begin(c); vibe_ui_metric_int(c, "Remainder", a % b, NULL); vibe_ui_metrics_end(c);
    return 0;
}
static int act_pow(vibe_ctx *c) {
    long long base, e, i, sign = 1;
    i128 acc = 1, m;
    if (vibe_arg_int(c, "b", 2, -1000000000, 1000000000, &base)) return 1;
    if (vibe_arg_int(c, "e", 8, 0, 63, &e)) return 1;
    m = base < 0 ? -(i128)base : (i128)base;
    if (base < 0 && (e & 1)) sign = -1;
    for (i = 0; i < e; i++) {
        if (m != 0 && acc > I128MAX / m) return vibe_fail(c, "result overflows 64-bit integers");
        acc *= m;
    }
    acc *= sign;
    if (acc > (i128)LLONG_MAX || acc < (i128)LLONG_MIN) return vibe_fail(c, "result overflows 64-bit integers");
    vibe_obj_begin(&c->res); vibe_kv_int(&c->res, "b", base); vibe_kv_int(&c->res, "e", e);
    vibe_kv_int(&c->res, "power", (long long)acc); vibe_obj_end(&c->res);
    vibe_ui_metrics_begin(c); vibe_ui_metric_int(c, "Power", (long long)acc, NULL); vibe_ui_metrics_end(c);
    return 0;
}
static int act_sqrt(vibe_ctx *c) {
    long long x, r;
    if (vibe_arg_int(c, "x", 2, 0, LLONG_MAX, &x)) return 1;
    r = (long long)sqrt((double)x);
    while ((i128)(r + 1) * (r + 1) <= (i128)x) r++;
    while ((i128)r * r > (i128)x) r--;
    vibe_obj_begin(&c->res); vibe_kv_int(&c->res, "x", x); vibe_kv_int(&c->res, "sqrt", r);
    vibe_kv_bool(&c->res, "exact", (i128)r * r == (i128)x); vibe_obj_end(&c->res);
    vibe_ui_metrics_begin(c); vibe_ui_metric_int(c, "sqrt(x)", r, NULL);
    vibe_ui_metric_str(c, "Exact", ((i128)r * r == (i128)x) ? "yes" : "no (floored)", NULL);
    vibe_ui_metrics_end(c);
    return 0;
}

static const vibe_app APP = {"calculator", "Calculator", "1.0.0", "Exact 64-bit arithmetic: add, subtract, multiply, divide (quotient + remainder + decimal), modulo, power, integer square root."};
static const vibe_action ACTIONS[] = {
    {"add", "a + b (exact)", "a:int=2 b:int=3", act_add},
    {"sub", "a - b (exact)", "a:int=10 b:int=4", act_sub},
    {"mul", "a * b (exact)", "a:int=6 b:int=7", act_mul},
    {"div", "a / b: quotient, remainder and decimal value", "a:int=100 b:int=7", act_div},
    {"mod", "a mod b (remainder)", "a:int=100 b:int=7", act_mod},
    {"pow", "b^e (exact, e <= 63)", "b:int=2 e:int[0..63]=8", act_pow},
    {"sqrt", "floor(sqrt(x))", "x:int[0..]=2", act_sqrt},
};
VIBE_MAIN(APP, ACTIONS)
