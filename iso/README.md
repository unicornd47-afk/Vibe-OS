# Vibe OS ISO pipeline

Builds a bootable UEFI live ISO of the installed Vibe OS system (framebuffer GUI,
LLM bridge, app server, C micro-app SDK, model and toolchain), fully offline.

## Layout

| file | what it does | root needed |
|---|---|---|
| `10-prepare-root.sh` | squashfs of `/` (zstd level 3, includes `/models`, excludes `/etc/fstab` so the live system boots on any machine) + dracut initramfs (dmsquash-live) | yes |
| `11-initrd-only.sh` | dracut initramfs only (dmsquash-live, no livenet), chmod 644 outputs | yes |
| `20-make-iso.sh` | GRUB EFI image (`embed.cfg` embedded), `efi.img` (FAT16 ESP via `fatput.py`, no mtools), ISO9660 assembly with xorriso | no |
| `30-verify-iso.sh` | structural verification, squashfs superblock check, sha256 | no |
| `grub.cfg` / `embed.cfg` | boot menu of the ISO / config embedded in the GRUB binary (serial console included) | - |
| `fatput.py` / `fatread.py` / `fatdump.py` | FAT16 ESP writer, independent reader, debug dump | - |
| `qboot.py` / `qsnap.py` / `pwrfast.py` | QEMU boot test (screenshots + ttyS0 login + clean poweroff), snapshot helpers | - |
| `dracut-mods/` | live boot modules (70dmsquash-live, 70img-lib, squash set) from dracut-ng 108 | - |
| `src/` | downloaded sources and extracted tool rpms (build-time only, not part of the ISO) | - |

## Build

```sh
sudo sh /models/vibeos/iso/10-prepare-root.sh   # squashfs + initramfs (~5 min)
sh /models/vibeos/iso/20-make-iso.sh            # efi.img + ISO assembly (~7 min)
sh /models/vibeos/iso/30-verify-iso.sh /models/vibeos/iso/vibe-os-<date>.iso
python3 /models/vibeos/iso/qboot.py             # QEMU boot test with screenshots and poweroff
```

Measured on the reference host (i5-13500H, NVMe, 2026-12-13): squashfs 24.1 GB
(zstd level 3, 222k files, ~4 min), initramfs 59 MB, ISO 24.2 GB (sha256 is
written next to the ISO).

## Boot

UEFI boot from CD/DVD or a USB stick. GRUB boots the kernel with
`root=live:CDLABEL=VIBEOS rd.live.image console=ttyS0,115200`, the root filesystem
comes from `/LiveOS/squashfs.img` on the medium and writes go to a RAM overlay
(dracut default - no `rd.live.overlay` parameter, so no interactive prompt). The
Vibe OS GUI starts on tty1 automatically (vibeos-gui.service, multi-user.target).

## Shutdown

Verified on the QEMU boot test: log in as the user and run
`sudo systemctl poweroff` (passwordless via `/etc/sudoers.d/99-fedora-power`,
included in the image), or use `/shutdown` in the F9 chat. The live system also
maps Ctrl+Alt+Del to poweroff.

## Notes

- The ISO size is dominated by the model (~22 GB, already quantized - compresses
  to roughly its own size).
- `/etc/fstab` is excluded from the squashfs so the live system never tries to
  mount the build host's partitions (`/boot/efi`, `/models`).
- The ESP must be FAT16 (>= 12 MB): smaller images become FAT12 and fail with
  OVMF. `fatput.py` writes `.`/`..` entries, the correct first-cluster offset
  (26) and mirrors both FATs; its output is verified by an independent reader
  (`fatread.py`) and by the kernel vfat driver (loop mount).
- The QEMU boot test needs `-machine q35` (pc + KVM fails to start the UEFI
  boot entry on this host) and the ISO is tested via `-cdrom`.
- Only step 1 needs root and it runs entirely on the device; nothing is rebooting.
- Tooling (mksquashfs, xorriso, mtools, grub2-mkimage) was extracted from Fedora 44
  rpms into `src/tools/` and runs with `LD_LIBRARY_PATH=src/tools/usr/lib64`.
