#!/usr/bin/env python3
"""Test suite for vibe_app.h / app.json / vibe_runner.py. Builds the example apps itself (build.sh) and runs them for real.
Run:  python3 tests/test_vibe_sdk.py -v      (VIBE_CC="gcc -std=gnu11" python3 ... to choose a compiler)"""
import concurrent.futures, json, os, shutil, subprocess, sys, tempfile, threading, time, unittest, urllib.error, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SDK = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(SDK, "sdk"))
import vibe_runner as vr  # noqa: E402

TMP = None
APPS = None
REG = None


def setUpModule():
    global TMP, APPS, REG
    TMP = tempfile.mkdtemp(prefix="vibe-sdk-test-")
    APPS = os.path.join(TMP, "apps")
    subprocess.run([os.path.join(SDK, "build.sh"), APPS], check=True, capture_output=True, env=dict(os.environ, TMPDIR=TMP))
    # second copy of probe for data-dir isolation tests
    shutil.copytree(os.path.join(APPS, "probe"), os.path.join(APPS, "probe2"))
    os.rename(os.path.join(APPS, "probe2", "probe"), os.path.join(APPS, "probe2", "probe2"))
    mp = os.path.join(APPS, "probe2", "app.json")
    m = json.load(open(mp)); m["id"] = "probe2"; m["binary"] = "probe2"; m["data_dir"] = "probe2"
    json.dump(m, open(mp, "w"))
    REG = vr.Registry(APPS, os.path.join(TMP, "data"))


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def cli(app, *args, stdin=b"", env=None):
    p = subprocess.run([os.path.join(APPS, app, app)] + list(args), input=stdin, capture_output=True, timeout=20,
                       env=env or {"PATH": "/usr/bin:/bin", "VIBE_DATA_DIR": os.path.join(TMP, "cli-data")})
    return p.returncode, p.stdout.decode("utf-8"), p.stderr.decode("utf-8")


def is_prime_ref(n):
    if n < 2: return False
    for p in (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37):
        if n % p == 0: return n == p
    d, s = n - 1, 0
    while d % 2 == 0: d //= 2; s += 1
    for a in (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37):
        x = pow(a, d, n)
        if x in (1, n - 1): continue
        for _ in range(s - 1):
            x = x * x % n
            if x == n - 1: break
        else: return False
    return True


class T1Discovery(unittest.TestCase):
    def test_apps_discovered(self):
        self.assertEqual(sorted(REG.apps), ["calculator", "primes", "probe", "probe2", "shader"])
        self.assertEqual(REG.errors, {})

    def test_binary_manifest_matches_app_json(self):
        bad = REG.check_binary_manifests()
        self.assertEqual(list(bad), ["probe2"])  # probe2 is a renamed copy of probe: the cross-check must flag exactly that

    def test_cli_manifest_and_health(self):
        rc, out, _ = cli("primes", "--vibe-manifest")
        m = json.loads(out); self.assertEqual(rc, 0); self.assertEqual(m["schema"], "vibe-app/1"); self.assertEqual(len(m["actions"]), 4)
        self.assertEqual(len(out.strip().splitlines()), 1)  # compact, single line
        rc, out, _ = cli("primes", "--vibe-health")
        self.assertEqual((rc, json.loads(out)), (0, {"ok": True, "status": "ready"}))
        self.assertEqual(REG.health("primes"), {"ok": True, "status": "ready"})

    def test_invalid_manifests_rejected(self):
        d = tempfile.mkdtemp(dir=TMP)
        good = json.load(open(os.path.join(APPS, "primes", "app.json")))
        def mk(name, mut, binary=True):
            os.makedirs(os.path.join(d, name))
            m = json.loads(json.dumps(good)); m["id"] = name; m["binary"] = "x"; m["data_dir"] = name
            mut(m)
            json.dump(m, open(os.path.join(d, name, "app.json"), "w"))
            if binary:
                shutil.copy(os.path.join(APPS, "primes", "primes"), os.path.join(d, name, "x"))
        mk("okapp", lambda m: None)
        mk("badid", lambda m: m.update(id="Bad ID"))
        mk("traverse", lambda m: m.update(binary="../../etc/passwd"), binary=False)
        mk("nobinary", lambda m: None, binary=False)
        mk("badlimit", lambda m: m.update(limits={"timeout_ms": 1, "max_mem_mb": 99999}))
        mk("dupact", lambda m: m["actions"].append(dict(m["actions"][0])))
        mk("baddefault", lambda m: m.update(ui={"default_action": "nope"}))
        mk("badtype", lambda m: m["actions"][0]["params"][0].update(type="blob"))
        mk("mismatch", lambda m: m.update(id="other"))
        os.makedirs(os.path.join(d, "legacy")); json.dump({"name": "legacy", "kind": "web", "entry": "/x/index.html"}, open(os.path.join(d, "legacy", "app.json"), "w"))
        os.makedirs(os.path.join(d, "broken")); open(os.path.join(d, "broken", "app.json"), "w").write("{nope")
        r = vr.Registry(d, os.path.join(TMP, "d2"))
        self.assertEqual(sorted(r.apps), ["okapp"])
        self.assertEqual(sorted(r.errors), ["baddefault", "badid", "badlimit", "badtype", "broken", "dupact", "mismatch", "nobinary", "traverse"])
        self.assertNotIn("legacy", r.errors)  # legacy agent app.json (no schema marker) is silently ignored

    def test_register_regenerates_app_json(self):
        d = os.path.join(TMP, "regapp"); shutil.copytree(os.path.join(APPS, "primes"), d)
        os.remove(os.path.join(d, "app.json"))
        m = vr.register(d, binary="primes")
        self.assertEqual(vr.validate_manifest(m, d), [])
        # legacy keys written by vibe-agent.build_static_app survive a refresh
        json.dump(dict(m, built="2026-12-13 00:00:00", entry=os.path.join(d, "primes"), static=True), open(os.path.join(d, "app.json"), "w"))
        m2 = vr.register(d); self.assertEqual(m2["built"], "2026-12-13 00:00:00")


