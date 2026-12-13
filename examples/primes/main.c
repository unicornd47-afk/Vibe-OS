/* primes - Vibe OS reference micro-app (vibe-app/1). Single file, libc only. */
#include "vibe_app.h"
#include <math.h>

#if defined(__SIZEOF_INT128__)
__extension__ typedef unsigned __int128 u128;
#define MULMOD(a, b, m) ((unsigned long long)(((u128)(a) * (b)) % (m)))
#else
#error "primes needs __int128 (gcc/clang/zig cc)"
#endif

static unsigned long long powmod(unsigned long long b, unsigned long long e, unsigned long long m) {
    unsigned long long r = 1;
    b %= m;
    while (e) { if (e & 1) r = MULMOD(r, b, m); b = MULMOD(b, b, m); e >>= 1; }
    return r;
}
/* deterministic Miller-Rabin for all 64-bit integers */
static int is_prime_u64(unsigned long long n) {
    static const unsigned long long B[] = {2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37};
    unsigned long long d = n - 1;
    int s = 0, i, j;
    if (n < 2) return 0;
    for (i = 0; i < 12; i++) { if (n == B[i]) return 1; if (n % B[i] == 0) return 0; }
    while ((d & 1) == 0) { d >>= 1; s++; }
    for (i = 0; i < 12; i++) {
        unsigned long long x = powmod(B[i], d, n);
        if (x == 1 || x == n - 1) continue;
        for (j = 1; j < s; j++) { x = MULMOD(x, x, n); if (x == n - 1) break; }
        if (j == s) return 0;
    }
    return 1;
}
/* odd-only sieve: bit i of the array <=> number 2*i+1 is composite */
static unsigned char *sieve(unsigned long long limit) {
    size_t half = (size_t)(limit / 2) + 1, i, j;
    unsigned char *s = (unsigned char *)calloc(half, 1);
    if (!s) return NULL;
    for (i = 1; (2 * i + 1) * (2 * i + 1) <= limit; i++)
        if (!s[i]) for (j = ((2 * i + 1) * (2 * i + 1)) / 2; j < half; j += 2 * i + 1) s[j] = 1;
    return s;
}
#define IS_P(s, v) ((v) == 2 || ((v) > 2 && ((v) & 1) && !(s)[(v) / 2]))

