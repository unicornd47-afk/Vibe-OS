#!/usr/bin/env python3
"""fatread.py - independent FAT16 reader (verifies fatput output). stdlib only."""
import struct
import sys


def u16(b, o):
    return struct.unpack_from("<H", b, o)[0]


def main():
    img = open(sys.argv[1], "rb").read()
    bps = u16(img, 11)
    spc = img[13]
    rsvd = u16(img, 14)
    nfats = img[16]
    rootent = u16(img, 17)
    fatsz = u16(img, 22)
    print("bps", bps, "spc", spc, "rsvd", rsvd, "nfats", nfats, "rootent", rootent, "fatsz", fatsz)
    fat_off = rsvd * bps
    root_off = fat_off + nfats * fatsz * bps
    data_start = root_off + rootent * 32
    cluster_size = spc * bps

    def walk(off, depth, count):
        for i in range(count):
            e = off + i * 32
            first = img[e]
            if first == 0x00:
                return
            if first == 0xE5:
                continue
            name = img[e:e + 11].decode("ascii", "replace").strip()
            attr = img[e + 11]
            clus = u16(img, e + 26)
            size = struct.unpack_from("<I", img, e + 28)[0]
            if attr & 0x08:
                continue
            if img[e] == 0x2E:
                continue
            print("  " * depth + name + ("/" if attr & 0x10 else " (%d bytes)" % size) + " clus=%d" % clus)
            if attr & 0x10 and clus >= 2:
                walk(data_start + (clus - 2) * cluster_size, depth + 1, cluster_size // 32)

    walk(root_off, 0, rootent)


if __name__ == "__main__":
    main()
