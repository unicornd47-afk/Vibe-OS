# Vibe OS C Micro-Apps (vibe-app/1)

Tiny static C binaries as first-class Vibe OS apps. One zero-dependency header (`sdk/vibe_app.h`) gives every
C program a fixed contract - a JSON manifest, a health check and JSON action calls with declarative UI blocks - so the
same ~50 KB binary is at once:

- a **tool** the local Vibe agent can call (`capp_<id>(action, args)`),
- a **web app** with an auto-rendered page on the app server (`/c-apps/<id>/`),
- a **native app** in the `swarm-linux` framebuffer desktop (F12 Apps window renders the reply as native lines).

Apps without the `"schema": "vibe-app/1"` marker (legacy C, Python and web apps) keep working exactly as before.

License: **MIT License** (see [LICENSE](LICENSE)).

## Preview

Vibe OS boots from a single ISO into an offline framebuffer desktop. Screenshots below are from real runs
(device and QEMU boot test of the built ISO, 2026-12-13).

| | |
|---|---|
| ![Swarm desktop](docs/images/gui-desktop.png) | ![Boot menu](docs/images/boot-grub.png) |
| *Swarm desktop on the framebuffer* | *UEFI boot menu of the live ISO* |
| ![App server index](docs/images/apps-index.png) | ![Self-talk feed](docs/images/selftalk-feed.png) |
| *App server index (F10 browser view)* | *Live self-talk feed of the swarm* |
| ![Primes app](docs/images/primes-app.png) | ![Kernel boot](docs/images/boot-boot.png) |
| *primes - C app with auto-rendered UI* | *Live system starting in QEMU* |

Booting, building the ISO and shutting down: [docs/USER_GUIDE.md](docs/USER_GUIDE.md),
[docs/BUILD_ISO.md](docs/BUILD_ISO.md).

## Measured highlights

All numbers come from real runs on the test host (Intel Core i5-13500H, 16 threads, 16 GiB RAM, zig 0.13.0 static musl);
details and methodology in [docs/BENCHMARKS.md](docs/BENCHMARKS.md).

| what | measured |
|---|---|
| reference app `primes`, `-Os -s` static musl | **46,624 bytes** |
| same app, `-O2 -s` (agent build flags after the patch) | 59,112 bytes |
| same app, `-O2` unstripped (agent flags before the patch) | 1,111,680 bytes |
| compile `-Os -s`, warm zig cache | 728-730 ms |
| `is_prime` call, direct process spawn (median of 200) | 0.149 ms |
| `is_prime` call through `vibe_runner` guards (median of 200) | 3.814 ms |
| SDK test suite | 33/33 pass |
| integration check against copies of the production agent + app server | 17/17 pass |
| `swarm-linux` (GUI) `cargo test` incl. 6 new vibe-app/1 tests | 141/141 pass |

## Quickstart

    # build the examples into a scratch apps dir (zig cc if present, else gcc/cc)
    ./build.sh /tmp/vibe-apps -s
    python3 sdk/vibe_runner.py register /tmp/vibe-apps/primes
    python3 sdk/vibe_runner.py call --root /tmp/vibe-apps primes is_prime --args '{"n": 97}'
    python3 sdk/vibe_runner.py serve --root /tmp/vibe-apps --port 18090     # demo UI on 127.0.0.1:18090
    python3 tests/test_vibe_sdk.py -v                                      # 33 tests

A minimal app:

    #include "vibe_app.h"
    static int act_double(vibe_ctx *c) {
        long long n;
        if (vibe_arg_int(c, "n", VIBE_REQ, -1000000, 1000000, &n)) return 1;
        vibe_obj_begin(&c->res); vibe_kv_int(&c->res, "double", n * 2); vibe_obj_end(&c->res);
        vibe_ui_metrics_begin(c); vibe_ui_metric_int(c, "2n", n * 2, NULL); vibe_ui_metrics_end(c);
        return 0;
    }
    static const vibe_app APP = {"double", "Doubler", "1.0.0", "Doubles an integer."};
    static const vibe_action ACTIONS[] = {{"double", "Double n", "n:int[-1000000..1000000]=21!", act_double}};
    VIBE_MAIN(APP, ACTIONS)

    zig cc -Os -s -static -target x86_64-linux-musl -I sdk main.c -o double -lm

