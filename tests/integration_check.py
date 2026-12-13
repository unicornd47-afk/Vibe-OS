#!/usr/bin/env python3
"""integration_check.py - proves the integration blueprint works WITHOUT touching /models/vibeos.
Stages patched COPIES of vibe-agent.py / vibe-appserver.py / vibe_llm.py in a scratch root (every '/models/vibeos' path is
rewritten to that root, the staged appserver binds 127.0.0.1 on a scratch port), then drives them over real HTTP.
  python3 integration_check.py SRC_DIR SCRATCH_ROOT [PORT]
If SCRATCH_ROOT/toolchain/zig/zig exists the staged agent really compiles main.c through build_static_app (zig cc -I sdk)."""
import importlib.util, json, os, shutil, subprocess, sys, time, urllib.request

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # SDK root
src, root = sys.argv[1], os.path.abspath(sys.argv[2])
port = int(sys.argv[3]) if len(sys.argv) > 3 else 18091
OK = []


def check(cond, what):
    OK.append(bool(cond)); print(("PASS " if cond else "FAIL ") + what)


for d in ("apps", "sdk", "workspace", "memory", "failsafe"):
    os.makedirs(os.path.join(root, d), exist_ok=True)
for f in ("vibe_app.h", "vibe_runner.py"):
    shutil.copy(os.path.join(HERE, "sdk", f), os.path.join(root, "sdk", f))
subprocess.run([sys.executable, os.path.join(HERE, "integration", "integration_patch.py"), src, os.path.join(root, ".patched")], check=True, capture_output=True)
shutil.copy(os.path.join(src, "vibe_llm.py"), os.path.join(root, ".patched", "vibe_llm.py"))
for f in ("vibe-agent.py", "vibe-appserver.py", "vibe_llm.py"):
    t = open(os.path.join(root, ".patched", f), encoding="utf-8").read().replace("/models/vibeos", root).replace('("0.0.0.0", PORT)', '("127.0.0.1", PORT)')
    open(os.path.join(root, f), "w", newline="\n").write(t)
if os.environ.get("VIBE_ZIG_DIR"):  # real toolchain, read-only: symlink to the zig dir; the cache stays in the scratch root
    os.makedirs(os.path.join(root, "toolchain", "cache"), exist_ok=True)
    if not os.path.exists(os.path.join(root, "toolchain", "zig")): os.symlink(os.environ["VIBE_ZIG_DIR"], os.path.join(root, "toolchain", "zig"))
sys.path.insert(0, root)
spec = importlib.util.spec_from_file_location("vibe_agent_staged", os.path.join(root, "vibe-agent.py"))
agent = importlib.util.module_from_spec(spec); spec.loader.exec_module(agent)
agent.notify_gui_open_app = lambda name: "(GUI notify stubbed: the staging check must never poke the live swarm-linux UDP port)"
check(agent.CAPPS is not None, "staged agent imports vibe_runner and creates the registry")

main_c = open(os.path.join(HERE, "examples", "primes", "main.c")).read()
hello = '#include <stdio.h>\nint main(void){puts("hi");return 0;}\n'
if os.path.exists(agent.ZIG):
    t0 = time.time(); res = agent.build_static_app("primes", "c", source=main_c); dt = time.time() - t0
    print("build_static_app(primes) ->", res[:260], "| wall %.2fs" % dt)
    check(res.startswith("built") and "vibe-app/1 registered: tool capp_primes" in res, "agent build_static_app compiles vibe_app.h source (zig cc -I sdk) and auto-registers it")
    sz = os.path.getsize(os.path.join(root, "apps", "primes", "primes"))
    check(sz < 200000, "agent build is stripped (-s): primes binary %d bytes < 200 KB" % sz)
    res2 = agent.build_static_app("hello", "c", source=hello)
    check(res2.startswith("built") and "vibe-app/1" not in res2, "legacy plain-C app still builds unchanged and is NOT registered as vibe-app")
    check("hi" in agent.use_app("hello"), "legacy use_app hello still works")
else:
    print("(no zig in scratch root: building with build.sh instead)")
    subprocess.run([os.path.join(HERE, "build.sh"), os.path.join(root, "apps")], check=True, capture_output=True)
    for i in ("primes", "probe"): agent.vibe_runner.register(os.path.join(root, "apps", i))
agent.refresh_capps()
check("capp_primes" in agent.TOOLS and "capp_list" in agent.TOOLS, "TOOLS contains capp_primes + capp_list")
out = json.loads(agent.TOOLS["capp_primes"][0](action="factorize", args={"n": 600851475143}))
check(out["ok"] and out["result"]["factors"][-1] == {"p": 6857, "e": 1}, "agent tool capp_primes factorize(600851475143) -> 6857 largest")
check("is_prime(n:int!)" in agent.TOOLS["capp_primes"][1], "tool description lists actions and params")
check("capp_primes" in " ".join(agent.TOOLS) and "vibe_app.h" in agent.SYSTEM, "SYSTEM prompt mentions the contract")

env = dict(os.environ, VIBE_APP_PORT=str(port))
srv = subprocess.Popen([sys.executable, os.path.join(root, "vibe-appserver.py")], env=env, stderr=open(os.path.join(root, "appserver.err"), "w"))
base = "http://127.0.0.1:%d" % port
def http(path, body=None):
    r = urllib.request.Request(base + path, data=body, method="POST" if body is not None else "GET", headers={"Content-Type": "application/json"})
    class NoRedir(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k): return None
    try:
        with urllib.request.build_opener(NoRedir).open(r, timeout=20) as f: return f.status, f.read(), dict(f.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers)
try:
    for _ in range(50):
        try: http("/api/apps"); break
        except Exception: time.sleep(0.1)
    s, b, _ = http("/api/apps"); check(s == 200 and any(a["name"] == "primes" for a in json.loads(b)["apps"]), "existing GET /api/apps still works")
    s, b, _ = http("/api/c-apps"); check(s == 200 and [a["id"] for a in json.loads(b)["apps"]].count("primes") == 1, "GET /api/c-apps lists primes")
    s, b, _ = http("/api/c-apps/primes/call/nth_prime", b'{"n":10001}'); check(s == 200 and json.loads(b)["result"]["prime"] == 104743, "POST /api/c-apps/primes/call/nth_prime -> 104743")
    s, b, h = http("/c-apps/primes/"); check(s == 200 and b"APP_ID=" in b and h.get("Content-Type", "").startswith("text/html"), "GET /c-apps/primes/ serves the auto-rendered page")
    s, b, h = http("/primes/"); check(s == 302 and h.get("Location") == "/c-apps/primes/", "GET /primes/ redirects vibe-app/1 apps to the rendered page")
    if os.path.exists(os.path.join(root, "apps", "hello")):
        s, b, _ = http("/api/run/hello", b'{"args":""}'); check(s == 200 and json.loads(b)["stdout"].strip() == "hi", "legacy POST /api/run/hello unchanged")
        s, b, h = http("/hello/"); check(s == 200 and b"hello" in b, "legacy runner page for hello unchanged")
    s, b, _ = http("/api/c-apps/primes/call/is_prime", b"{bad"); check(s == 400, "bad JSON -> 400")
finally:
    srv.terminate(); srv.wait(5)
print("%d/%d integration checks passed" % (sum(OK), len(OK)))
sys.exit(0 if all(OK) else 1)
