#!/usr/bin/env python3
"""vibe_runner.py - discovery, validation, sandboxed execution and integration glue for Vibe C micro-apps.

Standard library only (Python 3.8+). LF-only. Contract: see README.md and vibe_app.h.

  python3 vibe_runner.py list     --root APPS_DIR
  python3 vibe_runner.py validate --root APPS_DIR
  python3 vibe_runner.py call     --root APPS_DIR <id> <action> [--args '{"n":97}']
  python3 vibe_runner.py register APP_DIR            # create/refresh app.json from the binary's --vibe-manifest
  python3 vibe_runner.py serve    --root APPS_DIR [--port 18090] [--host 127.0.0.1]   # standalone demo server

Library use: Registry(root).call(id, action, args) ; handle_request(registry, method, path, body) for
vibe-appserver.py ; agent_tools(registry) for vibe-agent.py (see INTEGRATION.md).
Resource guards (timeout, RLIMIT_AS/CPU/FSIZE/NOFILE/CORE, output cap, private data dir, scrubbed env) protect
against buggy generated apps; they are NOT a security boundary against hostile code (no namespaces/seccomp).
"""
import json, os, re, resource, selectors, signal, subprocess, sys, threading, time

SCHEMA = "vibe-app/1"
ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
ACTION_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
PARAM_TYPES = ("int", "num", "str", "bool")
DEFAULT_LIMITS = {"timeout_ms": 5000, "max_mem_mb": 64, "max_output_kb": 256}
LIMIT_BOUNDS = {"timeout_ms": (50, 600000), "max_mem_mb": (4, 4096), "max_output_kb": (1, 4096)}
MAX_ARGS_BYTES = 64 * 1024
CONCURRENCY = 2


# --------------------------------------------------------------------------- manifest validation
def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def validate_manifest(m, app_dir=None):
    """Returns a list of error strings (empty list = valid)."""
    e = []
    if not isinstance(m, dict):
        return ["app.json must be a JSON object"]
    if m.get("schema") != SCHEMA:
        e.append("schema must be %r" % SCHEMA)
    if not isinstance(m.get("id"), str) or not ID_RE.match(m.get("id", "")):
        e.append("id must match %s" % ID_RE.pattern)
    for k in ("name", "version"):
        if not isinstance(m.get(k), str) or not m[k].strip():
            e.append("%s must be a non-empty string" % k)
    if "description" in m and not isinstance(m["description"], str):
        e.append("description must be a string")
    b = m.get("binary", m.get("entry"))
    if not isinstance(b, str) or not b:
        e.append("binary must be a relative path (or legacy 'entry')")
    elif app_dir is not None:
        p = _resolve_binary(app_dir, b)
        if p is None:
            e.append("binary %r escapes the app directory" % b)
        elif not os.path.isfile(p):
            e.append("binary %r not found (build the app first)" % b)
        elif not os.access(p, os.X_OK):
            e.append("binary %r is not executable" % b)
    if "source" in m and (not isinstance(m["source"], str) or os.path.isabs(m["source"]) or ".." in m["source"].split("/")):
        e.append("source must be a relative path inside the app directory")
    acts = m.get("actions")
    if not isinstance(acts, list) or not acts:
        e.append("actions must be a non-empty list")
    else:
        seen = set()
        for i, a in enumerate(acts):
            if not isinstance(a, dict) or not isinstance(a.get("name"), str) or not ACTION_RE.match(a.get("name", "")):
                e.append("actions[%d].name must match %s" % (i, ACTION_RE.pattern)); continue
            if a["name"] in seen:
                e.append("duplicate action %r" % a["name"])
            seen.add(a["name"])
            if "title" in a and not isinstance(a["title"], str):
                e.append("actions[%d].title must be a string" % i)
            ps = a.get("params", [])
            if not isinstance(ps, list):
                e.append("actions[%d].params must be a list" % i); continue
            for j, p in enumerate(ps):
                if not isinstance(p, dict) or not isinstance(p.get("name"), str) or not re.match(r"^[A-Za-z_][A-Za-z0-9_]{0,31}$", p.get("name", "")):
                    e.append("actions[%d].params[%d].name invalid" % (i, j)); continue
                if p.get("type") not in PARAM_TYPES:
                    e.append("actions[%d].params[%d].type must be one of %s" % (i, j, "/".join(PARAM_TYPES)))
                for k in ("min", "max"):
                    if k in p and (isinstance(p[k], bool) or not isinstance(p[k], (int, float))):
                        e.append("actions[%d].params[%d].%s must be a number" % (i, j, k))
    lim = m.get("limits", {})
    if not isinstance(lim, dict):
        e.append("limits must be an object")
    else:
        for k, v in lim.items():
            if k not in LIMIT_BOUNDS:
                e.append("unknown limit %r" % k)
            elif not _is_int(v) or not (LIMIT_BOUNDS[k][0] <= v <= LIMIT_BOUNDS[k][1]):
                e.append("limits.%s must be an integer in %d..%d" % ((k,) + LIMIT_BOUNDS[k]))
    ui = m.get("ui", {})
    if not isinstance(ui, dict):
        e.append("ui must be an object")
    elif "default_action" in ui and not any(isinstance(a, dict) and a.get("name") == ui["default_action"] for a in (acts or [])):
        e.append("ui.default_action %r is not a declared action" % ui["default_action"])
    d = m.get("data_dir", m.get("id"))
    if not isinstance(d, str) or not ID_RE.match(d or ""):
        e.append("data_dir must be a plain directory name matching %s" % ID_RE.pattern)
    return e


