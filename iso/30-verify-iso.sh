#!/bin/sh
# 30-verify-iso.sh - structural verification of the built ISO (no boot test). LF-only.
# Usage: sh 30-verify-iso.sh [iso-file]   (default: newest vibe-os-*.iso)
set -eu
BASE=/models/vibeos/iso
T=$BASE/src/tools
export LD_LIBRARY_PATH=$T/usr/lib64
ISO=${1:-$(ls -1t "$BASE"/vibe-os-*.iso | head -1)}
echo "verify: $ISO"
echo "--- ISO listing (key files)"
"$T/usr/bin/xorriso" -indev "$ISO" -ls 2>&1 | grep -E 'vmlinuz|initramfs|squashfs|grub\.cfg|BOOTX64|efi\.img' | head -8
echo "--- boot catalog"
"$T/usr/bin/xorriso" -indev "$ISO" -toc 2>&1 | grep -E 'El Torito|Boot catalog|VIBEOS|EFI' | head -5
echo "--- sha256"
sha256sum -c "$ISO.sha256"
ls -la "$ISO"
echo "VERIFY DONE"
