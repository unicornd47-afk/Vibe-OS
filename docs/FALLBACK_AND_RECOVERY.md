# Fallback and recovery

## 1. Legacy app compatibility

| situation | behaviour |
|---|---|
| `app.json` without `"schema": "vibe-app/1"` (old agent metadata, web apps, Python apps) | ignored by `vibe_runner`; agent, app server and F12 behave exactly as before |
| `vibe-app/1` marker present but no valid action | F12 treats it as a legacy app; `vibe_runner` lists it under `errors` |
| F12: reply is not JSON, has no boolean `ok`, crashed, timed out or failed to start | F12 shows the plain-stdout output, identical to the legacy runner |
| F12: first word of the args is not an action | plain argv run (legacy) |
| `vibe_runner` / SDK missing or broken | app server and agent catch the import error and run without C-app routes / tools |
| agent builds a plain C app (no `#include "vibe_app.h"`) | built as before (now stripped with `-s`), not registered as vibe-app |
| GET `/<name>/` of a vibe-app/1 app | 302 to `/c-apps/<name>/`; all other legacy pages unchanged |

Verified: the F12 preview of the legacy `hello` app renders a pixel-identical frame in Build 24 and Build 25 (same
SHA-256 of the 1280x720 preview image), and the integration check confirms `/api/apps`, `/api/run/hello` and the
legacy runner page are unchanged.

## 2. Runtime guards (per call, vibe_runner.run_process)

- wall-clock timeout; the whole process group is killed (new session per call)
- `RLIMIT_AS` = `max_mem_mb`, `RLIMIT_CPU` = timeout + 1 s, `RLIMIT_FSIZE`, `RLIMIT_NOFILE` = 64, no core dumps
- stdout capped at `max_output_kb` (process killed when exceeded); at most 2 concurrent runs
- scrubbed environment (`VIBE_DATA_DIR`, `VIBE_APP_ID`, minimal `PATH`), private 0700 data dir as cwd and `HOME`
- args validated against the declared params before any process is spawned

F12 uses its own existing runner: argv only (no shell), stdin closed, 8 s hard timeout, 16 KiB output cap, and when the
GUI runs as root the app runs as the owner of the apps folder.

Honest scope: these guards contain mistakes in generated code. They are not a security boundary against hostile code
(no namespaces, seccomp or network isolation). The agent's own guard layer stays the outer protection.

## 3. Backups made by the rollout

`integration/rollout-c-sdk.sh <repo>` (runs as the owner of `<VIBEOS_ROOT>`, never needs root):

1. `<VIBEOS_ROOT>/backups/pre-c-sdk-<YYYYMMDD-HHMMSS>/` gets copies of `vibe-agent.py` and `vibe-appserver.py`,
   `SHA256SUMS`, a directory listing, and the patched versions under `patched/`.
2. Installs `<VIBEOS_ROOT>/sdk/`, replaces the two Python files atomically (copy + rename), installs
   `<VIBEOS_ROOT>/backups/rollback-c-sdk.sh`, builds and registers `apps/primes`.
3. Running processes are not touched; they load the new code on their next restart.

GUI: `gui/swap-to-build25.sh` keeps Build 24 as `swarm-linux.bak-build24` and installs Build 25 atomically after a
SHA-256 check; `gui/rollback-to-build24.sh` does the reverse. Neither restarts anything.

## 4. Rollback procedure

    <VIBEOS_ROOT>/backups/rollback-c-sdk.sh --dry-run        # show what would happen
    <VIBEOS_ROOT>/backups/rollback-c-sdk.sh                  # newest backup, or pass the backup dir

The script verifies the backup checksums first (aborts without changes on a mismatch), restores both Python files
atomically, moves `sdk/` and `apps/primes/` into `<backup>/rolled-back-<ts>/` (nothing is deleted), and py-compiles the
restored files. Then restart the app server and the LLM bridge as root (for example: stop both Python services and
restart `vibeos-gui.service`, whose start script starts them again).

GUI rollback: `sh <VIBEOS_ROOT>/backups/rollback-to-build24.sh`, then `systemctl restart vibeos-gui.service` as root.

The rollback script was tested end to end in a scratch root (restore, idempotent second run, abort on a corrupted
backup) and with `--dry-run` against the real backup.

## 5. Golden snapshot refresh

The failsafe keeps a golden snapshot of the core files. After the rollout its status reports `vibe-agent.py` and
`vibe-appserver.py` as `CHANGED-since-golden`; that is expected. Its watchdog only restores files that no longer compile,
so the patched files are safe from automatic restore. Once the new code has run well after a service restart, the owner
refreshes the snapshot:

    <VIBEOS_ROOT>/failsafe/vibe-failsafe.sh snapshot
    <VIBEOS_ROOT>/failsafe/vibe-failsafe.sh status
