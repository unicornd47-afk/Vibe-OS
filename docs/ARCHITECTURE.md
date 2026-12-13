# Architecture

## System overview

    +------------------------------------------------------------------------------------------+
    | Vibe OS host                                                                             |
    |                                                                                          |
    |  swarm-linux (framebuffer desktop)          vibe-appserver.py (:8090, LAN)               |
    |  +-------------------------------+          +------------------------------------------+ |
    |  | F12 Apps window (native)      |          | /api/apps, /api/run/<name>   (legacy)    | |
    |  |  - legacy apps: plain stdout  |          | /api/c-apps                  (new)       | |
    |  |  - vibe-app/1: --vibe-call +  |          | /api/c-apps/<id>/call/<act>  (new, POST) | |
    |  |    native rendering of ui     |          | /c-apps/<id>/  auto-rendered page (new)  | |
    |  | F10 Browser (text-only HTML)  |--------->| /<name>/  legacy pages; vibe-app/1 -> 302| |
    |  +-------------------------------+   HTTP   +--------------------+---------------------+ |
    |          | argv, no shell                                        | imports              |
    |          v                                                       v                      |
    |  apps/<id>/<binary>  <---- vibe_runner.py (guards) <---- vibe-agent.py (tools capp_<id>)  |
    |  apps/<id>/app.json         Registry / run_process          LLM bridge (127.0.0.1:8080)  |
    |  apps/.vibe-data/<id>/      handle_request / agent_tools    build_static_app (zig cc)    |
    +------------------------------------------------------------------------------------------+

## The C micro-app contract

A vibe-app/1 app is one static executable plus one `app.json` in `<VIBEOS_ROOT>/apps/<id>/`.
`vibe_main()` (from `vibe_app.h`) implements the whole CLI:

    app --vibe-manifest                  -> one-line JSON: schema, id, name, version, description, actions[]
    app --vibe-health                    -> {"ok":true,"status":"ready"}
    app --vibe-call <action> [--args J]  -> {"ok":true,"result":<json>,"ui":{"blocks":[...]}}   exit 0
                                            {"ok":false,"error":"..."}                          exit 1 / 2 / 3

The author (a human or the local model, guided by `sdk/PROMPT_TEMPLATE.md`) writes only `main.c`. After a successful
build, `vibe_runner.register()` asks the binary for `--vibe-manifest` and writes `app.json`, keeping keys the agent
already wrote (`entry`, `built`, `build_s`, ...). The marker `"schema": "vibe-app/1"` is what every consumer checks.

## Consumers

| consumer | how it uses the contract | fallback |
|---|---|---|
| `vibe_runner.Registry` | scans `apps/*/app.json`, validates manifests and args, runs calls with guards | apps without the marker are ignored |
| `vibe-appserver.py` (patched) | mounts `vibe_runner.handle_request` for `/api/c-apps*` and `/c-apps*` | SDK import failure -> server starts without these routes |
| `vibe-agent.py` (patched) | `-I sdk` and `-s` on `zig cc`; auto-register after build; tools `capp_list` + `capp_<id>` | SDK import failure -> agent works without C-app tools |
| `swarm-linux` F12 (Build 25) | reads `app.json` directly (pure std Rust), calls `--vibe-call`, renders `ui.blocks` | no marker, non-JSON or broken reply -> legacy plain-stdout output |

## F12 native UI vs. F10 browser

The F10 browser in `swarm-linux` is a text renderer: it strips `<script>` and `<style>` and loads no images, so the
JavaScript page at `/c-apps/<id>/` cannot run there (it is meant for real browsers on the LAN). F12 therefore talks to
the binary directly and renders the JSON reply itself:

| block | F12 rendering |
|---|---|
| `heading {text}` | `== text ==` (accent colour) |
| `text {text}` | the text, one line per line |
| `metrics {items[label,value,unit]}` | `label: value unit` per item |
| `table {columns, rows}` | aligned columns `a | b`, a `-+-` rule, at most 200 rows (`... N more rows`) |
| `form {action, submit, fields}` | `[next] submit: action field=..` (a hint for the next call) |
| unknown block | `[type] {compact json}` |
| no blocks | `key: value` lines from `result` |
| `{"ok":false}` | `error: message` (red) |

Interaction in F12: the **Action >** button (only shown for vibe-app/1 apps) cycles the actions and pre-fills the Args
field with `<action> {defaults}`; Enter or **Run** calls it. The same works from the terminal and UDP command surface:
`app run <name> <action> [json | k=v ...]`. `app open <name>` lists the actions instead of test-running the app.

## Request flow (POST /api/c-apps/primes/call/is_prime)

1. `vibe-appserver.py` reads the JSON body (max 1 MiB) and hands it to `vibe_runner.handle_request`.
2. The registry checks the app id and action name against the manifest and validates the args (types, ranges, required).
3. `run_process` spawns `primes --vibe-call is_prime --args {"n":97}` in a new session with rlimits, a scrubbed
   environment, the private data dir as cwd/HOME, a wall-clock timeout and an output cap.
4. The JSON reply is checked and returned unchanged plus `app`, `action`, `runtime_ms`, `exit_code`, `timed_out`.
