# swarm-linux F12: native vibe-app/1 rendering (GUI Build 25)

`swarm-linux-f12-capp.patch` is a unified diff of `src/apps.rs` and `src/apps_ui.rs` against GUI Build 24
(`swarm-linux-musl-24-cpuopt`). No other source file changes; the UDP echo-storm filter (`udp_is_noise` in `main.rs`)
and the 2 Hz idle pacer (`pacer.rs`) are untouched. Pure std Rust, no new crates (it reuses the existing JSON parser in
`llm.rs`).

## What it adds

- **Detection** (`apps::parse_capp`): an app folder whose `app.json` has `"schema": "vibe-app/1"` and at least one valid
  action gets `AppInfo.capp` (actions, params, defaults, default action). The binary may be named relatively via
  `"binary"` and must stay inside the app folder.
- **Calls** (`apps::capp_args` + the existing `run_app`): `<action> [json | k=v ...]` becomes
  `<binary> --vibe-call <action> --args <json>` - argv only, no shell, same 8 s timeout and output cap as before.
- **Rendering** (`apps::render_capp`): `heading`, `text`, `metrics`, `table` (aligned, max 200 rows), `form` (next-call hint),
  unknown blocks as compact JSON, `result` as `key: value` when there are no blocks, `ok:false` as a red `error:` line.
- **UI**: badge `[static ELF, vibe-app/1]`, an **Action >** button that cycles the actions and pre-fills the Args field,
  an args hint built from the default action, and `app open` shows the action list instead of a test run.
- **Fallback**: no marker, non-JSON / broken reply, crash, timeout, or a first word that is not an action -> exactly the
  legacy plain-stdout output.

## Apply and build

    cd swarm-linux && patch -p1 < ../gui/swarm-linux-f12-capp.patch
    cargo test --release                                        # 141 passed in the reference tree
    cargo build --release --target x86_64-unknown-linux-musl    # same target/profile as Build 24

Preview without a framebuffer:

    swarm-linux --render-preview out.ppm --apps <apps-root> primes --apps-args 'is_prime n=97'
    swarm-linux --render-preview out.ppm --apps <apps-root> hello

## Install / roll back on a Vibe OS host

`swap-to-build25.sh` verifies the SHA-256 of the staged `swarm-linux-musl-25-capp`, keeps Build 24 as
`swarm-linux.bak-build24` and replaces `swarm-linux` atomically. `rollback-to-build24.sh` does the reverse. Both only
swap files; the running GUI loads the new binary when `vibeos-gui.service` is restarted (root).

New unit tests: `capp_detection_requires_schema_and_actions`, `capp_discovery_and_labels_keep_legacy_apps_unchanged`,
`capp_args_defaults_json_kv_and_legacy_fallback`, `capp_render_blocks_errors_and_non_json`,
`capp_run_open_and_fallbacks_end_to_end` (apps.rs) and `capp_action_button_cycles_actions_and_runs` (apps_ui.rs).
