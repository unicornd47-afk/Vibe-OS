#!/usr/bin/env python3
"""pwrfast.py - fast serial-login poweroff test: boot, login on ttyS0, power off.
Reads the guest's serial output and prints it at every step. stdlib only."""
import os
import socket
import subprocess
import time

SRC = "/models/vibeos/iso/src"
QEMU = SRC + "/tools/usr/bin/qemu-system-x86_64"
OVMF_CODE = SRC + "/tools/usr/share/OVMF/OVMF_CODE.fd"
OVMF_VARS = SRC + "/tools/usr/share/OVMF/OVMF_VARS.fd"
ISO = "/models/vibeos/iso/vibe-os-20261213-082004.iso"
MON = "/tmp/qemu-mon.sock"
SER = "/tmp/qemu-serial.sock"
VARS = "/tmp/OVMF_VARS.fd"


def read_ser(s, wait=2.0):
    s.settimeout(wait)
    out = b""
    try:
        while True:
            d = s.recv(65536)
            if not d:
                break
            out += d
    except socket.timeout:
        pass
    return out.decode("utf-8", "replace")


def main():
    for p in (MON, SER):
        subprocess.run(["rm", "-f", p])
    subprocess.run(["cp", "-f", OVMF_VARS, VARS], check=True)
    env = dict(os.environ, LD_LIBRARY_PATH=SRC + "/tools/usr/lib64")
    cmd = [QEMU, "-machine", "q35", "-accel", "kvm", "-m", "4096", "-smp", "4",
           "-L", SRC + "/tools/usr/share/qemu",
           "-drive", "if=pflash,format=raw,readonly=on,file=" + OVMF_CODE,
           "-drive", "if=pflash,format=raw,file=" + VARS,
           "-cdrom", ISO, "-boot", "d", "-display", "none", "-vga", "std", "-nic", "none",
           "-monitor", "unix:" + MON + ",server=on,wait=off",
           "-serial", "unix:" + SER + ",server=on,wait=off"]
    proc = subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    for _ in range(90):
        try:
            s.connect(SER)
            break
        except OSError:
            time.sleep(1)
    print("=== waiting for login prompt (60 s) ...")
    buf = ""
    for _ in range(60):
        buf += read_ser(s, 1.0)
        if "login:" in buf:
            break
    print("--- serial so far ---")
    print(buf[-800:])
    print("=== sending username")
    s.sendall(b"fedora\n")
    time.sleep(3)
    buf += read_ser(s, 2.0)
    print("--- after username ---")
    print(buf[-500:])
    print("=== sending password")
    pw = open("/models/vibeos/iso/pw.txt").read().strip()
    s.sendall(pw.encode() + b"\n")
    time.sleep(3)
    buf += read_ser(s, 2.0)
    print("--- after password ---")
    print(buf[-500:])
    print("=== sending sudo systemctl poweroff")
    s.sendall(b"sudo systemctl poweroff\n")
    time.sleep(3)
    buf += read_ser(s, 2.0)
    print("--- after poweroff cmd ---")
    print(buf[-500:])
    ok = False
    t0 = time.time()
    while time.time() - t0 < 60:
        time.sleep(5)
        if proc.poll() is not None:
            ok = True
            break
    print("GUEST-POWEROFF-OK" if ok else "GUEST-POWEROFF-FAILED")
    if not ok:
        try:
            s2 = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s2.connect(MON)
            s2.sendall(b"quit\n")
            s2.close()
        except Exception:
            proc.kill()
    try:
        proc.wait(timeout=20)
    except subprocess.TimeoutExpired:
        proc.kill()


if __name__ == "__main__":
    main()
