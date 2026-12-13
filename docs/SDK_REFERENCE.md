# SDK reference (vibe-app/1)

## 1. CLI contract

| invocation | stdout (one JSON line) | exit code |
|---|---|---|
| `app --vibe-manifest` | `{"schema":"vibe-app/1","id","name","version","description","actions":[...]}` | 0 |
| `app --vibe-health` | `{"ok":true,"status":"ready"}` | 0 |
| `app --vibe-call <action> --args '<json object>'` | `{"ok":true,"result":<json>,"ui":{"blocks":[...]}}` | 0 |
| `app --vibe-call <action>` (args from stdin, empty = `{}`) | same | 0 |
| handler failed (`vibe_fail` / nonzero return) | `{"ok":false,"error":"<message>"}` | 1 |
| usage error or unknown action | `{"ok":false,"error":"..."}` | 2 |
| args invalid, not one JSON object, or larger than `VIBE_ARGS_MAX` (64 KiB) | `{"ok":false,"error":"..."}` | 3 |

Environment provided by `vibe_runner`: `VIBE_DATA_DIR` (private 0700 directory, also cwd and `HOME`) and `VIBE_APP_ID`.
Nothing else from the parent environment is passed through.

## 2. vibe_app.h API (C99, libc only)

### Entry point and types

    typedef struct { const char *id, *name, *version, *description; } vibe_app;
    typedef struct { const char *name; const char *title; const char *params; vibe_handler fn; } vibe_action;
    typedef int (*vibe_handler)(vibe_ctx *c);      /* 0 = ok, nonzero = failed */
    typedef struct vibe_ctx {
        const char *args;      /* always a valid JSON object text ("{}" when none) */
        const char *data_dir;  /* VIBE_DATA_DIR or "" */
        vibe_sb res;           /* the handler writes ONE JSON value here (object recommended) */
        vibe_sb ui;            /* UI blocks, appended via vibe_ui_* */
        char err[256];
    } vibe_ctx;
    int vibe_main(int argc, char **argv, const vibe_app *app, const vibe_action *acts, int nacts);
    #define VIBE_MAIN(app, actions)   /* defines main() calling vibe_main */

Constants: `VIBE_SCHEMA` = `"vibe-app/1"`, `VIBE_ARGS_MAX` = 64 KiB, `VIBE_OUT_MAX` = 1 MiB, `VIBE_REQ` (pass as the
default of `vibe_arg_int` to make an argument required). Action names: `[a-z][a-z0-9_]{0,31}`.

### Arguments

| function | behaviour |
|---|---|
| `int vibe_arg_int(c, key, def, lo, hi, &out)` | integer in `[lo, hi]`; `def = VIBE_REQ` = required; quoted integers ("42") accepted |
| `int vibe_arg_dbl(c, key, def, required, &out)` | number |
| `int vibe_arg_bool(c, key, def, &out)` | boolean |
| `int vibe_arg_str(c, key, def, buf, cap)` | string; `def = NULL` = required |
| `int vibe_fail(c, fmt, ...)` | sets the error message, returns 1 (`return vibe_fail(c, "...");`) |

All `vibe_arg_*` return 0 on success and 1 after setting a readable error in `c->err`.

### JSON reading

`vibe_json_valid(s)`, `vibe_json_find(json, key)`, `vibe_json_get_raw / _int / _dbl / _bool / _str`.
Getters return 1 = found, 0 = absent or null, -1 = wrong type.

### JSON writing (stateless; commas are automatic)

A comma is inserted unless the buffer ends in `{ [ : ,`, so values are simply appended in order.

    vibe_obj_begin / vibe_obj_end, vibe_arr_begin / vibe_arr_end, vibe_key(b, k)
    vibe_v_int, vibe_v_u64, vibe_v_dbl, vibe_v_bool, vibe_v_null, vibe_v_str, vibe_v_raw
    vibe_kv_int, vibe_kv_u64, vibe_kv_dbl, vibe_kv_bool, vibe_kv_str, vibe_kv_raw
    vibe_sb_init / vibe_sb_free / vibe_sb_raw / vibe_sb_fmt / vibe_sb_cstr      (string builder)

Invalid UTF-8 in output strings becomes U+FFFD.

### UI blocks

    vibe_ui_heading(c, text)            vibe_ui_text(c, text)
    vibe_ui_metrics_begin(c); vibe_ui_metric_str|int|dbl(c, label, value, unit_or_NULL); vibe_ui_metrics_end(c);
    vibe_ui_table_begin(c, "col1", "col2", NULL);
      vibe_ui_row_begin(c); vibe_ui_cell_str|int|u64|dbl(c, v); vibe_ui_row_end(c);
    vibe_ui_table_end(c);
    vibe_ui_form(c, action, submit_label, params_dsl)