## Repository layout

| path | contents |
|---|---|
| `sdk/` | `vibe_app.h` (C99 single header), `vibe_runner.py` (stdlib-only registry, guarded runner, HTTP router, agent tools, CLI), `app.schema.json`, `PROMPT_TEMPLATE.md` |
| `examples/primes/` | reference app: primality, prime list, n-th prime, factorization (default action: list primes, is_prime prefilled with n=97) |
| `examples/calculator/` | exact 64-bit arithmetic: add, subtract, multiply, divide (quotient + remainder + decimal), modulo, power, integer square root - every action runs with defaults |
| `examples/shader/` | tiny software renderer: ray-traced sphere and sinus plasma as ASCII art |
| `examples/probe/` | test-only app used by the guard tests (sleep, spin, alloc, data dir, crash, ...) |
| `integration/` | `integration_patch.py` (exact anchored hunks for the agent + app server), `rollout-c-sdk.sh`, `rollback-c-sdk.sh`, `INTEGRATION.md` |
| `gui/` | `swarm-linux-f12-capp.patch` (native F12 rendering, Build 25), swap / rollback scripts, `README.md` |
| `tests/` | `test_vibe_sdk.py` (33 unit + end-to-end tests), `integration_check.py` |
| `bench/` | `bench.py` (latency), `compile_bench.sh` (compile time and size) |
| `docs/` | [ARCHITECTURE](docs/ARCHITECTURE.md), [SDK_REFERENCE](docs/SDK_REFERENCE.md), [FALLBACK_AND_RECOVERY](docs/FALLBACK_AND_RECOVERY.md), [BENCHMARKS](docs/BENCHMARKS.md), [USER_GUIDE](docs/USER_GUIDE.md), [BUILD_ISO](docs/BUILD_ISO.md) |
| `iso/` | bootable UEFI live ISO pipeline: squashfs + dracut (`10-prepare-root.sh`, `11-initrd-only.sh`), ISO assembly (`20-make-iso.sh`), verification (`30-verify-iso.sh`), `fatput.py` (ESP writer, no mtools), `qboot.py`/`qsnap.py` (QEMU boot test with screenshots and clean poweroff), `grub.cfg`, `README.md` |

## The live ISO

The installed Vibe OS system can be turned into a bootable, fully offline live ISO (~24.2 GB, dominated by the
quantized 22 GB model; the system itself is ~1 GB). GRUB boots the kernel from the CD, the squashfs overlay runs
entirely in RAM and nothing is written to the host machine. Shutting down: `/shutdown` in the F9 chat,
`sudo systemctl poweroff` (no password), or Ctrl+Alt+Del - all verified on the QEMU boot test.
See [docs/BUILD_ISO.md](docs/BUILD_ISO.md).

## Status

- SDK, examples and tests: complete, 33/33 tests pass.
- Integration into the Vibe OS agent and app server: applied with backups and a tested rollback script; takes effect when
  those services restart.
- Native F12 rendering: GUI Build 25 built and tested (141/141), staged next to Build 24 with swap and rollback scripts.
- Live ISO: built and boot-verified in QEMU (UEFI boot menu, kernel + systemd boot, GUI, clean poweroff); the build
  pipeline ships in `iso/`.

Scope note: the runtime guards (timeouts, rlimits, output caps, scrubbed environment) contain mistakes in generated code;
they are not a sandbox against hostile code. See [docs/FALLBACK_AND_RECOVERY.md](docs/FALLBACK_AND_RECOVERY.md).