static int act_is_prime(vibe_ctx *c) {
    long long n;
    unsigned long long q;
    int p;
    if (vibe_arg_int(c, "n", VIBE_REQ, LLONG_MIN + 1, LLONG_MAX, &n)) return 1;
    p = n >= 2 && is_prime_u64((unsigned long long)n);
    vibe_obj_begin(&c->res); vibe_kv_int(&c->res, "n", n); vibe_kv_bool(&c->res, "is_prime", p);
    if (n >= 2 && !p) {
        for (q = 2; q * q <= (unsigned long long)n && q < 10000000ULL; q++)
            if ((unsigned long long)n % q == 0) { vibe_kv_u64(&c->res, "smallest_factor", q); break; }
    }
    vibe_obj_end(&c->res);
    vibe_ui_metrics_begin(c);
    vibe_ui_metric_int(c, "n", n, NULL);
    vibe_ui_metric_str(c, "Is prime", p ? "yes" : "no", NULL);
    vibe_ui_metrics_end(c);
    return 0;
}
static int act_list_primes(vibe_ctx *c) {
    long long limit, show, i, count = 0, last = 0, shown = 0;
    unsigned char *s;
    if (vibe_arg_int(c, "limit", 100, 2, 20000000, &limit)) return 1;
    if (vibe_arg_int(c, "show", 50, 1, 1000, &show)) return 1;
    s = sieve((unsigned long long)limit);
    if (!s) return vibe_fail(c, "out of memory");
    vibe_obj_begin(&c->res); vibe_key(&c->res, "primes"); vibe_arr_begin(&c->res);
    vibe_ui_table_begin(c, "#", "prime", NULL);
    for (i = 2; i <= limit; i++) {
        if (!IS_P(s, i)) continue;
        count++; last = i;
        if (shown < show) {
            shown++; vibe_v_int(&c->res, i);
            vibe_ui_row_begin(c); vibe_ui_cell_int(c, count); vibe_ui_cell_int(c, i); vibe_ui_row_end(c);
        }
    }
    free(s);
    vibe_arr_end(&c->res); vibe_kv_int(&c->res, "count", count); vibe_kv_int(&c->res, "largest", last);
    vibe_kv_int(&c->res, "limit", limit); vibe_kv_bool(&c->res, "truncated", count > shown); vibe_obj_end(&c->res);
    vibe_ui_table_end(c);
    vibe_ui_metrics_begin(c);
    vibe_ui_metric_int(c, "Primes <= limit", count, NULL); vibe_ui_metric_int(c, "Largest", last, NULL);
    vibe_ui_metrics_end(c);
    return 0;
}
static int act_nth_prime(vibe_ctx *c) {
    long long n, i, count = 0;
    double dn;
    unsigned long long bound;
    unsigned char *s;
    if (vibe_arg_int(c, "n", VIBE_REQ, 1, 1000000, &n)) return 1;
    dn = (double)n;
    bound = n < 6 ? 15 : (unsigned long long)(dn * (log(dn) + log(log(dn)))) + 10;
    s = sieve(bound);
    if (!s) return vibe_fail(c, "out of memory");
    for (i = 2; i <= (long long)bound; i++) if (IS_P(s, i) && ++count == n) break;
    free(s);
    vibe_obj_begin(&c->res); vibe_kv_int(&c->res, "n", n); vibe_kv_int(&c->res, "prime", i); vibe_obj_end(&c->res);
    vibe_ui_metrics_begin(c); vibe_ui_metric_int(c, "n-th prime", i, NULL); vibe_ui_metrics_end(c);
    return 0;
}
static int act_factorize(vibe_ctx *c) {
    long long n0;
    unsigned long long n, f;
    int first = 1;
    if (vibe_arg_int(c, "n", VIBE_REQ, 2, LLONG_MAX, &n0)) return 1;
    n = (unsigned long long)n0;
    vibe_obj_begin(&c->res); vibe_kv_int(&c->res, "n", n0); vibe_key(&c->res, "factors"); vibe_arr_begin(&c->res);
    vibe_ui_table_begin(c, "factor", "exponent", NULL);
#define EMIT(P, E) do { vibe_obj_begin(&c->res); vibe_kv_u64(&c->res, "p", (P)); vibe_kv_int(&c->res, "e", (E)); vibe_obj_end(&c->res); \
    vibe_ui_row_begin(c); vibe_ui_cell_u64(c, (P)); vibe_ui_cell_int(c, (E)); vibe_ui_row_end(c); first = 0; } while (0)
    for (f = 2; f < 10000000ULL && f * f <= n; f += (f == 2 ? 1 : 2)) {
        int e = 0;
        while (n % f == 0) { n /= f; e++; }
        if (e) EMIT(f, e);
    }
    if (n > 1) {
        if (n < 100000000000000ULL || is_prime_u64(n)) EMIT(n, 1);
        else return vibe_fail(c, "number has a large composite cofactor (%llu); limit exceeded", n);
    }
    (void)first;
    vibe_arr_end(&c->res); vibe_obj_end(&c->res);
    vibe_ui_table_end(c);
    return 0;
}

static const vibe_app APP = {"primes", "Prime Numbers", "1.0.0", "Primality test, prime lists, n-th prime and factorization (64-bit exact)."};
static const vibe_action ACTIONS[] = {
    {"is_prime", "Test whether n is prime (deterministic, 64-bit)", "n:int!", act_is_prime},
    {"list_primes", "List primes up to a limit", "limit:int[2..20000000]=100 show:int[1..1000]=50", act_list_primes},
    {"nth_prime", "Find the n-th prime", "n:int[1..1000000]=1000!", act_nth_prime},
    {"factorize", "Prime factorization of n", "n:int[2..]=360!", act_factorize},
};
VIBE_MAIN(APP, ACTIONS)
