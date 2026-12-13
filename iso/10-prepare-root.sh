#!/bin/sh
# 10-prepare-root.sh - build the live rootfs (squashfs) and initramfs for the Vibe OS ISO. LF-only.
# Run as root:   sudo sh /models/vibeos/iso/10-prepare-root.sh
# Root is required for mksquashfs (ownership/xattrs) and dracut. No reboot, no shutdown.
# Output: /models/vibeos/iso/LiveOS/squashfs.img, /models/vibeos/iso/initramfs.img, sha256-parts.txt
set -eu
BASE=/models/vibeos/iso
T=$BASE/src/tools
export LD_LIBRARY_PATH=$T/usr/lib64
KVER=7.2.10-200.nobara.fc44.x86_64

mkdir -p /usr/lib/dracut/modules.d "$BASE/LiveOS"
cp -r "$BASE"/dracut-mods/* /usr/lib/dracut/modules.d/
echo "[1/2] mksquashfs of / (zstd level 3, includes /models, excludes runtime dirs and the iso dir itself)"
"$T/usr/bin/mksquashfs" / "$BASE/LiveOS/squashfs.img" -noappend -comp zstd -Xcompression-level 3 \
  -e /proc /sys /dev /run /tmp /var/tmp /boot/efi /lost+found etc/fstab \
     /models/vibeos/iso /models/vibeos/failsafe/snapshots
echo "[2/2] dracut (dmsquash-live, generic, no hostonly)"
dracut --kver "$KVER" --add 'dmsquash-live' --no-hostonly --force "$BASE/initramfs.img"
chmod 644 "$BASE/initramfs.img" "$BASE/LiveOS/squashfs.img"
(cd "$BASE" && sha256sum LiveOS/squashfs.img initramfs.img > sha256-parts.txt)
du -sh "$BASE/LiveOS/squashfs.img" "$BASE/initramfs.img"
echo "PREPARE DONE"
