# Building the Vibe OS ISO

The bootable UEFI live ISO is built entirely on the Vibe OS machine itself. The
pipeline lives in `iso/` of this repository.

Measured on the reference host (i5-13500H, 16 threads, NVMe, zig 0.13.0):

| step | what | time (measured 2026-12-13) | root |
|---|---|---|---|
| `10-prepare-root.sh` | squashfs of `/` (zstd level 3, 222k files, incl. 22 GB model) + dracut initramfs | ~4 min | yes |
| `20-make-iso.sh` | GRUB EFI, ESP (FAT16), ISO9660 assembly | ~7 min | no |
| `30-verify-iso.sh` | structure, boot catalog, sha256 | ~1 min | no |
| `qboot.py` | boots the ISO in QEMU (KVM + OVMF), screenshots, Ctrl+Alt+Del poweroff test | ~4 min | no |

Result: `vibe-os-<date>.iso`, ~24.2 GB (dominated by the quantized 22 GB model;
the system itself is ~1 GB). SHA-256 is written next to the ISO.

## Preparation (once, root)

The machine has no package manager, so the build tools are extracted from Fedora
rpm files into `iso/src/tools/` (mksquashfs, unsquashfs, xorriso, mtools,
grub2-mkimage + modules, OVMF, QEMU 10 with its libraries). `iso/src/fetchpkgs.py`
automates the downloads; `iso/src/rpmx.py` extracts rpms without rpm; `fixqemu.py`
resolves QEMU's shared libraries iteratively. The dracut live modules
(`70dmsquash-live`, `70img-lib`, squash set) come from the dracut-ng source tree.

## Build

```sh
sudo sh /models/vibeos/iso/10-prepare-root.sh
sh /models/vibeos/iso/20-make-iso.sh
sh /models/vibeos/iso/30-verify-iso.sh /models/vibeos/iso/vibe-os-<date>.iso
```

## Boot test (QEMU, no root)

```sh
python3 /models/vibeos/iso/qboot.py
```

This boots the ISO with OVMF firmware, captures `01-grub`, `02-boot`, `03-gui`
screenshots and finishes with a clean poweroff via Ctrl+Alt+Del. The test needs
`/dev/kvm` (the machine's virtualization), otherwise it falls back to slow
emulation.

## Notes

- `fatput.py` writes the EFI System Partition image (FAT16) without mtools; it
  verifies every byte by reading the image back.
- The ESP must be FAT16 (`mkfs.vfat -F 16`, >= 12 MB) - smaller images become
  FAT12 and fail with OVMF.
- GRUB is built as a standalone EFI binary with an embedded config that searches
  for the volume label `VIBEOS`.
- The squashfs snapshots the running system, so rebuild it whenever the OS
  changes (it is *not* rebuilt by `20-make-iso.sh`).