class T2Primes(unittest.TestCase):
    def call(self, action, **args):
        return REG.call("primes", action, args)

    def test_is_prime_matches_reference(self):
        nums = [0, 1, 2, 3, 4, 561, 1105, 41041, 3825123056546413051, 2 ** 31 - 1, 2 ** 61 - 1, 2 ** 62, 9223372036854775783,
                9223372036854775807, 1000000007 * 1000000009, 999999999989, 18446744073709551557 // 4]
        for n in nums:
            r = self.call("is_prime", n=n)
            if n < 0: continue
            self.assertTrue(r["ok"], (n, r)); self.assertEqual(r["result"]["is_prime"], is_prime_ref(n), n)

    def test_list_matches_reference_below_2000(self):
        r = self.call("list_primes", limit=2000, show=1000)
        self.assertEqual(r["result"]["primes"], [n for n in range(2000) if is_prime_ref(n)])
        self.assertEqual(r["result"]["count"], 303)
        self.assertEqual(r["ui"]["blocks"][0]["type"], "table")

    def test_known_counts_and_nth(self):
        self.assertEqual(self.call("list_primes", limit=1000000, show=1)["result"]["count"], 78498)
        self.assertEqual(self.call("list_primes", limit=10000000, show=1)["result"]["count"], 664579)
        self.assertEqual(self.call("nth_prime", n=10001)["result"]["prime"], 104743)
        self.assertEqual(self.call("nth_prime", n=1)["result"]["prime"], 2)
        self.assertEqual(self.call("nth_prime", n=1000000)["result"]["prime"], 15485863)

    def test_factorize(self):
        f = lambda n: [(x["p"], x["e"]) for x in self.call("factorize", n=n)["result"]["factors"]]
        self.assertEqual(f(600851475143), [(71, 1), (839, 1), (1471, 1), (6857, 1)])
        self.assertEqual(f(2 ** 62), [(2, 62)])
        self.assertEqual(f(9223372036854775807), [(7, 2), (73, 1), (127, 1), (337, 1), (92737, 1), (649657, 1)])
        self.assertEqual(f(1000000007 * 7), [(7, 1), (1000000007, 1)])
        r = self.call("factorize", n=1000000007 * 998244353)
        self.assertFalse(r["ok"]); self.assertIn("composite cofactor", r["error"])

    def test_declared_range_rejected_before_spawn(self):
        r = self.call("nth_prime", n=0); self.assertFalse(r["ok"]); self.assertEqual(r["status"], 400); self.assertNotIn("runtime_ms", r)


class T2Calculator(unittest.TestCase):
    def call(self, action, **args):
        return REG.call("calculator", action, args)

    def test_add_sub_mul(self):
        r = self.call("add", a=17, b=25); self.assertTrue(r["ok"], r); self.assertEqual(r["result"]["sum"], 42)
        self.assertEqual(self.call("add")["result"]["sum"], 5)
        self.assertEqual(self.call("sub")["result"]["difference"], 6)
        self.assertEqual(self.call("sub", a=2, b=10)["result"]["difference"], -8)
        self.assertEqual(self.call("mul", a=6, b=7)["result"]["product"], 42)
        self.assertEqual(self.call("mul", a=-3, b=14)["result"]["product"], -42)

    def test_div_mod(self):
        r = self.call("div"); self.assertEqual((r["result"]["quotient"], r["result"]["remainder"]), (14, 2))
        self.assertAlmostEqual(r["result"]["decimal"], 100 / 7)
        r = self.call("div", b=0); self.assertFalse(r["ok"]); self.assertIn("division by zero", r["error"])
        self.assertEqual(self.call("mod", a=100, b=7)["result"]["remainder"], 2)
        r = self.call("mod", b=0); self.assertFalse(r["ok"]); self.assertIn("division by zero", r["error"])

    def test_pow_sqrt(self):
        self.assertEqual(self.call("pow", b=2, e=10)["result"]["power"], 1024)
        self.assertEqual(self.call("pow", b=-2, e=9)["result"]["power"], -512)
        r = self.call("pow", b=2, e=63); self.assertFalse(r["ok"]); self.assertIn("overflows", r["error"])
        self.assertEqual(self.call("sqrt", x=10000)["result"]["sqrt"], 100)
        self.assertTrue(self.call("sqrt", x=10000)["result"]["exact"])
        self.assertEqual(self.call("sqrt", x=2)["result"]["sqrt"], 1)
        self.assertFalse(self.call("sqrt", x=2)["result"]["exact"])

    def test_declared_range_rejected(self):
        r = self.call("pow", b=2, e=64); self.assertFalse(r["ok"]); self.assertEqual(r["status"], 400)
        r = self.call("sqrt", x=-1); self.assertFalse(r["ok"]); self.assertEqual(r["status"], 400)


class T2Shader(unittest.TestCase):
    def call(self, action, **args):
        return REG.call("shader", action, args)

    def test_sphere_art(self):
        r = self.call("sphere", rows=12, cols=32)
        self.assertTrue(r["ok"], r)
        art = r["result"]["art"]
        lines = art.split("\n")
        self.assertEqual(len(lines), 12, art)
        self.assertTrue(all(len(l) == 32 for l in lines), art)
        self.assertEqual(r["ui"]["blocks"][1]["type"], "text")
        self.assertTrue(any(ch != " " for ch in art))

    def test_plasma_art(self):
        r = self.call("plasma", rows=12, cols=30, seed=7)
        self.assertTrue(r["ok"], r)
        self.assertEqual(len(r["result"]["art"].split("\n")), 12)

    def test_declared_range_rejected(self):
        self.assertEqual(self.call("sphere", rows=5)["status"], 400)
        self.assertEqual(self.call("plasma", cols=10)["status"], 400)


class T3Inputs(unittest.TestCase):
    def test_direct_invalid_inputs(self):
        cases = [(("--vibe-call", "is_prime", "--args", "{bad"), b"", 3), (("--vibe-call", "is_prime", "--args", "[1]"), b"", 3),
                 (("--vibe-call", "is_prime", "--args", '"s"'), b"", 3), (("--vibe-call", "is_prime"), b"garbage", 3),
                 (("--vibe-call", "is_prime", "--args", '{"n":1} x'), b"", 3), (("--vibe-call", "is_prime", "--args", '{"n":01}'), b"", 3),
                 (("--vibe-call", "is_prime", "--args", '{"n":1.5}'), b"", 1), (("--vibe-call", "is_prime", "--args", '{"n":"abc"}'), b"", 1),
                 (("--vibe-call", "is_prime", "--args", '{"n":99999999999999999999}'), b"", 1), (("--vibe-call", "is_prime", "--args", "{}"), b"", 1),
                 (("--vibe-call", "is_prime"), b"", 1), (("--vibe-call", "nope", "--args", "{}"), b"", 2), (("--bogus",), b"", 2), ((), b"", 2),
                 (("--vibe-call", "nth_prime", "--args", '{"n":2000000}'), b"", 1), (("--vibe-call", "is_prime"), b"x" * 70000, 3)]
        for argv, stdin, want in cases:
            rc, out, _ = cli("primes", *argv, stdin=stdin)
            doc = json.loads(out)
            self.assertEqual((rc, doc["ok"]), (want, False), (argv, out))
            self.assertTrue(doc["error"])

    def test_valid_forms(self):
        self.assertTrue(json.loads(cli("primes", "--vibe-call", "is_prime", "--args", '{"n":7}')[1])["result"]["is_prime"])
        self.assertTrue(json.loads(cli("primes", "--vibe-call", "is_prime", stdin=b' \n{"n":"7", "x":[1,{"a":"}"}], "y":null}')[1])["result"]["is_prime"])
        self.assertEqual(json.loads(cli("primes", "--vibe-call", "list_primes", stdin=b"")[1])["result"]["count"], 25)  # all-default args

    def test_escaping_roundtrip(self):
        for text in ['quote " backslash \\ slash /', "line1\nline2\ttab\r", "ctrl \x01\x1f end", "héllo ☃ 😀 日本語", '{"nested":"json"}', "", "a" * 1000]:
            r = REG.call("probe", "echo", {"text": text})
            self.assertTrue(r["ok"], (text, r)); self.assertEqual(r["result"]["text"], text)
        rc, out, _ = cli("probe", "--vibe-call", "echo", stdin=rb'{"text":"\ud83d\ude00 \u00e9 \" \\ \n"}')
        self.assertEqual(json.loads(out)["result"]["text"], "\U0001F600 é \" \\ \n")
        rc, out, _ = cli("probe", "--vibe-call", "echo", stdin=b'{"text":"bad \xff\xfe bytes"}')
        self.assertEqual(json.loads(out)["ok"], True)  # invalid UTF-8 is replaced, output stays valid JSON
        r = REG.call("probe", "fail", {}); self.assertEqual(r["error"], 'intentional failure with "quotes" and a\nnewline')
        r = REG.call("probe", "echo", {"text": "x" * 2000}); self.assertFalse(r["ok"]); self.assertIn("at most", r["error"])

    def test_runner_arg_errors(self):
        r = REG.call("primes", "is_prime", "{bad"); self.assertEqual((r["ok"], r["status"]), (False, 400))
        r = REG.call("primes", "is_prime", [1]); self.assertEqual(r["status"], 400)
        r = REG.call("primes", "is_prime", {}); self.assertIn("missing required", r["error"])
        r = REG.call("primes", "is_prime", {"n": "abc"}); self.assertEqual(r["status"], 400)
        r = REG.call("primes", "nope", {}); self.assertEqual(r["status"], 404)
        r = REG.call("nope", "x", {}); self.assertEqual(r["status"], 404)


class T4Guards(unittest.TestCase):
    def test_timeout_sleep(self):
        t0 = time.monotonic(); r = REG.call("probe", "sleep", {"ms": 60000}); dt = (time.monotonic() - t0) * 1000
        self.assertFalse(r["ok"]); self.assertTrue(r["timed_out"]); self.assertIn("timeout", r["error"])
        self.assertLess(dt, 2200, dt)  # probe limit is 1500 ms

    def test_timeout_busy_loop_and_call_override(self):
        t0 = time.monotonic(); r = REG.call("probe", "spin", {"ms": 60000}, timeout_ms=300); dt = (time.monotonic() - t0) * 1000
        self.assertTrue(r["timed_out"]); self.assertLess(dt, 900, dt)
        r = REG.call("probe", "spin", {"ms": 100}); self.assertTrue(r["ok"])  # within limits still works
        r = REG.call("probe", "sleep", {"ms": 100}, timeout_ms=999999); self.assertTrue(r["ok"])  # override can only lower, never raise

    def test_no_orphans_after_timeout(self):
        REG.call("probe", "sleep", {"ms": 60000}, timeout_ms=200); time.sleep(0.2)
        out = subprocess.run(["pgrep", "-f", os.path.join(APPS, "probe", "probe") + " --vibe-call sleep"], capture_output=True)
        self.assertEqual(out.returncode, 1, out.stdout)

    def test_memory_limit(self):
        r = REG.call("probe", "alloc", {"mb": 8}); self.assertTrue(r["ok"], r)
        r = REG.call("probe", "alloc", {"mb": 1024}); self.assertFalse(r["ok"]); self.assertIn("out of memory", r["error"])

    def test_output_cap(self):
        self.assertTrue(REG.call("probe", "big", {"kb": 100})["ok"])
        r = REG.call("probe", "big", {"kb": 600}); self.assertFalse(r["ok"]); self.assertIn("output exceeded", r["error"])

    def test_crash_reported(self):
        r = REG.call("probe", "crash", {}); self.assertFalse(r["ok"]); self.assertEqual(r["signal"], "SIGABRT")

    def test_data_dir_isolation_and_env_scrub(self):
        os.environ["VIBE_TEST_SECRET"] = "s3cret"
        try:
            self.assertTrue(REG.call("probe", "datadir", {"write": True, "value": "A-private"})["ok"])
            a = REG.call("probe", "datadir", {})["result"]; b = REG.call("probe2", "datadir", {})["result"]
            self.assertTrue(a["marker_exists"]); self.assertEqual(a["marker"], "A-private")
            self.assertFalse(b["marker_exists"])
            self.assertNotEqual(a["data_dir"], b["data_dir"])
            self.assertEqual(a["data_dir"], os.path.join(REG.data_root, "probe")); self.assertEqual(a["cwd"], a["data_dir"])
            self.assertEqual(oct(os.stat(a["data_dir"]).st_mode & 0o777), "0o700")
            self.assertFalse(REG.call("probe", "getenv", {"name": "VIBE_TEST_SECRET"})["result"]["set"])
            self.assertEqual(REG.call("probe", "getenv", {"name": "VIBE_APP_ID"})["result"]["value"], "probe")
            self.assertEqual(REG.call("probe", "getenv", {"name": "HOME"})["result"]["value"], a["data_dir"])
        finally:
            del os.environ["VIBE_TEST_SECRET"]

    def test_parallel_calls(self):
        with concurrent.futures.ThreadPoolExecutor(8) as ex:
            rs = list(ex.map(lambda i: REG.call("primes", "is_prime", {"n": 1000003 + i}), range(16)))
        self.assertTrue(all(r["ok"] for r in rs))


class T5Glue(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = vr.serve(REG, "127.0.0.1", 0)
        cls.base = "http://127.0.0.1:%d" % cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); cls.srv.server_close()

    def req(self, method, path, body=None):
        r = urllib.request.Request(self.base + path, data=body, method=method, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(r, timeout=20) as f: return f.status, f.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def test_api_list_and_manifest(self):
        s, b = self.req("GET", "/api/c-apps"); d = json.loads(b)
        self.assertEqual((s, sorted(a["id"] for a in d["apps"])), (200, ["calculator", "primes", "probe", "probe2", "shader"]))
        s, b = self.req("GET", "/api/c-apps/primes"); self.assertEqual((s, json.loads(b)["name"]), (200, "Prime Numbers"))
        self.assertEqual(self.req("GET", "/api/c-apps/nope")[0], 404)

    def test_api_call(self):
        s, b = self.req("POST", "/api/c-apps/primes/call/is_prime", b'{"n": 97}'); d = json.loads(b)
        self.assertEqual((s, d["ok"], d["result"]["is_prime"]), (200, True, True))
        self.assertEqual(self.req("POST", "/api/c-apps/primes/call/is_prime", b"{bad")[0], 400)
        self.assertEqual(self.req("POST", "/api/c-apps/primes/call/is_prime", b"{}")[0], 400)
        self.assertEqual(self.req("POST", "/api/c-apps/primes/call/nope", b"{}")[0], 404)
        self.assertEqual(self.req("POST", "/api/c-apps/primes/call/is_prime", b"x" * 70000)[0], 413)
        self.assertEqual(self.req("GET", "/api/c-apps/..%2f..%2fetc/call/x")[0], 404)
        s, b = self.req("POST", "/api/c-apps/probe/call/sleep", b'{"ms":60000}'); self.assertTrue(json.loads(b)["timed_out"])

    def test_html_pages(self):
        s, b = self.req("GET", "/c-apps/primes/"); self.assertEqual(s, 200)
        self.assertIn(b'const APP_ID="primes"', b); self.assertNotIn(b"innerHTML", b)  # DOM built with textContent only
        s, b = self.req("GET", "/c-apps/"); self.assertIn(b"/c-apps/primes/", b)
        self.assertEqual(self.req("GET", "/c-apps/nope/")[0], 404)
        self.assertIsNone(vr.handle_request(REG, "GET", "/api/run/hello"))  # not ours -> appserver keeps handling it

    def test_agent_tools_shape(self):
        tools = vr.agent_tools(REG)
        self.assertIn("capp_primes", tools); self.assertIn("capp_list", tools)
        fn, desc = tools["capp_primes"]
        self.assertTrue(isinstance(desc, str) and "is_prime(n:int!)" in desc)
        self.assertEqual(json.loads(fn(action="is_prime", args={"n": 13}))["result"]["is_prime"], True)
        self.assertEqual(json.loads(fn(action="is_prime", args='{"n": 15}'))["result"]["is_prime"], False)
        self.assertFalse(json.loads(fn(action="x", args={}))["ok"])
        self.assertEqual(len(json.loads(tools["capp_list"][0]())["apps"]), 5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