def _resolve_binary(app_dir, b):
    """Resolve 'binary' (relative) or a legacy absolute 'entry'; must stay inside app_dir."""
    root = os.path.realpath(app_dir)
    p = os.path.realpath(b if os.path.isabs(b) else os.path.join(root, b))
    return p if p == root or p.startswith(root + os.sep) else None


def check_args(action, args):
    """Validate call args against the declared params. Returns an error string or None."""
    if not isinstance(args, dict):
        return "args must be a JSON object"
    params = {p["name"]: p for p in action.get("params", [])}
    for p in params.values():
        if p.get("required") and (p["name"] not in args or args[p["name"]] is None):
            return "missing required argument %r" % p["name"]
    for k, v in args.items():
        p = params.get(k)
        if p is None or v is None:
            continue  # unknown keys are ignored by the app; null = absent
        t = p["type"]
        if t == "int":
            if isinstance(v, str) and re.fullmatch(r"-?\d+", v.strip()):
                v = int(v)
            if not _is_int(v):
                return "%r must be an integer" % k
        elif t == "num":
            if isinstance(v, str):
                try: v = float(v)
                except ValueError: return "%r must be a number" % k
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                return "%r must be a number" % k
        elif t == "bool":
            if not isinstance(v, bool):
                return "%r must be true or false" % k
        elif t == "str" and not isinstance(v, str):
            return "%r must be a string" % k
        if t in ("int", "num"):
            if "min" in p and v < p["min"]:
                return "%r must be >= %s" % (k, p["min"])
            if "max" in p and v > p["max"]:
                return "%r must be <= %s" % (k, p["max"])
    return None


# --------------------------------------------------------------------------- execution
class VibeApp:
    def __init__(self, app_dir, manifest):
        self.dir = os.path.realpath(app_dir)
        self.manifest = manifest
        self.id = manifest["id"]
        self.binary = _resolve_binary(self.dir, manifest.get("binary", manifest.get("entry")))
        self.limits = dict(DEFAULT_LIMITS, **manifest.get("limits", {}))
        self.data_name = manifest.get("data_dir", self.id)
        self.actions = {a["name"]: a for a in manifest["actions"]}

    def public(self):
        m = self.manifest
        return {"id": self.id, "name": m["name"], "version": m["version"], "description": m.get("description", ""),
                "actions": m["actions"], "limits": self.limits, "ui": m.get("ui", {}), "url": "/c-apps/%s/" % self.id}


