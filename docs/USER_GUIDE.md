# Vibe OS - User Guide

Vibe OS is a self-contained, offline operating system built around a swarm of 32
Kuramoto oscillators driven by a local large language model. It boots from a single
ISO image into a framebuffer desktop - no installation, no internet, no accounts.

## What you get

| surface | what it is |
|---|---|
| Desktop (tty1) | the Swarm desktop: oscillators, system state, terminal, files and chat |
| F9 | chat with the Swarm (plain language) |
| F10 | built-in web browser (text view of pages served by the local app server) |
| F12 | Apps window: native C apps (calculator, primes, shader, ...) |

Apps run locally as small static binaries with hard runtime limits. The system
talks to itself every few minutes ("self talk") and logs it to the live feed at
`http://<host>:8090/selftalk/`.

## Booting the ISO

1. Write `vibe-os-<date>.iso` to a USB stick (or attach it to a virtual machine).
2. Boot the machine in UEFI mode.
3. Choose "Vibe OS - live, offline" in the boot menu (starts automatically after 5 s).
4. The desktop appears on its own. Everything runs from the medium; nothing is
   installed or changed on the machine. Writes go to memory and vanish on shutdown.

## Using the apps (F12)

- `primes` - primality test, prime lists, n-th prime, factorization (exact 64-bit)
- `calculator` - add, subtract, multiply, divide, modulo, power, square root (exact)
- `shader` - ray-traced sphere and sinus plasma as ASCII art
- `hello`, `html`, `calculator-web`, `3d_shader_app` - web apps (open in the browser)

Every action has sensible default values: select an action and press Run, or change
the fields first.

## The self-talk feed

The Swarm periodically answers "what are you experiencing right now?" and logs the
replies with timings. The live feed is available from any device on the network at
`http://<host>:8090/selftalk/` (auto-refreshes). The plain view
(`/selftalk/?plain=1`) is meant for the device's own text browser.

## Shutting down

- In the F9 chat: type `/shutdown` (or `/reboot`).
- On a shell: `sudo systemctl poweroff` (no password needed for the user account).

The live system handles Ctrl+Alt+Del as a clean poweroff as well.

## Troubleshooting

- GUI looks stuck: the model may be busy with a generation; wait a few seconds.
- Feed page empty in the browser on the device: use `/selftalk/?plain=1`.
- Run out of memory (tmpfs overlay): reboot - live state is not meant to persist.

## Safety

- Apps run with timeouts, memory limits and output caps. They are micro apps, not a
  security sandbox - see `docs/FALLBACK_AND_RECOVERY.md` in the SDK repository.
- The system is fully offline; nothing is uploaded anywhere.
