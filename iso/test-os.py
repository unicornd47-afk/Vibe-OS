#!/usr/bin/env python3
"""test-os.py - functional smoke test of all Vibe OS services. stdlib only.
Prints PASS/FAIL per check plus a summary. Safe: no writes outside /tmp, no restarts."""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

B = "http://127.0.0.1:8080"
A = "http://127.0.0.1:8090"
RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + (" | " + str(detail)[:110] if detail else ""))


def get(url, timeout=30):
    try:
        r = urllib.request.urlopen(url, timeout=timeout)
        return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


def post(url, body, timeout=120):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    try:
        r = urllib.request.urlopen(req, timeout=timeout)
        return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


def main():
    # --- GUI process ---
    p = subprocess.run(["pgrep", "-f", "swarm-linux --gui"], capture_output=True, text=True)
    check("GUI swarm-linux process alive", p.returncode == 0 and bool(p.stdout.strip()), p.stdout.strip()[:20])

    # --- bridge ---
    s, _ = get(B + "/health")
    check("bridge /health 200", s == 200)
    s, b = get(B + "/v1/models")
    check("bridge /v1/models 200", s == 200 and "model" in b)
    s, b = get(B + "/status")
    check("bridge /status 200", s == 200)

    # --- appserver ---
    s, b = get(A + "/")
    check("appserver / 200", s == 200 and "Vibe OS apps" in b)
    s, b = get(A + "/api/apps")
    names = sorted(a.get("name") for a in json.loads(b).get("apps", [])) if s == 200 else []
    check("api/apps lists 7 apps", s == 200 and len(names) == 7, names)
    s, b = get(A + "/api/c-apps")
    ids = sorted(a.get("id") for a in json.loads(b).get("apps", [])) if s == 200 else []
    check("api/c-apps lists 4 c-apps", s == 200 and len(ids) == 4, ids)

    # --- c-app actions ---
    s, b = post(A + "/api/c-apps/primes/call/is_prime", {"n": 97})
    d = json.loads(b)
    check("primes is_prime(97)=true", s == 200 and d.get("ok") and d.get("result", {}).get("is_prime") is True)
    s, b = post(A + "/api/c-apps/primes/call/list_primes", {})
    d = json.loads(b)
    check("primes list_primes defaults count=25", d.get("ok") and d.get("result", {}).get("count") == 25)
    s, b = post(A + "/api/c-apps/primes/call/nth_prime", {"n": 10001})
    d = json.loads(b)
    check("primes nth_prime(10001)=104743", d.get("ok") and d.get("result", {}).get("prime") == 104743)
    s, b = post(A + "/api/c-apps/primes/call/factorize", {"n": 360})
    d = json.loads(b)
    f = [(x.get("p"), x.get("e")) for x in d.get("result", {}).get("factors", [])]
    check("primes factorize(360)", d.get("ok") and f == [(2, 3), (3, 2), (5, 1)], f)
    s, b = post(A + "/api/c-apps/calculator/call/add", {"a": 17, "b": 25})
    d = json.loads(b)
    check("calculator add 17+25=42", d.get("ok") and d.get("result", {}).get("sum") == 42)
    s, b = post(A + "/api/c-apps/calculator/call/div", {})
    d = json.loads(b)
    check("calculator div defaults q=14 r=2", d.get("ok") and d.get("result", {}).get("quotient") == 14 and d.get("result", {}).get("remainder") == 2)
    s, b = post(A + "/api/c-apps/calculator/call/pow", {"b": 2, "e": 10})
    d = json.loads(b)
    check("calculator pow 2^10=1024", d.get("ok") and d.get("result", {}).get("power") == 1024)
    s, b = post(A + "/api/c-apps/calculator/call/sqrt", {"x": 10000})
    d = json.loads(b)
    check("calculator sqrt(10000)=100 exact", d.get("ok") and d.get("result", {}).get("sqrt") == 100 and d.get("result", {}).get("exact") is True)
    s, b = post(A + "/api/c-apps/calculator/call/div", {"a": 5, "b": 0})
    d = json.loads(b)
    check("calculator div-by-zero rejected", (not d.get("ok")) and "division by zero" in d.get("error", ""))
    s, b = post(A + "/api/c-apps/shader/call/sphere", {"rows": 12, "cols": 32})
    d = json.loads(b)
    art = d.get("result", {}).get("art", "")
    check("shader sphere 12x32 art", d.get("ok") and len(art.split("\n")) == 12 and all(len(l) == 32 for l in art.split("\n")))
    s, b = post(A + "/api/c-apps/shader/call/plasma", {"rows": 12, "cols": 30, "seed": 7})
    d = json.loads(b)
    check("shader plasma renders", d.get("ok") and len(d.get("result", {}).get("art", "")) > 100)

    # --- legacy /api/run ---
    s, b = post(A + "/api/run/hello", {})
    check("legacy /api/run/hello says hi", s == 200 and "hi" in b, b[:40])

    # --- self-talk feed ---
    s, b = get(A + "/selftalk/")
    check("selftalk page server-rendered", s == 200 and "Self-talk reply" in b)
    s, b = get(A + "/selftalk/?plain=1")
    check("selftalk plain view (device)", s == 200 and "http-equiv=refresh" in b and "<script" not in b)
    s, b = get(A + "/api/selftalk?limit=5000")
    d = json.loads(b)
    seen = set()
    dups = 0
    for e in d.get("entries", []):
        k = (e.get("prompt"), e.get("reply"))
        if k in seen:
            dups += 1
        seen.add(k)
    check("selftalk api no duplicate entries", s == 200 and d.get("total", 0) > 0 and dups == 0, "total=%s dups=%s" % (d.get("total"), dups))

    # --- runner page fallback for F10 ---
    s, b = get(A + "/c-apps/calculator/")
    check("c-app page has text fallback (noscript)", s == 200 and "noscript" in b and "add" in b)

    # --- chat commands (no LLM needed) ---
    s, b = post(B + "/v1/chat/completions", {"model": "qwen", "messages": [{"role": "user", "content": "/apps"}]})
    d = json.loads(b)
    content = (d.get("choices") or [{}])[0].get("message", {}).get("content", "") if isinstance(d, dict) else ""
    check("bridge /apps command lists apps", s == 200 and ("calculator" in content or "primes" in content), content[:80])
    s, b = post(B + "/v1/chat/completions", {"model": "qwen", "messages": [{"role": "user", "content": "/use primes --vibe-health"}]})
    d = json.loads(b)
    content = (d.get("choices") or [{}])[0].get("message", {}).get("content", "") if isinstance(d, dict) else ""
    check("bridge /use primes --vibe-health", s == 200 and "ready" in content, content[:80])
    s, b = post(B + "/v1/chat/completions", {"model": "qwen", "messages": [{"role": "user", "content": "/context"}]})
    d = json.loads(b)
    content = (d.get("choices") or [{}])[0].get("message", {}).get("content", "") if isinstance(d, dict) else ""
    check("bridge /context works", s == 200 and len(content) > 10, content[:60])

    # --- memory roundtrip ---
    note = "mausbot-funktionstest-%d" % int(time.time())
    s, b = post(B + "/v1/chat/completions", {"model": "qwen", "messages": [{"role": "user", "content": "/remember " + note}]})
    d = json.loads(b)
    content = (d.get("choices") or [{}])[0].get("message", {}).get("content", "") if isinstance(d, dict) else ""
    check("bridge /remember stores note", s == 200 and ("remember" in content.lower() or "stored" in content.lower()), content[:80])
    s, b = post(B + "/v1/chat/completions", {"model": "qwen", "messages": [{"role": "user", "content": "/recall mausbot-funktionstest"}]})
    d = json.loads(b)
    content = (d.get("choices") or [{}])[0].get("message", {}).get("content", "") if isinstance(d, dict) else ""
    check("bridge /recall finds note", s == 200 and "mausbot-funktionstest" in content, content[:80])

    # --- real LLM chat roundtrip ---
    s, b = post(B + "/v1/chat/completions", {"model": "qwen", "messages": [{"role": "user", "content": "Reply with exactly one word: PONG"}]}, timeout=200)
    d = json.loads(b)
    content = (d.get("choices") or [{}])[0].get("message", {}).get("content", "") if isinstance(d, dict) else ""
    check("real LLM chat answers", s == 200 and len(content) > 2, content[:80])

    # --- failsafe ---
    p = subprocess.run(["bash", "/models/vibeos/failsafe/vibe-failsafe.sh", "status"], capture_output=True, text=True, timeout=60)
    out = (p.stdout or "") + (p.stderr or "")
    check("failsafe status OK", "golden: OK" in out, [l for l in out.splitlines() if "golden" in l][:1])

    # --- self-talk live ---
    mtime = os.path.getmtime("/models/vibeos/selftalk.jsonl")
    check("selftalk.jsonl recent", time.time() - mtime < 600, "%d s ago" % int(time.time() - mtime))

    npass = sum(1 for _, ok in RESULTS if ok)
    print("SUMMARY %d/%d passed" % (npass, len(RESULTS)))
    return 0 if npass == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
