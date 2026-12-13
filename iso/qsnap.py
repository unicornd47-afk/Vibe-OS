#!/usr/bin/env python3
"""qsnap.py - grab screenshots from the running QEMU instance, then test clean
poweroff via Ctrl+Alt+Del (systemd path). stdlib only. LF-only."""
import os
import socket
import struct
import subprocess
import time
import zlib

SOCK = "/tmp/qemu-mon.sock"
OUT = "/models/vibeos/iso/boottest"


def mon(cmd, wait=1.0):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(20)
    s.connect(SOCK)
    s.sendall((cmd + "\n").encode())
    time.sleep(wait)
    try:
        s.settimeout(1)
        s.recv(65536)
    except Exception:
        pass
    s.close()


def ppm_to_png(path):
    d = open(path, "rb").read()
    pos = 0
    tokens = []
    while len(tokens) < 4:
        if d[pos] == 35:
            pos = d.index(b"\n", pos) + 1
            continue
        start = pos
        while pos < len(d) and d[pos] not in b" \t\n\r":
            pos += 1
        tokens.append(d[start:pos].decode())
        pos += 1
    if tokens[0] != "P6":
        print("not P6:", tokens[0], len(d))
        return
    w, h = int(tokens[1]), int(tokens[2])
    pix = d[pos:pos + w * h * 3]

    def chunk(t, data):
        c = struct.pack(">I", len(data)) + t + data
        return struct.pack(">I", zlib.crc32(t + data) & 0xFFFFFFFF) + c
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    raw = b""
    for y in range(h):
        raw += b"\x00" + pix[y * w * 3:(y + 1) * w * 3]
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))
    open(path + ".png", "wb").write(png)
    print("png:", path + ".png", w, "x", h, len(png), "bytes")


def qemu_alive():
    p = subprocess.run(["pgrep", "-f", "qemu-system-x86_64"], capture_output=True, text=True)
    return p.returncode == 0


def main():
    mon("screendump " + OUT + "/03-gui.ppm", wait=2)
    print("captured 03-gui")
    # clean poweroff test: Ctrl+Alt+Del -> systemd handles it -> ACPI poweroff
    mon("sendkey ctrl-alt-delete")
    print("sent ctrl-alt-delete, waiting for guest to power off ...")
    t0 = time.time()
    ok = False
    while time.time() - t0 < 120:
        time.sleep(5)
        if not qemu_alive():
            ok = True
            break
    if ok:
        print("SHUTDOWN-OK after %d s" % int(time.time() - t0))
    else:
        print("SHUTDOWN-TIMEOUT after 120 s - qemu still running")
        mon("quit")
    for f in ("03-gui.ppm",):
        p = OUT + "/" + f
        if os.path.exists(p) and os.path.getsize(p) > 100:
            ppm_to_png(p)
    tail = open("/tmp/qemu-serial.log", "rb").read()[-400:].decode("utf-8", "replace")
    print("--- serial tail ---")
    print(tail)


if __name__ == "__main__":
    main()
