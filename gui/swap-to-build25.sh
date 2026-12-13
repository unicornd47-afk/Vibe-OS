#!/bin/sh
# swap-to-build25.sh - install GUI build 25 (F12 native vibe-app/1 UI) as /models/vibeos/swarm-linux. LF-only.
# The file swap is atomic (cp + mv, safe while the old binary runs) and works as the owner of /models/vibeos.
# The running GUI keeps the old code until vibeos-gui.service restarts - that part needs root:
#   sudo systemctl restart vibeos-gui.service
set -eu
cd ${VIBE_BASE:-/models/vibeos}
SRC=swarm-linux-musl-25-capp
SHA=cfc709ef7069f73d4600819235415d09a254b82826ec5c25fd869081a53827ec
echo "$SHA  $SRC" | sha256sum -c
if [ -f swarm-linux ] && echo "$SHA  swarm-linux" | sha256sum -c --quiet 2>/dev/null; then echo "swarm-linux already is build 25 (swarm-linux-musl-25-capp)"; exit 0; fi
[ -f swarm-linux.bak-build24 ] || cp -p swarm-linux swarm-linux.bak-build24
cp -p "$SRC" swarm-linux.swap-tmp.$$ && chmod 755 swarm-linux.swap-tmp.$$ && mv -f swarm-linux.swap-tmp.$$ swarm-linux
echo "$SHA  swarm-linux" | sha256sum -c
echo "installed build 25 (swarm-linux-musl-25-capp) as swarm-linux. Load it with: sudo systemctl restart vibeos-gui.service"