def _limiter(mem_mb, cpu_s, fsize_bytes):
    def fn():
        os.setsid()
        resource.setrlimit(resource.RLIMIT_AS, (mem_mb << 20, mem_mb << 20))
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_s, cpu_s + 1))
        resource.setrlimit(resource.RLIMIT_FSIZE, (fsize_bytes, fsize_bytes))
        resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    return fn


def _kill(p):
    try:
        os.killpg(p.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        try: p.kill()
        except Exception: pass


def run_process(argv, stdin_bytes, cwd, env, timeout_ms, mem_mb, out_kb):
    """Runs argv with guards. Returns dict(exit_code, stdout, stderr, timed_out, output_exceeded, signal, runtime_ms)."""
    res = {"exit_code": None, "stdout": b"", "stderr": b"", "timed_out": False, "output_exceeded": False, "signal": None, "runtime_ms": 0}
    cap = out_kb * 1024
    cpu_s = max(1, (timeout_ms + 999) // 1000 + 1)
    t0 = time.monotonic()
    try:
        p = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             preexec_fn=_limiter(mem_mb, cpu_s, max(cap, 1 << 20)), close_fds=True)
    except Exception as ex:
        res["stderr"] = ("start failed: %s" % ex).encode()
        return res
    sel = selectors.DefaultSelector()
    for f, tag in ((p.stdout, "o"), (p.stderr, "e")):
        os.set_blocking(f.fileno(), False)
        sel.register(f, selectors.EVENT_READ, tag)
    try:
        os.set_blocking(p.stdin.fileno(), True)
        p.stdin.write(stdin_bytes); p.stdin.close()
    except (BrokenPipeError, OSError):
        pass
    bufs = {"o": bytearray(), "e": bytearray()}
    deadline = t0 + timeout_ms / 1000.0
    open_streams = 2
    while open_streams:
        left = deadline - time.monotonic()
        if left <= 0:
            res["timed_out"] = True; _kill(p); break
        for key, _ in sel.select(min(left, 0.05)):
            try:
                data = os.read(key.fd, 65536)
            except BlockingIOError:
                continue
            if not data:
                sel.unregister(key.fileobj); open_streams -= 1; continue
            b = bufs[key.data]
            b += data
            if len(b) > (cap if key.data == "o" else 16384):
                if key.data == "o":
                    res["output_exceeded"] = True; _kill(p)
                del b[(cap if key.data == "o" else 16384):]
                if res["output_exceeded"]:
                    open_streams = 0; break
    sel.close()
    try:
        p.wait(timeout=2)
    except subprocess.TimeoutExpired:
        _kill(p); p.wait()
    _kill(p)  # reap any stragglers in the process group
    for f in (p.stdout, p.stderr):
        try: f.close()
        except Exception: pass
    rc = p.returncode
    res["exit_code"] = rc
    if rc is not None and rc < 0:
        try: res["signal"] = signal.Signals(-rc).name
        except ValueError: res["signal"] = "signal %d" % -rc
    res["stdout"], res["stderr"] = bytes(bufs["o"]), bytes(bufs["e"])
    res["runtime_ms"] = int((time.monotonic() - t0) * 1000)
    return res


class Registry:
    """Discovers apps in root/*/app.json; one level deep. Thread-safe call()."""

    def __init__(self, root, data_root=None):
        self.root = os.path.realpath(root)
        # dot-prefixed => already refused by vibe-appserver's static file guard ("/." in path -> 403)
        self.data_root = os.path.realpath(data_root or os.path.join(self.root, ".vibe-data"))
        self.apps, self.errors = {}, {}
        self._slots = threading.Semaphore(CONCURRENCY)
        self.scan()

    def scan(self):
        apps, errors = {}, {}
        for name in sorted(os.listdir(self.root)) if os.path.isdir(self.root) else []:
            d = os.path.join(self.root, name)
            mp = os.path.join(d, "app.json")
            if name.startswith(".") or not os.path.isfile(mp):
                continue
            try:
                with open(mp, encoding="utf-8") as f:
                    m = json.load(f)
            except Exception as ex:
                errors[name] = ["app.json unreadable: %s" % ex]; continue
            if not isinstance(m, dict) or m.get("schema") != SCHEMA:
                continue  # legacy / web / plain C app.json without the vibe-app/1 marker: not ours, silently skipped
            errs = validate_manifest(m, d)
            if not errs and m["id"] != name:
                errs.append("id %r must equal the directory name %r" % (m["id"], name))
            if errs:
                errors[name] = errs
            else:
                apps[m["id"]] = VibeApp(d, m)
        self.apps, self.errors = apps, errors
        return apps

    def get(self, app_id):
        return self.apps.get(app_id)

    def data_dir(self, app):
        d = os.path.join(self.data_root, app.data_name)
        os.makedirs(d, mode=0o700, exist_ok=True)
        return d

    def _env(self, app):
        return {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8", "HOME": self.data_dir(app),
                "TMPDIR": self.data_dir(app), "VIBE_DATA_DIR": self.data_dir(app), "VIBE_APP_ID": app.id}

    def _exec(self, app, argv_tail, stdin, timeout_ms=None):
        lim = app.limits
        t = min(int(timeout_ms), lim["timeout_ms"]) if timeout_ms else lim["timeout_ms"]
        with self._slots:
            return run_process([app.binary] + argv_tail, stdin, self.data_dir(app), self._env(app), t, lim["max_mem_mb"], lim["max_output_kb"])

    def call(self, app_id, action, args=None, timeout_ms=None):
        """Always returns a dict with ok/error; never raises for app problems."""
        out = {"ok": False, "app": app_id, "action": action}
        app = self.apps.get(app_id)
        if app is None:
            out.update(error="unknown app %r" % app_id, status=404); return out
        a = app.actions.get(action)
        if a is None:
            out.update(error="unknown action %r (available: %s)" % (action, ", ".join(app.actions)), status=404); return out
        if args is None or args == "":
            args = {}
        if isinstance(args, (str, bytes)):
            try: args = json.loads(args)
            except ValueError as ex:
                out.update(error="args are not valid JSON: %s" % ex, status=400); return out
        err = check_args(a, args)
        if err:
            out.update(error=err, status=400); return out
        payload = json.dumps(args, ensure_ascii=False).encode("utf-8")
        if len(payload) > MAX_ARGS_BYTES:
            out.update(error="args too large", status=400); return out
        r = self._exec(app, ["--vibe-call", action], payload, timeout_ms)
        out.update(runtime_ms=r["runtime_ms"], exit_code=r["exit_code"], timed_out=r["timed_out"], status=200)
        if r["stderr"]:
            out["stderr"] = r["stderr"].decode("utf-8", "replace")[-1000:]
        if r["timed_out"]:
            out.update(error="timeout after %d ms (killed)" % (min(int(timeout_ms), app.limits["timeout_ms"]) if timeout_ms else app.limits["timeout_ms"]), status=200); return out
        if r["output_exceeded"]:
            out.update(error="output exceeded %d KB (killed)" % app.limits["max_output_kb"]); return out
        if r["signal"]:
            out.update(error="app crashed (%s)" % r["signal"], signal=r["signal"]); return out
        try:
            doc = json.loads(r["stdout"].decode("utf-8"))
            assert isinstance(doc, dict) and isinstance(doc.get("ok"), bool)
        except Exception:
            out.update(error="app produced invalid output", stdout=r["stdout"][:300].decode("utf-8", "replace")); return out
        out["ok"] = doc["ok"]
        if doc["ok"]:
            out["result"] = doc.get("result")
            if "ui" in doc: out["ui"] = doc["ui"]
        else:
            out["error"] = str(doc.get("error", "action failed"))
        return out

    def binary_manifest(self, app_id):
        app = self.apps[app_id]
        r = self._exec(app, ["--vibe-manifest"], b"", 3000)
        return json.loads(r["stdout"].decode("utf-8"))

    def health(self, app_id):
        app = self.apps.get(app_id)
        if not app: return {"ok": False, "error": "unknown app"}
        r = self._exec(app, ["--vibe-health"], b"", 3000)
        try: return json.loads(r["stdout"].decode("utf-8"))
        except Exception: return {"ok": False, "error": "no health response", "exit_code": r["exit_code"]}

    def check_binary_manifests(self):
        """Cross-check every app.json with what its binary reports. Returns {id: [problems]}."""
        bad = {}
        for i, app in self.apps.items():
            try: bm = self.binary_manifest(i)
            except Exception as ex:
                bad[i] = ["--vibe-manifest failed: %s" % ex]; continue
            p = []
            if bm.get("id") != app.id: p.append("binary id %r != app.json id %r" % (bm.get("id"), app.id))
            if sorted(a["name"] for a in bm.get("actions", [])) != sorted(app.actions): p.append("action lists differ")
            if p: bad[i] = p
        return bad


def register(app_dir, binary=None, limits=None):
    """Create or refresh app.json from the binary's --vibe-manifest; keeps existing keys (e.g. legacy name/kind/entry/built)."""
    d = os.path.realpath(app_dir)
    mp = os.path.join(d, "app.json")
    cur = {}
    if os.path.isfile(mp):
        with open(mp, encoding="utf-8") as f: cur = json.load(f)
    name = os.path.basename(d)
    binary = binary or cur.get("binary") or (os.path.basename(cur["entry"]) if cur.get("entry") else name)
    b = _resolve_binary(d, binary)
    if not b or not os.path.isfile(b):
        raise ValueError("binary %r not found in %s" % (binary, d))
    env = {"PATH": "/usr/bin:/bin"}
    p = subprocess.run([b, "--vibe-manifest"], capture_output=True, timeout=5, env=env, cwd=d, preexec_fn=_limiter(64, 3, 1 << 20))
    bm = json.loads(p.stdout.decode("utf-8"))
    m = dict(cur)
    m.update({"schema": SCHEMA, "id": bm["id"], "name": bm["name"], "version": bm["version"], "description": bm.get("description", ""),
              "kind": "c", "binary": binary, "actions": bm["actions"]})
    m.setdefault("source", "main.c")
    m.setdefault("limits", dict(DEFAULT_LIMITS, **(limits or {})))
    m.setdefault("ui", {"title": bm["name"], "default_action": bm["actions"][0]["name"]})
    m.setdefault("data_dir", bm["id"])
    errs = validate_manifest(m, d)
    if errs: raise ValueError("; ".join(errs))
    with open(mp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(m, f, indent=1); f.write("\n")
    return m


# --------------------------------------------------------------------------- HTTP glue (for vibe-appserver.py)
PAGE = r"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Vibe app</title><style>
body{font-family:system-ui,sans-serif;background:#0b1220;color:#e2e8f0;margin:0;padding:24px}a{color:#60a5fa}h1{margin:0 0 4px}small,.dim{color:#94a3b8}
.box{max-width:1000px}input,select{background:#0f172a;color:#fff;border:1px solid #475569;border-radius:6px;padding:8px;font-size:14px;width:100%;box-sizing:border-box}
label{display:block;margin:10px 0 4px}button{background:#15803d;color:#fff;border:0;border-radius:6px;padding:9px 22px;font-size:15px;cursor:pointer;margin-top:14px}
table{border-collapse:collapse;margin:12px 0}td,th{border-bottom:1px solid #1e293b;padding:6px 12px;text-align:left}
.m{display:inline-block;background:#0f172a;border:1px solid #1e293b;border-radius:8px;padding:10px 16px;margin:6px 8px 6px 0}.m b{display:block;font-size:22px}
pre{background:#020617;border:1px solid #1e293b;border-radius:6px;padding:10px;white-space:pre-wrap;max-height:300px;overflow:auto}.err{color:#f87171}.ok{color:#4ade80}
</style></head><body><div class="box"><p><a href="/">&larr; All apps</a></p><h1 id="t"></h1><small id="d"></small>
<div id="sel"></div><div id="form"></div><div id="out"></div><details><summary class="dim">raw response</summary><pre id="raw"></pre></details></div>
<script>
const APP_ID=__APP_ID__;let APP=null;
const el=(t,c,x)=>{const e=document.createElement(t);if(c)e.className=c;if(x!==undefined)e.textContent=String(x);return e};
function fields(host,list,onSubmit,label){host.replaceChildren();const ins={};
 for(const p of list||[]){const l=el('label','',p.name+(p.required?' *':''));let i;
  if(p.type==='bool'){i=el('select');for(const v of['false','true'])i.appendChild(el('option','',v));i.value=String(p.default===true)}
  else{i=el('input');i.type=(p.type==='int'||p.type==='num')?'number':'text';if(p.type==='num')i.step='any';if(p.min!==undefined)i.min=p.min;if(p.max!==undefined)i.max=p.max;if(p.default!==undefined)i.value=p.default}
  ins[p.name]=[i,p];host.appendChild(l);host.appendChild(i)}
 const b=el('button','',label||'Run');b.onclick=()=>{const a={};for(const[k,[i,p]]of Object.entries(ins)){if(i.value==='')continue;
  a[k]=p.type==='int'?parseInt(i.value,10):p.type==='num'?parseFloat(i.value):p.type==='bool'?i.value==='true':i.value}onSubmit(a)};host.appendChild(b)}
function block(b,host){if(b.type==='heading')host.appendChild(el('h2','',b.text));
 else if(b.type==='text')host.appendChild(el('p','',b.text));
 else if(b.type==='metrics'){for(const m of b.items||[]){const d=el('div','m');d.appendChild(el('span','dim',m.label));d.appendChild(el('b','',m.value+(m.unit?' '+m.unit:'')));host.appendChild(d)}}
 else if(b.type==='table'){const t=el('table'),h=el('tr');for(const c of b.columns||[])h.appendChild(el('th','',c));t.appendChild(h);
  for(const r of b.rows||[]){const tr=el('tr');for(const c of r)tr.appendChild(el('td','',c));t.appendChild(tr)}host.appendChild(t)}
 else if(b.type==='form'){const f=el('div');fields(f,b.fields,a=>call(b.action,a),b.submit);host.appendChild(f)}}
async function call(action,args){const o=document.getElementById('out');o.replaceChildren(el('p','dim','running...'));
 let j;try{const r=await fetch('/api/c-apps/'+encodeURIComponent(APP_ID)+'/call/'+encodeURIComponent(action),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(args)});j=await r.json()}catch(e){j={ok:false,error:String(e)}}
 document.getElementById('raw').textContent=JSON.stringify(j,null,1);o.replaceChildren();
 if(!j.ok){o.appendChild(el('p','err',j.error||'failed'));return}
 o.appendChild(el('p','ok','ok - '+j.runtime_ms+' ms'));for(const b of(j.ui&&j.ui.blocks)||[])block(b,o);
 if(!(j.ui&&j.ui.blocks&&j.ui.blocks.length)){const p=el('pre');p.textContent=JSON.stringify(j.result,null,1);o.appendChild(p)}}
function pick(name){const a=APP.actions.find(x=>x.name===name);fields(document.getElementById('form'),a.params,v=>call(name,v),a.title||name)}
fetch('/api/c-apps/'+encodeURIComponent(APP_ID)).then(r=>r.json()).then(m=>{APP=m;document.title=m.name;document.getElementById('t').textContent=m.name;
 document.getElementById('d').textContent=m.description+' - v'+m.version;const s=el('select');for(const a of m.actions)s.appendChild(el('option','',a.name));
 s.value=(m.ui&&m.ui.default_action)||m.actions[0].name;s.onchange=()=>pick(s.value);document.getElementById('sel').appendChild(s);pick(s.value)});
<\/script></body></html>"""


def _param_txt(p):
    t = "%s: %s" % (p.get("name"), p.get("type"))
    if p.get("min") is not None and p.get("max") is not None:
        t += "[%s..%s]" % (p["min"], p["max"])
    elif p.get("min") is not None:
        t += "[%s..]" % p["min"]
    elif p.get("max") is not None:
        t += "[..%s]" % p["max"]
    if p.get("default") is not None:
        t += "=%s" % p["default"]
    if p.get("required"):
        t += " (required)"
    return t


def render_page(app_id, manifest=None):
    page = PAGE.replace("__APP_ID__", json.dumps(app_id).replace("</", "<\\/"))
    if manifest:
        # static reference block: real browsers hide it (JS is enabled), the F10 text
        # renderer on the device shows it, so the app page is readable there too
        lines = [manifest.get("name") or app_id, "v%s" % manifest.get("version", "?"),
                 manifest.get("description", "")]
        lines.append("")
        lines.append("Actions (run them natively from the F12 Apps window on the device):")
        for a in manifest.get("actions", []):
            params = ", ".join(_param_txt(p) for p in a.get("params", []))
            lines.append("")
            lines.append("- %s - %s" % (a.get("name"), a.get("title", "")))
            if params:
                lines.append("    %s" % params)
        static = "<noscript><pre>%s</pre></noscript>" % _esc("\n".join(lines))
        page = page.replace('<div id="sel"></div>', static + '<div id="sel"></div>')
    return page.encode("utf-8")


def _json(status, obj):
    return status, "application/json", json.dumps(obj, ensure_ascii=False).encode("utf-8")


def handle_request(reg, method, path, body=b""):
    """Mountable router. Returns (status, content_type, bytes) or None when the path is not ours.
    GET  /api/c-apps                      -> {"apps":[...], "errors":{...}}
    GET  /api/c-apps/<id>                 -> public manifest
    POST /api/c-apps/<id>/call/<action>   -> body = JSON args object -> call result
    GET  /c-apps/  and  /c-apps/<id>/     -> auto-rendered HTML"""
    path = path.split("?", 1)[0]
    if path == "/api/c-apps" and method == "GET":
        reg.scan()
        return _json(200, {"apps": [a.public() for a in reg.apps.values()], "errors": reg.errors})
    m = re.match(r"^/api/c-apps/([a-z0-9][a-z0-9_-]{0,31})$", path)
    if m and method == "GET":
        a = reg.get(m.group(1)) or (reg.scan() and reg.get(m.group(1)))
        return _json(200, a.public()) if a else _json(404, {"error": "unknown app"})
    m = re.match(r"^/api/c-apps/([a-z0-9][a-z0-9_-]{0,31})/call/([a-z][a-z0-9_]{0,31})$", path)
    if m and method == "POST":
        if len(body) > MAX_ARGS_BYTES:
            return _json(413, {"ok": False, "error": "request too large"})
        try:
            args = json.loads(body.decode("utf-8") or "{}")
        except ValueError as ex:
            return _json(400, {"ok": False, "error": "bad json: %s" % ex})
        if m.group(1) not in reg.apps: reg.scan()
        r = reg.call(m.group(1), m.group(2), args)
        return _json(r.pop("status", 200), r)
    if method == "GET" and path in ("/c-apps", "/c-apps/"):
        reg.scan()
        rows = "".join('<li><a href="/c-apps/%s/">%s</a> <small>v%s - %s</small></li>' % (a.id, _esc(a.manifest["name"]), _esc(a.manifest["version"]), _esc(a.manifest.get("description", ""))) for a in reg.apps.values())
        html = "<!doctype html><meta charset=utf-8><title>C apps</title><body style='font-family:system-ui;background:#0b1220;color:#e2e8f0;padding:24px'><h1>Vibe C apps</h1><ul>%s</ul></body>" % (rows or "<li>none</li>")
        return 200, "text/html; charset=utf-8", html.encode("utf-8")
    m = re.match(r"^/c-apps/([a-z0-9][a-z0-9_-]{0,31})/?$", path)
    if m and method == "GET":
        if m.group(1) not in reg.apps: reg.scan()
        if m.group(1) in reg.apps:
            return 200, "text/html; charset=utf-8", render_page(m.group(1), reg.apps[m.group(1)].public())
        return 404, "text/plain", b"unknown app"
    return None


def _esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


# --------------------------------------------------------------------------- agent glue (for vibe-agent.py TOOLS)
def agent_tools(reg, max_chars=4000):
    """{tool_name: (callable, description)} in the exact shape of vibe-agent.py TOOLS. One tool per app + capp_list."""
    def _short(app):
        parts = []
        for a in app.manifest["actions"]:
            parts.append("%s(%s)" % (a["name"], ",".join("%s:%s%s" % (p["name"], p["type"], "!" if p.get("required") else "") for p in a.get("params", []))))
        return "; ".join(parts)

    def capp_list(**_ignored):
        reg.scan()
        return json.dumps({"apps": [{"id": a.id, "name": a.manifest["name"], "actions": _short(a)} for a in reg.apps.values()], "errors": reg.errors})

    tools = {"capp_list": (capp_list, "-> installed C micro-apps (vibe-app/1) and their actions")}
    for app in reg.apps.values():
        def make(app_id):
            def tool(action="", args=None, **_ignored):
                r = reg.call(app_id, str(action), args if args is not None else {})
                r.pop("status", None)
                r.pop("ui", None)
                s = json.dumps(r, ensure_ascii=False)
                return s if len(s) <= max_chars else s[:max_chars] + "...[truncated]"
            return tool
        tools["capp_" + app.id.replace("-", "_")] = (make(app.id), "action, args (object) -> %s | %s" % (app.manifest["name"], _short(app)))
    return tools


# --------------------------------------------------------------------------- CLI
def serve(reg, host, port):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class H(BaseHTTPRequestHandler):
        server_version = "vibe-runner/1"
        def _do(self, method):
            n = int(self.headers.get("Content-Length", "0") or 0)
            body = self.rfile.read(n) if 0 < n <= (1 << 20) else b""
            r = handle_request(reg, method, self.path, body) or (404, "text/plain", b"not found")
            self.send_response(r[0]); self.send_header("Content-Type", r[1]); self.send_header("Content-Length", str(len(r[2]))); self.end_headers()
            self.wfile.write(r[2])
        def do_GET(self): self._do("GET")
        def do_POST(self): self._do("POST")
        def log_message(self, *a): pass
    srv = ThreadingHTTPServer((host, port), H)
    srv.daemon_threads = True
    return srv


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Vibe C micro-app runner")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for c in ("list", "validate", "call", "serve"):
        s = sub.add_parser(c); s.add_argument("--root", required=True); s.add_argument("--data-root")
        if c == "call":
            s.add_argument("id"); s.add_argument("action"); s.add_argument("--args", default="{}"); s.add_argument("--timeout-ms", type=int)
        if c == "serve":
            s.add_argument("--host", default="127.0.0.1"); s.add_argument("--port", type=int, default=18090)
    s = sub.add_parser("register"); s.add_argument("dir"); s.add_argument("--binary")
    a = ap.parse_args(argv)
    if a.cmd == "register":
        print(json.dumps(register(a.dir, a.binary), indent=1)); return 0
    reg = Registry(a.root, a.data_root)
    if a.cmd == "list":
        print(json.dumps({"apps": [x.public() for x in reg.apps.values()], "errors": reg.errors}, indent=1)); return 0
    if a.cmd == "validate":
        bad = reg.check_binary_manifests()
        print(json.dumps({"valid": sorted(reg.apps), "invalid": reg.errors, "binary_mismatch": bad}, indent=1))
        return 0 if not reg.errors and not bad else 1
    if a.cmd == "call":
        r = reg.call(a.id, a.action, a.args, a.timeout_ms); r.pop("status", None)
        print(json.dumps(r, ensure_ascii=False)); return 0 if r["ok"] else 1
    if a.cmd == "serve":
        srv = serve(reg, a.host, a.port)
        print("vibe-runner demo on http://%s:%d/c-apps/ (apps: %s)" % (a.host, a.port, ", ".join(reg.apps) or "none"), file=sys.stderr)
        srv.serve_forever()


if __name__ == "__main__":
    sys.exit(main())
