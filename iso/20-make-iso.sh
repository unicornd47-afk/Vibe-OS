#!/bin/sh
# 20-make-iso.sh - assemble the bootable Vibe OS UEFI live ISO. LF-only. Runs as fedora (no root).
# Requires 10-prepare-root.sh to have produced LiveOS/squashfs.img and initramfs.img.
set -eu
BASE=/models/vibeos/iso
T=$BASE/src/tools
export LD_LIBRARY_PATH=$T/usr/lib64
KVER=7.2.10-200.nobara.fc44.x86_64
STAMP=$(date +%Y%m%d-%H%M%S)
OUT=$BASE/vibe-os-$STAMP.iso
ROOT=$BASE/iso-root
rm -rf "$ROOT"
mkdir -p "$ROOT/LiveOS" "$ROOT/boot/grub/x86_64-efi" "$ROOT/EFI/BOOT"
[ -f "$ROOT/LiveOS/squashfs.img" ] || cp "$BASE/LiveOS/squashfs.img" "$ROOT/LiveOS/squashfs.img"
cp /boot/vmlinuz-"$KVER" "$ROOT/vmlinuz"
cp "$BASE/initramfs.img" "$ROOT/initramfs.img"
cp "$BASE/grub.cfg" "$ROOT/boot/grub/grub.cfg"
cp "$BASE"/src/grub-mod-out/usr/lib/grub/x86_64-efi/*.mod "$ROOT/boot/grub/x86_64-efi/"
cp "$BASE/grub/efi/BOOTX64.EFI" "$ROOT/EFI/BOOT/BOOTX64.EFI"
# UEFI boot image (FAT) for El Torito, with the standalone GRUB inside
dd if=/dev/zero of="$ROOT/efi.img" bs=1M count=16 2>/dev/null
mkfs.vfat -F 16 -n VIBEOS "$ROOT/efi.img" >/dev/null
python3 "$BASE/fatput.py" "$ROOT/efi.img" "$ROOT/EFI/BOOT/BOOTX64.EFI" /EFI/BOOT/BOOTX64.EFI
# ISO9660 with El Torito EFI boot entry
"$T/usr/bin/xorriso" -as mkisofs -R -J -iso-level 3 -V VIBEOS \
  -o "$OUT" -e efi.img -no-emul-boot "$ROOT"
sha256sum "$OUT" > "$OUT.sha256"
du -sh "$OUT"
echo "ISO: $OUT"
