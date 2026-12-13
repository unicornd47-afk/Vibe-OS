# Wiring the SDK into Vibe OS

`integration_patch.py` holds the exact edits as anchored string replacements. Every anchor must match its expected
count, otherwise the script aborts, so a changed upstream file is never patched half-way. It reads
`vibe-agent.py` and `vibe-appserver.py` from a source directory and writes patched copies to a destination directory;
it never edits files in place.

## 1. Preview (no production writes)

    python3 integration/integration_patch.py <VIBEOS_ROOT> /tmp/vibe-patched
    diff -u <VIBEOS_ROOT>/vibe-agent.py /tmp/vibe-patched/vibe-agent.py
    python3 tests/integration_check.py <VIBEOS_ROOT> /tmp/vibe-scratch-root 18091   # scratch root, 127.0.0.1:18091
    VIBE_ZIG_DIR=<VIBEOS_ROOT>/toolchain/zig python3 tests/integration_check.py ...  # also compile with the real zig

## 2. What the hunks do

vibe-appserver.py (4 hunks)
- after the agent import: load `vibe_runner` from `<VIBEOS_ROOT>/sdk` and create `CAPPS = Registry(APPS)` inside
  try/except (the server still starts without the SDK)
- `do_GET`: `/api/c-apps`, `/api/c-apps/<id>`, `/c-apps/`, `/c-apps/<id>/` -> `vibe_runner.handle_request`
- `do_GET`: `/<id>/` of a vibe-app/1 app answers 302 -> `/c-apps/<id>/`
- `do_POST`: `POST /api/c-apps/<id>/call/<action>` (JSON body, max 1 MiB). `/api/run/<name>` is untouched.

vibe-agent.py (9 hunks)
- both `zig cc` command lines get `-I <VIBEOS_ROOT>/sdk` and `-s` (strip), and the recorded toolchain string says so
- after a successful C build: if `main.c` includes `vibe_app.h`, `vibe_runner.register(dir)` rewrites `app.json` from the
  binary's `--vibe-manifest` (legacy keys kept) and the tool list is refreshed
- registry + `refresh_capps()`: tools `capp_list` and one `capp_<id>(action, args)` per app, refreshed at the start of
  every agent run
- two lines in the system prompt about `vibe_app.h` (full snippet: `sdk/PROMPT_TEMPLATE.md`)

## 3. Install (reversible)

    sh integration/rollout-c-sdk.sh <path-to-this-repo>

Backup, SDK install, atomic replacement of the two files, rollback script install, build and register of
`apps/primes`. Running services keep their loaded code until they restart; see `docs/FALLBACK_AND_RECOVERY.md` for
restart, rollback and the golden snapshot refresh.

## 4. Design notes

- The registry is per process; `/api/c-apps` rescans app dirs on each list or page request, so new apps appear without
  a restart.
- The agent's own metadata writer merges keys, so extra vibe-app/1 keys survive and `register()` keeps agent keys.
- `preexec_fn` is used in the threaded server (as the existing argv runner already does); it only calls `setsid()` and
  `setrlimit()`.
- Static musl binaries are fine under `RLIMIT_AS` = 64 MB; glibc apps with large thread stacks may need a higher
  `max_mem_mb`.
