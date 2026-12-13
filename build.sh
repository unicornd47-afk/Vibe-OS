#!/bin/sh
# build.sh - build the example apps into an apps directory laid out like /models/vibeos/apps.
# usage: ./build.sh OUT_DIR [-s]      (-s = strip: -Os -s instead of -O2)
# compiler: $VIBE_CC (a command), else /models/vibeos/toolchain/zig/zig cc (static musl, same flags as vibe-agent.py), else gcc/cc.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
OUT=${1:?usage: build.sh OUT_DIR [-s]}
OPT="-O2"; [ "${2:-}" = "-s" ] && OPT="-Os -s"
ZIG=/models/vibeos/toolchain/zig/zig
if [ -n "${VIBE_CC:-}" ]; then CC=$VIBE_CC
elif [ -x "$ZIG" ]; then
  CC="$ZIG cc -static -target x86_64-linux-musl"
  export ZIG_GLOBAL_CACHE_DIR=${ZIG_GLOBAL_CACHE_DIR:-${TMPDIR:-/tmp}/vibe-zig-cache} ZIG_LOCAL_CACHE_DIR=${ZIG_LOCAL_CACHE_DIR:-${TMPDIR:-/tmp}/vibe-zig-cache}
else CC=$(command -v gcc || command -v cc); fi
for id in primes probe calculator shader; do
  mkdir -p "$OUT/$id"
  cp "$HERE/examples/$id/main.c" "$OUT/$id/main.c"
  $CC $OPT -I "$HERE/sdk" "$OUT/$id/main.c" -o "$OUT/$id/$id" -lm
  if [ -f "$HERE/examples/$id/app.json" ]; then cp "$HERE/examples/$id/app.json" "$OUT/$id/app.json"; fi
done
echo "built: $OUT"
