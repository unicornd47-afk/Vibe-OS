#!/usr/bin/env python3
"""integration_patch.py - the exact, minimal edits that wire vibe_runner into vibe-appserver.py and vibe-agent.py.

Single source of truth for INTEGRATION.md. It NEVER touches /models/vibeos itself: it reads two source files and writes
patched copies somewhere else (a staging dir), so Gerrit can diff and then install them deliberately.

  python3 integration_patch.py SRC_DIR DEST_DIR     # SRC_DIR holds vibe-agent.py + vibe-appserver.py
Every anchor must match exactly once, otherwise it aborts (so a changed upstream file can never be patched half-way).
"""
import os, sys

AGENT = [
    # 1) compile with the SDK header on the include path (build_static_app + _rebuild)
    ('"x86_64-linux-musl", sp, "-o", binp, "-lm"]', '"x86_64-linux-musl", "-I", BASE + "/sdk", sp, "-o", binp, "-lm"]'),
    ('"x86_64-linux-musl", sp, "-o", tmp, "-lm"]', '"x86_64-linux-musl", "-I", BASE + "/sdk", sp, "-o", tmp, "-lm"]'),
    # 1b) strip (-s): a vibe_app.h binary drops from ~1.1 MB (zig keeps compiler-rt/musl debug info) to ~59 KB; same code
    ('[ZIG, "cc", "-O2", "-static",', '[ZIG, "cc", "-O2", "-s", "-static",', 2),
    ('"toolchain": "zig 0.13.0 cc -O2 -static x86_64-linux-musl"', '"toolchain": "zig 0.13.0 cc -O2 -s -static x86_64-linux-musl"', 2),
    # 2) after a successful build: refresh app.json from the binary's --vibe-manifest when main.c uses vibe_app.h
    ('        res += " | GUI: %s" % notify_gui_open_app(str(name).strip().lower())[:120]\n',
     '        res += _capp_register(_app_dir(name)[1])\n        res += " | GUI: %s" % notify_gui_open_app(str(name).strip().lower())[:120]\n'),
    ('        return True, dt, "%s (%d bytes, %s ELF)" % (binp, os.path.getsize(binp), "static" if static else "DYNAMIC")\n',
     '        _capp_register(d)\n        return True, dt, "%s (%d bytes, %s ELF)" % (binp, os.path.getsize(binp), "static" if static else "DYNAMIC")\n'),
    # 3) registry + one tool per app (capp_<id>) + capp_list
    ('TOOLS["search_text"] = (grep_files, "alias of grep_files")\n',
     '''TOOLS["search_text"] = (grep_files, "alias of grep_files")

# --- vibe-app/1 C micro-apps: every apps/<id>/app.json with "schema": "vibe-app/1" becomes tool capp_<id> ---
sys.path.insert(0, BASE + "/sdk")
try:
    import vibe_runner
    CAPPS = vibe_runner.Registry(APPS)
except Exception as _e:  # SDK missing or broken: the agent keeps working without C-app tools
    vibe_runner = CAPPS = None
    sys.stderr.write("vibe_runner unavailable: %s\\n" % _e)


def refresh_capps():
    if CAPPS is None:
        return
    CAPPS.scan()
    for k in [k for k in TOOLS if k.startswith("capp_")]:
        del TOOLS[k]
    TOOLS.update(vibe_runner.agent_tools(CAPPS))


def _capp_register(d):
    """called after every successful C build; returns a short note for the build result"""
    try:
        if CAPPS is None or "vibe_app.h" not in open(os.path.join(d, "main.c"), encoding="utf-8", errors="replace").read():
            return ""
        m = vibe_runner.register(d)
        refresh_capps()
        return " | vibe-app/1 registered: tool capp_%s (%s)" % (m["id"].replace("-", "_"), ", ".join(a["name"] for a in m["actions"]))
    except Exception as e:
        return " | vibe-app/1 register FAILED: %s" % str(e)[:300]


refresh_capps()
'''),
    ('    tool_desc = "; ".join("%s(%s)" % (k, v[1]) for k, v in TOOLS.items())\n    system = SYSTEM % tool_desc\n',
     '    refresh_capps()\n    tool_desc = "; ".join("%s(%s)" % (k, v[1]) for k, v in TOOLS.items())\n    system = SYSTEM % tool_desc\n'),
    # 4) tell the model about the contract (details in sdk/PROMPT_TEMPLATE.md)
    ('Native apps: kind "c", plain C using only libc/libm, built statically (musl), then use_app runs it.\n',
     'Native apps: kind "c", plain C using only libc/libm, built statically (musl), then use_app runs it.\n'
     'Callable apps with a UI: #include "vibe_app.h" (read /models/vibeos/sdk/PROMPT_TEMPLATE.md first), implement vibe_action\n'
     'handlers; after a successful build the app is the tool capp_<id> (action, args) and has a page at /c-apps/<id>/.\n'),
]

