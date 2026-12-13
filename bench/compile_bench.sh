#!/bin/sh
# compile_bench.sh - exact wall-clock compile times and binary sizes for the reference app. Needs the zig toolchain (or VIBE_CC).
# usage: compile_bench.sh SCRATCH_DIR [RUNS=5]   (SCRATCH_DIR gets its own zig cache; production caches are never written)
set -eu
SDK=$(cd "$(dirname "$0")/.." && pwd)
W=$1; RUNS=${2:-5}
ZIG=${ZIG:-/models/vibeos/toolchain/zig/zig}
mkdir -p "$W"
export ZIG_LOCAL_CACHE_DIR="$W/cache-local"
now() { date +%s%N; }
ms() { echo $(( ($2 - $1) / 1000000 )); }
bench() { # label, cache-dir, output, extra flags...
  label=$1; cache=$2; out=$3; shift 3
  export ZIG_GLOBAL_CACHE_DIR=$cache ZIG_LOCAL_CACHE_DIR=$cache
  t0=$(now); "$ZIG" cc "$@" -o "$out" -lm; t1=$(now)
  echo "$label wall_ms=$(ms $t0 $t1) bytes=$(stat -c %s "$out")"
}
echo "# zig $($ZIG version)"
HELLO=$W/hello.c; printf '#include <stdio.h>\nint main(void){puts("hi");return 0;}\n' > "$HELLO"
rm -rf "$W/cache-cold"
bench "primes -O2 -static musl (COLD zig cache, first compile)" "$W/cache-cold" "$W/primes-cold" -O2 -static -target x86_64-linux-musl -I "$SDK/sdk" "$SDK/examples/primes/main.c"
i=1; while [ $i -le $RUNS ]; do
  bench "primes -O2 -static musl (warm cache) run $i" "$W/cache-cold" "$W/primes-O2" -O2 -static -target x86_64-linux-musl -I "$SDK/sdk" "$SDK/examples/primes/main.c"; i=$((i+1)); done
i=1; while [ $i -le $RUNS ]; do
  bench "primes -Os -s static musl (stripped, warm) run $i" "$W/cache-cold" "$W/primes-Os-s" -Os -s -static -target x86_64-linux-musl -I "$SDK/sdk" "$SDK/examples/primes/main.c"; i=$((i+1)); done
i=1; while [ $i -le $RUNS ]; do
  bench "hello -O2 -static musl (agent flags, baseline) run $i" "$W/cache-cold" "$W/hello-O2" -O2 -static -target x86_64-linux-musl "$HELLO"; i=$((i+1)); done
bench "hello -Os -s static musl" "$W/cache-cold" "$W/hello-Os-s" -Os -s -static -target x86_64-linux-musl "$HELLO"
bench "probe -O2 -static musl (warm)" "$W/cache-cold" "$W/probe-O2" -O2 -static -target x86_64-linux-musl -I "$SDK/sdk" "$SDK/examples/probe/main.c"