## 3. Param DSL

Used in `vibe_action.params` and `vibe_ui_form`: space-separated `name:type[min..max]=default!`

- `type` is one of `int`, `num`, `str`, `bool`
- `[min..max]` optional range, `=default` optional default (pre-fills forms), trailing `!` = required
- example: `"n:int[2..1000000]=97!  label:str=hi"`

## 4. UI block specification (reply JSON)

    {"ok":true,"result":<json>,"ui":{"blocks":[
      {"type":"heading","text":"..."},
      {"type":"text","text":"..."},
      {"type":"metrics","items":[{"label":"...","value":<json>,"unit":"..."}]},
      {"type":"table","columns":["..."],"rows":[[<json>, ...], ...]},
      {"type":"form","action":"<action>","submit":"<label>","fields":[<param descriptor>, ...]}
    ]}}

Blocks are render-only data. The web page builds them with `textContent` (never `innerHTML`); the F12 renderer prints
them as text lines (see ARCHITECTURE.md). Numbers are parsed as IEEE doubles by the F12 renderer, so integers above
2^53 may be shown rounded there; emit such values as strings if exact display matters.

## 5. app.json v1 schema (`sdk/app.schema.json`)

| key | rule |
|---|---|
| `schema` | `"vibe-app/1"` (the marker; files without it are legacy apps) |
| `id` | `^[a-z0-9][a-z0-9_-]{0,31}$`, equal to the directory name |
| `name`, `version` | non-empty strings; `description` optional string |
| `kind` | `"c"` (kept for the agent's own metadata) |
| `binary` | relative path inside the app directory (legacy absolute `entry` accepted if it stays inside) |
| `source` | relative path, normally `main.c` |
| `actions` | at least one `{name, title?, params?: [{name, type, required?, min?, max?, default?}]}` |
| `limits` | `timeout_ms` 50..600000 (default 5000), `max_mem_mb` 4..4096 (default 64), `max_output_kb` 1..4096 (default 256) |
| `ui` | `{title?, default_action?}` |
| `data_dir` | directory name under `apps/.vibe-data/` (default = id) |

`app.json` is normally generated: `python3 sdk/vibe_runner.py register apps/<id>` asks the binary for `--vibe-manifest`
and keeps existing keys.

## 6. vibe_runner.py

CLI:

    vibe_runner.py register APP_DIR [--binary B]          create / refresh app.json from --vibe-manifest
    vibe_runner.py list     --root APPS [--data-root D]
    vibe_runner.py validate --root APPS                   exit 1 on invalid manifests or binary/manifest mismatch
    vibe_runner.py call     --root APPS ID ACTION [--args JSON] [--timeout-ms N]
    vibe_runner.py serve    --root APPS [--host 127.0.0.1] [--port 18090]

Python API: `Registry(root, data_root=None)` (`scan()`, `get(id)`, `call(id, action, args, timeout_ms=None)`),
`register(app_dir, binary=None, limits=None)`, `validate_manifest(m, app_dir=None)`, `check_args(action, args)`,
`handle_request(reg, method, path, body=b"")` -> `(status, content_type, bytes)` or `None`, `agent_tools(reg)`,
`run_process(argv, stdin, cwd, env, timeout_ms, mem_mb, out_kb)`, `render_page(app_id)`.

HTTP routes served by `handle_request`:

| method + path | result |
|---|---|
| `GET /api/c-apps` | list of apps with actions |
| `GET /api/c-apps/<id>` | one manifest |
| `POST /api/c-apps/<id>/call/<action>` | call with the JSON body as args (400 on bad JSON) |
| `GET /c-apps/` | HTML index |
| `GET /c-apps/<id>/` | auto-rendered HTML page (forms from the manifest, blocks from replies) |

## 7. swarm-linux F12 command surface

    app list | app open <name> | app refresh | app edit <name> [part]: <text>
    app run <name> [args]                       legacy apps: args are split into argv (no shell)
    app run <name> [<action> [json | k=v ...]]  vibe-app/1 apps: --vibe-call <action> --args <json>

For a vibe-app/1 app: empty args = default action with its defaults; `k=v` values that parse as numbers, `true`,
`false` or `null` stay literals, everything else becomes a string; a first word that is not an action falls back to the
legacy argv run.
