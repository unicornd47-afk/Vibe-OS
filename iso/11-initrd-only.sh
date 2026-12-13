#!/bin/sh
# 11-initrd-only.sh - (re)build only the live initramfs; squashfs must already exist. LF-only.
# Run as root:   sudo sh /models/vibeos/iso/11-initrd-only.sh
set -eu
BASE=/models/vibeos/iso
KVER=7.2.10-200.nobara.fc44.x86_64
mkdir -p /usr/lib/dracut/modules.d
cp -r "$BASE"/dracut-mods/* /usr/lib/dracut/modules.d/
dracut --kver "$KVER" --add 'dmsquash-live' --no-hostonly --force "$BASE/initramfs.img"
chmod 644 "$BASE/initramfs.img" "$BASE/LiveOS/squashfs.img"
(cd "$BASE" && sha256sum LiveOS/squashfs.img initramfs.img > sha256-parts.txt)
du -sh "$BASE/LiveOS/squashfs.img" "$BASE/initramfs.img"
echo "INITRD DONE"
