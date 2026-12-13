#!/bin/sh
# rollback-to-build24.sh - put GUI build 24 back as /models/vibeos/swarm-linux. LF-only.
# The file swap is atomic (cp + mv, safe while the old binary runs) and works as the owner of /models/vibeos.
# The running GUI keeps the old code until vibeos-gui.service restarts - that part needs root:
#   sudo systemctl restart vibeos-gui.service
set -eu
cd ${VIBE_BASE:-/models/vibeos}
SRC=swarm-linux.bak-build24
SHA=53bf842978e3c084d16f767b6648b68b5c2df1b726a4133e30faadf468fc0cf6
echo "$SHA  $SRC" | sha256sum -c
if [ -f swarm-linux ] && echo "$SHA  swarm-linux" | sha256sum -c --quiet 2>/dev/null; then echo "swarm-linux already is build 24 (swarm-linux-musl-24-cpuopt)"; exit 0; fi
[ -f swarm-linux.bak-build24 ] || cp -p swarm-linux swarm-linux.bak-build24
cp -p "$SRC" swarm-linux.swap-tmp.$$ && chmod 755 swarm-linux.swap-tmp.$$ && mv -f swarm-linux.swap-tmp.$$ swarm-linux
echo "$SHA  swarm-linux" | sha256sum -c
echo "installed build 24 (swarm-linux-musl-24-cpuopt) as swarm-linux. Load it with: sudo systemctl restart vibeos-gui.service"
