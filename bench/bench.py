#!/usr/bin/env python3
"""bench.py - measured latencies. Every number printed comes from this run (perf_counter around real process spawns).
  python3 bench/bench.py APPS_DIR [N=200] [--baseline /path/to/original-binary]"""
import json, os, statistics, subprocess, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sdk"))
import vibe_runner as vr


def stats(xs):
    xs = sorted(xs)
    return {"n": len(xs), "min_ms": round(xs[0], 3), "median_ms": round(statistics.median(xs), 3), "mean_ms": round(statistics.fmean(xs), 3),
            "p95_ms": round(xs[int(len(xs) * 0.95) - 1], 3), "max_ms": round(xs[-1], 3)}


def timeit(fn, n):
    for _ in range(5): fn()  # warm the page cache
    out = []
    for _ in range(n):
        t = time.perf_counter(); fn(); out.append((time.perf_counter() - t) * 1000)
    return stats(out)


def main():
    apps = sys.argv[1]; n = int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2].isdigit() else 200
    base = sys.argv[sys.argv.index("--baseline") + 1] if "--baseline" in sys.argv else None
    exe = os.path.join(apps, "primes", "primes"); env = {"PATH": "/usr/bin:/bin", "VIBE_DATA_DIR": "/tmp"}
    sh = lambda *a, i=b"": subprocess.run([exe, *a], input=i, capture_output=True, env=env, check=True)
    reg = vr.Registry(apps, "/tmp/vibe-bench-data")
    r = {"python": sys.version.split()[0], "binary_bytes": os.path.getsize(exe), "direct": {}, "runner": {}}
    if base:
        r["baseline_original_binary"] = {"path": base, "bytes": os.path.getsize(base), "spawn": timeit(lambda: subprocess.run([base], capture_output=True, env=env), n)}
    r["direct"]["--vibe-manifest"] = timeit(lambda: sh("--vibe-manifest"), n)
    r["direct"]["--vibe-health"] = timeit(lambda: sh("--vibe-health"), n)
    r["direct"]["--vibe-call is_prime (stdin)"] = timeit(lambda: sh("--vibe-call", "is_prime", i=b'{"n":1000000007}'), n)
    r["direct"]["--vibe-call is_prime (--args)"] = timeit(lambda: sh("--vibe-call", "is_prime", "--args", '{"n":1000000007}'), n)
    r["direct"]["--vibe-call list_primes limit=1e6 (sieve)"] = timeit(lambda: sh("--vibe-call", "list_primes", "--args", '{"limit":1000000}'), max(20, n // 5))
    r["runner"]["health"] = timeit(lambda: reg.health("primes"), n)
    r["runner"]["binary manifest"] = timeit(lambda: reg.binary_manifest("primes"), n)
    r["runner"]["call is_prime"] = timeit(lambda: reg.call("primes", "is_prime", {"n": 1000000007}), n)
    r["runner"]["call list_primes limit=1e6 (sieve)"] = timeit(lambda: reg.call("primes", "list_primes", {"limit": 1000000}), max(20, n // 5))
    r["runner"]["call nth_prime n=1e6"] = timeit(lambda: reg.call("primes", "nth_prime", {"n": 1000000}), max(20, n // 5))
    r["runner"]["scan() of apps dir"] = timeit(reg.scan, n)
    print(json.dumps(r, indent=1))


main()
