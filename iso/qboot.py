#!/usr/bin/env python3
"""qboot.py - boot the Vibe OS ISO in QEMU (KVM, OVMF, headless) and capture
framebuffer screenshots via the monitor socket. stdlib only. LF-only."""
import os
import socket
import struct
import subprocess
import sys
import time
import zlib

BASE = "/models/vibeos/iso"
SRC = BASE + "/src"
QEMU = SRC + "/tools/usr/bin/qemu-system-x86_64"
OVMF_CODE = SRC + "/tools/usr/share/OVMF/OVMF_CODE.fd"
OVMF_VARS = SRC + "/tools/usr/share/OVMF/OVMF_VARS.fd"
ISO = BASE + "/vibe-os-20261213-082004.iso"
SOCK = "/tmp/qemu-mon.sock"
SERIAL_SOCK = "/tmp/qemu-serial.sock"
OUT = BASE + "/boottest"
VARS = "/tmp/OVMF_VARS.fd"


def sh(cmd):
    subprocess.run(cmd, shell=True, check=True)


def mon(cmd, wait=1.0):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(20)
    for _ in range(30):
        try:
            s.connect(SOCK)
            break
        except OSError:
            time.sleep(1)
    s.sendall((cmd + "\n").encode())
    time.sleep(wait)
    try:
        s.settimeout(1)
        buf = s.recv(65536)
    except Exception:
        buf = b""
    s.close()
    return buf


def ppm_to_png(path):
    d = open(path, "rb").read()
    # PPM P6: parse header
    pos = 0
    tokens = []
    while len(tokens) < 4:
        if d[pos] == 35:  # comment
            pos = d.index(b"\n", pos) + 1
            continue
        start = pos
        while pos < len(d) and d[pos] not in b" \t\n\r":
            pos += 1
        tokens.append(d[start:pos].decode())
        pos += 1
    assert tokens[0] == "P6", tokens[0]
    w, h, maxv = int(tokens[1]), int(tokens[2]), int(tokens[3])
    pix = d[pos:pos + w * h * 3]
    def chunk(t, data):
        c = struct.pack(">I", len(data)) + t + data
        return struct.pack(">I", zlib.crc32(t + data) & 0xFFFFFFFF) + c
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    raw = b""
    for y in range(h):
        raw += b"\x00" + pix[y * w * 3:(y + 1) * w * 3]
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
           + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))
    open(path + ".png", "wb").write(png)
    print("png:", path + ".png", w, "x", h, len(png), "bytes")


def main():
    sh("rm -rf " + OUT + " /tmp/qemu-serial.log /tmp/qemu-serial.sock; mkdir -p " + OUT)
    sh("cp -f " + OVMF_VARS + " " + VARS)
    env = dict(os.environ, LD_LIBRARY_PATH=SRC + "/tools/usr/lib64")
    cmd = [QEMU, "-machine", "q35", "-accel", "kvm", "-m", "4096", "-smp", "4",
           "-L", SRC + "/tools/usr/share/qemu",
           "-drive", "if=pflash,format=raw,readonly=on,file=" + OVMF_CODE,
           "-drive", "if=pflash,format=raw,file=" + VARS,
           "-cdrom", ISO,
           "-boot", "d", "-display", "none", "-vga", "std", "-nic", "none",
           "-monitor", "unix:" + SOCK + ",server=on,wait=off",
           "-serial", "unix:" + SERIAL_SOCK + ",server=on,wait=off"]
    proc = subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(12)
        mon("screendump " + OUT + "/01-grub.ppm", wait=1)
        print("captured: 01-grub")
        for name, wait in (("02-boot", 90), ("03-gui", 160)):
            time.sleep(wait)
            mon("screendump " + OUT + "/" + name + ".ppm", wait=1)
            print("captured:", name)
        # clean poweroff: log in on ttyS0 and run sudo systemctl poweroff
        # (NOPASSWD sudoers in the image). Password comes from the device-only
        # file /models/vibeos/iso/pw.txt (never committed).
        pw = ""
        try:
            pw = open("/models/vibeos/iso/pw.txt").read().strip()
        except OSError:
            pass
        if not pw:
            print("poweroff test skipped (no pw.txt)")
        else:
            print("poweroff test: logging in on ttyS0 ...")
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.settimeout(5)
            for _ in range(60):
                try:
                    s.connect(SERIAL_SOCK)
                    break
                except OSError:
                    time.sleep(1)
            s.sendall(b"\r")
            time.sleep(2)
            s.sendall(b"fedora\r")
            time.sleep(4)
            s.sendall(pw.encode() + b"\r")
            time.sleep(4)
            s.sendall(b"sudo systemctl poweroff\r")
            t0 = time.time()
            ok = False
            while time.time() - t0 < 120:
                time.sleep(5)
                if proc.poll() is not None:
                    ok = True
                    break
            print("GUEST-POWEROFF-OK after %d s" % int(time.time() - t0) if ok else "GUEST-POWEROFF-FAILED (forcing quit)")
            try:
                s.close()
            except Exception:
                pass
            if not ok:
                mon("quit")
    finally:
        time.sleep(2)
        proc.wait(timeout=30)
    for f in ("01-grub.ppm", "02-boot.ppm", "03-gui.ppm"):
        p = OUT + "/" + f
        if os.path.exists(p) and os.path.getsize(p) > 100:
            ppm_to_png(p)
    if os.path.exists("/tmp/qemu-serial.sock"):
        print("serial socket cleaned up")
    tail = ""
    if os.path.exists("/tmp/qemu-serial.log"):
        tail = open("/tmp/qemu-serial.log", "rb").read()[-600:].decode("utf-8", "replace")
    print("--- serial tail ---")
    print(tail)


if __name__ == "__main__":
    main()