APPSERVER = [
    ('agent = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(agent)\n',
     '''agent = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(agent)
sys.path.insert(0, "/models/vibeos/sdk")
try:
    import vibe_runner
    CAPPS = vibe_runner.Registry(APPS)  # reuse the agent's registry if you prefer: CAPPS = agent.CAPPS
except Exception as _e:
    vibe_runner = CAPPS = None
    sys.stderr.write("vibe_runner unavailable: %s\\n" % _e)
'''),
    ('        parts = urlsplit(self.path)\n        path = parts.path\n        if path == "/selftalk":\n',
     '''        parts = urlsplit(self.path)
        path = parts.path
        if CAPPS is not None and (path.startswith("/api/c-apps") or path.startswith("/c-apps")):
            r = vibe_runner.handle_request(CAPPS, "GET", self.path)
            if r:
                return self.send_body(r[0], r[2], r[1])
        if path == "/selftalk":
'''),
    ('            if a and a["kind"] in ("c", "python"):\n                if not path.endswith("/"):\n',
     '''            if a and CAPPS is not None and CAPPS.get(a["name"]):  # vibe-app/1 apps get the auto-rendered UI
                self.send_response(302); self.send_header("Location", "/c-apps/%s/" % a["name"]); self.send_header("Content-Length", "0"); self.end_headers(); return
            if a and a["kind"] in ("c", "python"):
                if not path.endswith("/"):
'''),
    ('        path = self.path.split("?", 1)[0]\n        m = re.match(r"^/api/run/',
     '''        path = self.path.split("?", 1)[0]
        if CAPPS is not None and path.startswith("/api/c-apps"):
            n = int(self.headers.get("Content-Length", "0") or 0)
            body = self.rfile.read(n) if 0 < n <= (1 << 20) else b""
            r = vibe_runner.handle_request(CAPPS, "POST", self.path, body)
            if r:
                return self.send_body(r[0], r[2], r[1])
        m = re.match(r"^/api/run/'''),
]


def apply(text, hunks, name):
    """hunk = (old, new) or (old, new, expected_count); every anchor must match exactly expected_count (default 1) times"""
    for h in hunks:
        old, new = h[0], h[1]
        want = h[2] if len(h) > 2 else 1
        n = text.count(old)
        if n != want:
            raise SystemExit("%s: anchor matched %d times (expected %d): %r" % (name, n, want, old[:70]))
        text = text.replace(old, new)
    return text


def main(argv):
    if len(argv) != 3:
        print(__doc__); return 2
    src, dst = argv[1], argv[2]
    os.makedirs(dst, exist_ok=True)
    for name, hunks in (("vibe-agent.py", AGENT), ("vibe-appserver.py", APPSERVER)):
        with open(os.path.join(src, name), encoding="utf-8", newline="") as f:
            t = apply(f.read(), hunks, name)
        with open(os.path.join(dst, name), "w", encoding="utf-8", newline="\n") as f:
            f.write(t)
        print("patched", name, "->", os.path.join(dst, name), "(%d hunks)" % len(hunks))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
