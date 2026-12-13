#!/bin/sh
# rollback-c-sdk.sh - undo the vibe-app/1 C micro-app SDK rollout. LF-only.
# usage: /models/vibeos/backups/rollback-c-sdk.sh [BACKUP_DIR]   (default: newest /models/vibeos/backups/pre-c-sdk-*)
#        add --dry-run as the last argument to only print what would happen.
# What it does (nothing is deleted - removed items are MOVED into BACKUP_DIR/rolled-back-<ts>/):
#   1. verifies the sha256 of the backed-up vibe-agent.py / vibe-appserver.py (BACKUP_DIR/SHA256SUMS)
#   2. moves the current (patched) files aside and puts the backups back atomically (cp + mv, safe for running code)
#   3. moves /models/vibeos/sdk and /models/vibeos/apps/primes aside (the old code ignores them anyway)
#   4. py_compiles the restored files
# Running processes keep the code they loaded; restart the app server / bridge afterwards to load the old code:
#   stop vibe-appserver.py + qwen30b-server.py (SIGTERM) and restart vibeos-gui.service as root - start-vibeos.sh starts both again
set -eu
BASE=${VIBE_BASE:-/models/vibeos}   # VIBE_BASE is only for tests
DRY=0
for a in "$@"; do [ "$a" = "--dry-run" ] && DRY=1; done
B=""
for a in "$@"; do [ "$a" != "--dry-run" ] && B=$a; done
if [ -z "$B" ]; then B=$(ls -1d "$BASE"/backups/pre-c-sdk-* 2>/dev/null | sort | tail -n 1); fi
[ -n "$B" ] && [ -d "$B" ] || { echo "rollback: no backup dir found" >&2; exit 1; }
echo "rollback: using backup $B"
(cd "$B" && sha256sum -c SHA256SUMS) || { echo "rollback: ABORT - backup failed sha256 check, nothing changed" >&2; exit 1; }
T=$(date +%Y%m%d-%H%M%S)
AS="$B/rolled-back-$T"
run() { if [ $DRY = 1 ]; then echo "would: $*"; else "$@"; fi; }
run mkdir -p "$AS"
for f in vibe-agent.py vibe-appserver.py; do
  if [ -f "$BASE/$f" ] && [ "$(sha256sum < "$BASE/$f")" = "$(sha256sum < "$B/$f")" ]; then echo "rollback: $f already original"; continue; fi
  [ -f "$BASE/$f" ] && run cp -p "$BASE/$f" "$AS/$f"
  run cp -p "$B/$f" "$BASE/$f.rb-tmp.$$"
  run mv -f "$BASE/$f.rb-tmp.$$" "$BASE/$f"
  echo "rollback: restored $f"
done
for d in sdk apps/primes; do
  if [ -e "$BASE/$d" ]; then run mv "$BASE/$d" "$AS/$(echo "$d" | tr / _)"; echo "rollback: moved $BASE/$d -> $AS/"; fi
done
if [ $DRY = 0 ]; then
  for f in vibe-agent.py vibe-appserver.py; do
    python3 -c "import py_compile,sys; py_compile.compile(sys.argv[1], cfile='/tmp/.rb-$$.pyc', doraise=True)" "$BASE/$f"
  done
  rm -f "/tmp/.rb-$$.pyc"
  (cd "$B" && sha256sum -c SHA256SUMS >/dev/null) && echo "rollback: done, restored files compile; patched versions kept in $AS"
fi
echo "rollback: restart the app server + bridge (as root) to load the old code, e.g. stop both Python services and: systemctl restart vibeos-gui.service"
