#!/usr/bin/env python3
"""fatdump.py - dump FAT16 internals of an image for debugging."""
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
    fat_off = rsvd * bps
    root_off = fat_off + nfats * fatsz * bps
    data_start = root_off + rootent * 32
    cs = spc * bps
    print("bps", bps, "spc", spc, "rsvd", rsvd, "nfats", nfats, "rootent", rootent, "fatsz", fatsz)
    print("fat[0..8]:", [hex(u16(img, fat_off + c * 2)) for c in range(9)])
    print("root entries:")
    for i in range(4):
        e = root_off + i * 32
        first = img[e]
        name = img[e:e + 11].decode("ascii", "replace").replace("\x00", ".").strip()
        attr = img[e + 11]
        clus = u16(img, e + 26)
        size = struct.unpack_from("<I", img, e + 28)[0]
        print("  slot", i, "first=0x%02x name=%r attr=0x%02x clus=%d size=%d" % (first, name, attr, clus, size))
    for c in (2, 3):
        off = data_start + (c - 2) * cs
        print("cluster", c, "first 64 bytes:")
        print(" ", img[off:off + 64].hex())


if __name__ == "__main__":
    main()
