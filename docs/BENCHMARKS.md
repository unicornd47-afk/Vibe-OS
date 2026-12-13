# Benchmarks (measured, nothing estimated)

Test host: Intel Core i5-13500H (16 threads), 16 GiB RAM, Linux kernel 7.2.10, zig 0.13.0 (`zig cc`, static musl,
x86_64), Python 3.14.10. The host was running a local LLM at the same time (load average about 2), so latencies are
noisy: read medians, not minima. Measured on 2026-12-13 between 02:45 and 03:21 CET with the scripts in `bench/` and
`tests/` (and the rollout / preview commands named below). Dev container numbers are marked as such.

## Binary sizes (static musl, x86_64)

| build | bytes |
|---|---|
| legacy production `hello` (agent flags `-O2 -static`) | 197,888 |
| `hello` rebuilt with the same flags | 189,288 |
| `hello` `-Os -s` | 5,032 |
| `primes` (vibe_app.h) `-O2 -static` unstripped = agent flags before the patch | 1,111,680 |
| `primes` `-O2 -s` | 59,112 |
| `primes` `-Os` and `-Os -s` | 46,624 / 46,624 |
| `probe` (test app) `-O2` / `-Os -s` | 449,848 / 43,384 |
| `primes` built by the patched agent (`build_static_app`, `-O2 -s`), integration check | 59,112 |
| `primes` installed by `rollout-c-sdk.sh` (`-Os -s`) | 46,624 |

Why 1.1 MB unstripped: `zig -O2` keeps debug info for compiler-rt and musl (128-bit modular multiplication and
double formatting pull them in). Stripping is why the patch adds `-s` to the agent's `zig cc` lines.

## Compile wall time (`zig cc`)

| build | ms |
|---|---|
| `primes -O2 -static`, cold zig cache (first compile ever, builds musl) | 5,789 |
| `primes -O2 -static`, warm (5 runs) | 1,244 / 1,083 / 1,074 / 1,052 / 1,064 |
| `primes -Os -s`, warm | 728-730 |
| `primes -Os -s`, first run after switching optimize mode (libc rebuilt) | 3,936 |
| `primes -O2 -s`, warm | 823-828 |
| `hello -O2 -static` | 465-473 |
| `probe -O2` | 1,266 |
| patched agent `build_static_app` incl. register, scratch root, cold cache: unstripped / with `-s` | 5,320 and 5,430 / 4,600 |
| `rollout-c-sdk.sh` build of `primes -Os -s` in the production toolchain cache (first `-Os` build there) | 4,020 |

## Call latency (200 runs each, milliseconds, median with p95 in brackets)

Direct = `subprocess.run` of the binary; runner = `vibe_runner.Registry` with all guards.

| call | -O2 unstripped build | -Os -s build |
|---|---|---|
| direct `--vibe-manifest` | 0.403 (1.140) | |
| direct `--vibe-health` | 0.433 (0.868) | |
| direct `is_prime` via stdin / via `--args` | 0.787 (1.219) / 0.149 (0.258) | |
| direct `list_primes limit=1e6` | 4.209 (9.689) | |
| direct legacy `hello` spawn | 0.327 (0.660) | |
| runner health | 3.306 (3.982) | 2.305 (3.804) |
| runner manifest | 3.307 (4.001) | |
| runner `is_prime` | 3.814 (4.668) | 3.854 (4.544) |
| runner `list_primes 1e6` | 6.862 (13.523) | |
| runner `nth_prime 1e6` | 36.390 (48.639) | |
| runner `scan()` | 0.121 | |

HTTP on 127.0.0.1 (keep-alive, standalone runner server, `-Os -s` build): POST `call is_prime` median 7.330 (p95
8.499), GET `/api/c-apps` 1.096, GET page 1.180 (4,490 bytes). Runner overhead is about 3 ms per call (Python `Popen`,
`preexec_fn`, selector loop).

Single-call observations after the rollout (not statistics): a temporary instance of the patched app server answered
`POST /api/c-apps/primes/call/is_prime {"n": 97}` with `"is_prime": true` and `runtime_ms` 6; the F12 Build 25 preview
reported `app run primes: exit=0 in 5 ms` and `app run hello: exit=0 in 5 ms`.

## GUI (swarm-linux)

| item | measured |
|---|---|
| `cargo test` (Build 25) | 141 passed, 0 failed (135 existing + 6 new vibe-app/1 tests) |
| Build 24 binary (`x86_64-unknown-linux-musl`, release, LTO) | 1,827,896 bytes |
| Build 25 binary, same target and profile | 1,875,864 bytes (+47,968) |
| legacy `hello` preview frame, Build 24 vs Build 25 | identical SHA-256 (dev container and test host) |
| preview render time, 1280x720 (single preview run on the test host) | 3.18-3.76 ms |

## Tests

| suite | result |
|---|---|
| `tests/test_vibe_sdk.py` on the test host (zig cc static musl) | 26/26, 11.6 s |
| `tests/test_vibe_sdk.py` in this repository layout, dev container (gcc, Python 3.13.5) | 26/26, 5.4 s |
| `tests/integration_check.py` on the test host, against copies of the production agent and app server with real zig | 17/17 |
| rollback script, scratch root (restore, idempotent rerun, abort on corrupted backup) | pass |
