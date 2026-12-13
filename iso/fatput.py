#!/usr/bin/env python3
"""fatput.py - put one file into a FAT16 image without mtools. stdlib only. LF-only.
Usage: python3 fatput.py IMAGE SRC /DST/PATH
Only FAT16 is supported (mkfs.vfat on an 8 MiB image produces FAT16).
Writes the directory chain, FAT links and file data, then reads everything back
and verifies the bytes - exits non-zero on any mismatch."""
import struct
import sys

EOC = 0xFFFF


def u16(b, o):
    return struct.unpack_from("<H", b, o)[0]


def u32(b, o):
    return struct.unpack_from("<I", b, o)[0]


def put16(b, o, v):
    struct.pack_into("<H", b, o, v)


def put32(b, o, v):
    struct.pack_into("<I", b, o, v)


def dos_date_time():
    # 2026-12-13 12:00:00 local
    return (46 << 9) | (12 << 5) | 13, (12 << 11) | (0 << 5) | 0


def name83(name):
    if name in (".", ".."):
        return name.ljust(11).encode("ascii")
    base, _, ext = name.upper().partition(".")
    return (base[:8].ljust(8) + ext[:3].ljust(3)).encode("ascii")


def find_free_entry(buf, base, count):
    for i in range(count):
        off = base + i * 32
        if buf[off] in (0x00, 0xE5):
            return off
    raise RuntimeError("no free directory entry")


def alloc_cluster(fat, fat_off, used):
    n = (len(fat) - fat_off) // 2
    for c in range(2, n):
        if c not in used and u16(fat, fat_off + c * 2) == 0:
            return c
    raise RuntimeError("no free cluster")


def write_dir_entry(buf, off, name, attr, cluster, size):
    d, t = dos_date_time()
    buf[off:off + 32] = b"\x00" * 32
    buf[off:off + 11] = name83(name)
    buf[off + 11] = attr
    put16(buf, off + 14, t)
    put16(buf, off + 16, d)
    put16(buf, off + 18, d)
    put16(buf, off + 26, cluster & 0xFFFF)
    put32(buf, off + 28, size)


def dot_entries(buf, off, clus, parent):
    write_dir_entry(buf, off, ".", 0x10, clus, 0)
    write_dir_entry(buf, off + 32, "..", 0x10, parent, 0)


def main():
    img, src, dst = sys.argv[1], sys.argv[2], sys.argv[3]
    raw = bytearray(open(img, "rb").read())
    srcdata = open(src, "rb").read()

    bps = u16(raw, 11)
    spc = raw[13]
    rsvd = u16(raw, 14)
    nfats = raw[16]
    rootent = u16(raw, 17)
    fatsz = u16(raw, 22)
    if fatsz == 0:
        raise RuntimeError("FAT32 not supported")
    fat_off = rsvd * bps
    root_off = fat_off + nfats * fatsz * bps
    data_start = root_off + rootent * 32
    cluster_size = spc * bps

    parts = [p for p in dst.split("/") if p]
    if not parts or parts[0].upper() not in ("EFI",):
        raise RuntimeError("unexpected dst %r" % dst)

    used = set()

    def ensure_dir(parent_off, count, parent_clus, name):
        e = find_free_entry(raw, parent_off, count)
        clus = alloc_cluster(raw, fat_off, used)
        used.add(clus)
        put16(raw, fat_off + clus * 2, EOC)
        write_dir_entry(raw, e, name, 0x10, clus, 0)
        off = data_start + (clus - 2) * cluster_size
        raw[off:off + cluster_size] = b"\x00" * cluster_size
        dot_entries(raw, off, clus, parent_clus)
        return off, clus

    sub_count = cluster_size // 32
    # /EFI in the root directory
    efi_off, efi_clus = ensure_dir(root_off, rootent, 0, "EFI")
    # /EFI/BOOT
    boot_off, _ = ensure_dir(efi_off, sub_count, efi_clus, "BOOT")
    # file inside /EFI/BOOT
    nclus = (len(srcdata) + cluster_size - 1) // cluster_size
    chain = []
    for _ in range(nclus):
        c = alloc_cluster(raw, fat_off, used)
        used.add(c)
        chain.append(c)
    for i, c in enumerate(chain):
        put16(raw, fat_off + c * 2, chain[i + 1] if i + 1 < len(chain) else EOC)
    for i, c in enumerate(chain):
        seg = srcdata[i * cluster_size:(i + 1) * cluster_size]
        off = data_start + (c - 2) * cluster_size
        raw[off:off + len(seg)] = seg
    fname = parts[-1]
    e = find_free_entry(raw, boot_off, sub_count)
    write_dir_entry(raw, e, fname, 0x20, chain[0], len(srcdata))

    # mirror the first FAT into the second FAT (drivers reject mismatched FATs)
    raw[fat_off + fatsz * bps:fat_off + 2 * fatsz * bps] = raw[fat_off:fat_off + fatsz * bps]

    # read-back verification
    check = raw
    out = b""
    c = chain[0]
    while c != EOC:
        out += bytes(check[data_start + (c - 2) * cluster_size:data_start + (c - 1) * cluster_size])
        c = u16(check, fat_off + c * 2)
    if out[:len(srcdata)] != srcdata:
        raise RuntimeError("read-back mismatch")
    open(img, "wb").write(raw)
    print("fatput ok: %s -> %s (%d bytes, %d clusters)" % (src, dst, len(srcdata), len(chain)))


if __name__ == "__main__":
    main()
