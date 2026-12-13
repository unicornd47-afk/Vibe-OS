#!/bin/sh
# rollout-c-sdk.sh - install the vibe-app/1 C micro-app SDK into /models/vibeos (runs as the owner of /models/vibeos, no sudo). LF-only.
# usage: sh integration/rollout-c-sdk.sh REPO_DIR      (REPO_DIR = this repository: sdk/, examples/, integration/)
# Steps: backup -> sdk/ -> patched vibe-agent.py + vibe-appserver.py (atomic cp+mv) -> rollback script -> build + register apps/primes.
# Running processes are NOT restarted here; they keep their loaded code until the app server / bridge restart.
set -eu
SRC=$(cd "${1:?usage: rollout-c-sdk.sh SDK_SRC_DIR}" && pwd)
BASE=${VIBE_BASE:-/models/vibeos}   # VIBE_BASE is only for tests
T=$(date +%Y%m%d-%H%M%S)
B=$BASE/backups/pre-c-sdk-$T
mkdir -p "$B"
cp -p "$BASE/vibe-agent.py" "$BASE/vibe-appserver.py" "$B/"
(cd "$B" && sha256sum vibe-agent.py vibe-appserver.py > SHA256SUMS)
ls -la "$BASE" "$BASE/apps" > "$B/listing-before.txt"
echo "backup: $B"
# patch the files we just backed up (single source of truth: integration_patch.py)
python3 "$SRC/integration/integration_patch.py" "$B" "$B/patched"
for f in vibe-agent.py vibe-appserver.py; do
  python3 -c "import py_compile,sys; py_compile.compile(sys.argv[1], cfile=sys.argv[1]+'c', doraise=True)" "$B/patched/$f"
done
rm -f "$B/patched/"*.pyc
mkdir -p "$BASE/sdk"
for f in vibe_app.h vibe_runner.py app.schema.json PROMPT_TEMPLATE.md; do cp "$SRC/sdk/$f" "$BASE/sdk/$f"; done
echo "installed: $BASE/sdk"
for f in vibe-agent.py vibe-appserver.py; do
  cp -p "$B/patched/$f" "$BASE/$f.ro-tmp.$$" && chmod 755 "$BASE/$f.ro-tmp.$$" && mv -f "$BASE/$f.ro-tmp.$$" "$BASE/$f"
  echo "patched: $BASE/$f"
done
cp "$SRC/integration/rollback-c-sdk.sh" "$BASE/backups/rollback-c-sdk.sh" && chmod 755 "$BASE/backups/rollback-c-sdk.sh"
echo "rollback script: $BASE/backups/rollback-c-sdk.sh $B"
# reference app: static musl, -Os -s
P=$BASE/apps/primes
mkdir -p "$P"
cp "$SRC/examples/primes/main.c" "$P/main.c"
t0=$(date +%s%N)
ZIG_GLOBAL_CACHE_DIR=$BASE/toolchain/cache ZIG_LOCAL_CACHE_DIR=$BASE/toolchain/cache \
  "$BASE/toolchain/zig/zig" cc -Os -s -static -target x86_64-linux-musl -I "$BASE/sdk" "$P/main.c" -o "$P/primes.tmp" -lm
t1=$(date +%s%N)
mv -f "$P/primes.tmp" "$P/primes"
echo "built: $P/primes $(wc -c < "$P/primes") bytes in $(( (t1 - t0) / 1000000 )) ms"
python3 "$BASE/sdk/vibe_runner.py" register "$P" > /dev/null && echo "registered: $P/app.json"
echo "done. backup=$B"
