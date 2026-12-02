# ZenBench 2 — complete build spec

Read-only planning: nothing was written, installed or run, so the CPU/RAM budget numbers are design targets, not measurements. I read all of `zenbench.py`, `zenbench-helper`, the install/uninstall/fan-auto files, `zencool.ino`, zbmon's `collector.py`/`helper.py`/installer, and grepped the tests for the attributes they use.

Defaults assumed from the previous plan:
- Legacy files are still written.
- Retention is 30 days at full resolution, then 10 s averages.
- No power preset goes above 90/75.
- Closing the window quits.
- Startup actions are off.
- Reports are in English, HTML + PDF.

Two additions I am specifying rather than asking about: charge limit 60 and CSV flush batching (both in §2 and §0).

---

## 0. Principles and performance budgets

**P1. Not felt.** Every feature must fit the budgets below. A feature that cannot is cut or made on-demand.

**P2. Work scales with what is looked at.** Hidden window: no widget updates and no draws. Collapsed group: no updates. Sensors category collapsed and unpinned: not read.

**P3. One tick.** A single `GLib.timeout_add_seconds` sampler tick drives everything (status, rules, alerts, recorder, ZenCool watts). No second periodic timer.

**P4. Push, not poll.** Serial uses a GLib IO watch, hot-plug uses inotify (`Gio.FileMonitor`), the power profile uses D-Bus (already there).

**P5. Helper security model unchanged.** Names and whitelisted values only; all new helper commands are read-only.

**P6. Never lose data.** Originals are never modified; all migrations are idempotent.

### Budgets (i7-12700H, % of one core, 60 s average)

| State | GUI CPU | Helper CPU | Helper requests | Disk |
|---|---|---|---|---|
| Hidden, idle, rate Auto (5 s) | ≤ 0.15 % | ≤ 0.10 % | 1 / 5 s, level `min` | 0 writes |
| Hidden, idle, rate 1 s | ≤ 0.5 % | ≤ 0.3 % | 1 / s, `min` | 0 |
| Hidden, recording, 1 s | ≤ 0.7 % | ≤ 0.6 % | 1 / s, `full` | 1 commit / 30 s, ≤ 25 KB/min |
| Visible, Live page | ≤ 2.5 % | ≤ 0.6 % | 1 / s, `full` | as above |
| Visible, Sensors page, default folds | ≤ 4 % | ≤ 1.2 % | 2 / s | 0 |
| ZenCool connected (added cost) | +0.05 % | 0 | 0 | 0 |

- **RAM:** GUI RSS ≤ 130 MB steady, growth ≤ 2 MB/h while recording (no unbounded lists). Helper ≤ 20 MB.
- **Wakeups:** hidden idle ≤ 2/s for the GUI (tick + ZenCool line). The helper has 0 wakeups between requests: `select` timeout becomes `None` unless a fan is forced full, then 1.0 s as today.

### Deterministic gates (machine-independent, asserted in tests through a `zb.perf.PERF` counter dict)
- `label_updates` and `queue_draws` while hidden: 0.
- GUI file reads per tick: ≤ 6 hidden-idle, ≤ 30 full.
- Helper file operations per `min` sample: ≤ 16.
- SQLite commits: ≤ 3/min while recording, 0 otherwise.
- `mem_top` requests while the Memory page is not visible: 0.
- `read_sensors` requests while the Sensors page is hidden and nothing is pinned: 0.
- Subprocess spawns per minute while hidden: 0.

### How each feature stays inside
- **Sampling levels.** `full` when visible, recording, or a benchmark runs. Otherwise `min`.
- **Auto rate.** 1 s when visible, recording or benchmarking; 5 s otherwise. Never slower than 5 s, because the helper watchdog is `WATCHDOG_S = 10`.
- **Hot files.** `/proc/meminfo`, `/proc/pressure/*`, `/proc/vmstat`, battery and cpufreq files are kept open and read with `os.pread(fd, n, 0)` (class `FastFile`). On hidden-idle ticks only meminfo, memory pressure and battery status are read.
- **Fix existing waste (Phase 0).**
  - `log_row()` rewrites two labels every sample even when hidden; it is called before the `ui_visible()` gate in `on_sample`.
  - `pe_clocks()` and `user_reads()` each read all 20 `scaling_cur_freq` files per tick.
  - The helper calls `cpu_list()` twice per sample, re-lists hwmon/power_supply every sample, and takes the ACPI lock five separate times.
  - `on_tab` writes config on every tab switch. Debounce to 2 s.
  - `systemctl is-active thermald` is spawned every 30 s. Replace with a read of `/sys/fs/cgroup/system.slice/thermald.service/cgroup.procs`; fall back to the old call only if `/sys/fs/cgroup/system.slice` is missing.
- **Widgets.** All label writes go through `setl(label, text)`, which skips unchanged text and counts updates. Graphs keep `array('f')` rings, draw only when mapped, and decimate to one min/max pair per pixel.
- **Recorder.** No per-session Python lists. Rows are buffered (≤ 60) and written with `executemany` every 30 s (WAL, `synchronous=NORMAL`). Summaries are computed once at stop by SQL aggregates.
- **Legacy CSV logger.** Flush every 5 s instead of every row (behaviour change: a crash can lose ≤ 5 s).
- **Lazy construction.** New pages (Sessions, Mod Lab, Sensors, Control) are built on first show. `sqlite3`, `cairo` and the report code are imported on first use.
- **Self-overhead meter.** Status strip chip `ZB 0.3 % · 98 MB`, refreshed every 5 s from `/proc/self/stat` and `/proc/<helper pid>/stat`. The tooltip shows GUI %, helper %, RSS, wakeups/s (context-switch delta), commits/min and current level/rate.

---

## 1. UI map

Window: default 1420×860 (unchanged). Header 47 px, status strip 38 px, body 775 px. Body is `Gtk.Paned`: sidebar 340 px, page stack on the right.

**Compatibility contract.** `zenbench.Win` keeps every attribute the tests use, with the same semantics:
`result, fan_lbl, helper, stack, pw_active, pw_info, pw_warn, pw_btns, hold_chk, hold_count, log_rows_cache, last_rows, bench, stats_text, mem_stats_text, clock_stats_text, mem_warn, dialog, cmp_grid, cmp_rows, cmp_kind, cmp_kinds, cmp_base, cmp_valid, assist, run_label, run_notes, hlabel, fan_btns, fan_full_btn, fan_auto_btn, fan_chk, fan, stress_spin, stress_dd, stress_secs, start_log, stop_log, live, big, membig, memv, mem_bar, mem_gpu_lbl, memtop_grid, bbtns, png_btn, png_lbl, graph, int_dd, chg_btns, chg_lbl, st, ppd, last, set_profile, ui_visible`.
Stack child names `bench`, `log`, `cmp`, `mem` stay. `log_rows_cache` becomes a property returning `recorder.rows(last_log_session)` in the legacy dict shape.

### 1.1 Header bar
- Centre: `Adw.ViewSwitcher` with 8 pages, in this order (stack name in brackets): Live [`log`], Sessions [`sess`], Benchmarks [`bench`], History [`cmp`], Mod Lab [`lab`], Sensors [`sens`], Control [`ctl`], Memory [`mem`].
- Right: rate dropdown `int_dd` = `1 s, 2 s, 5 s, Auto` (indexes 0–2 unchanged), then a menu button: Settings, Health, Keyboard shortcuts, Open data folder, About.
- First launch opens Live. Afterwards the last tab is restored (existing `tab` key; `ZENBENCH_START_TAB` still wins).

### 1.2 Status strip (always visible, one row, left to right)
1. `REC` toggle. Idle: "Record". Recording: red dot + elapsed + session name. Click starts or stops a work session.
2. `PKG 42.1 W`
3. `CPU 71 °C` (red at ≥ 90)
4. `BRD 48 °C`
5. `P 3890 MHz` (P effective median)
6. `RAM 9.6 GB`
7. `F 5200/2400`
8. `ZC 34.5 ° 3100 AUTO` (hottest probe, rpm, mode; grey "ZC off" when not connected; hidden when `zencool.enabled` is false)
9. Preset chip: `Script`, or `90/75 HOLD`
10. `AC 77 %` or `BAT 77 %`
11. Active limit badges only (max 3, then `+n`), same colours as today
12. Pinned sensors (0–4)
13. Spacer
14. Alert bell with unread count; opens a popover with the last 20 alerts and a "Mute 10 min" button
15. Overhead chip

If the strip overflows, hide in this order: pinned sensors, item 7, item 5. Each item has a tooltip with the full name and source.

### 1.3 Sidebar (foldable groups, fold state saved in `ui.folds`, F9 hides it)
Default fold state must fit 775 px without scrolling.

| Group | Default | Contents |
|---|---|---|
| Helper bar | shown | existing `hbar`, `hlabel`, `hbtn` |
| SESSION | open | Name entry, Setup dropdown, `Start` / `Stop`, marker entry + `Mark` button, last 3 events |
| SCENES | open | Up to 6 scene buttons (those with `quick: true`), active scene highlighted, `Edit…` link opens Control |
| POWER LIMITS | open | existing three buttons, `More ▾` menu with the extra presets, Hold checkbox, `pw_active`, `pw_zones`, `pw_warn`, `pw_info` |
| FANS | open | existing 3×2 button grid, `fan_lbl` |
| ZENCOOL | open | state line; mode buttons `Auto / Quiet / Max / Fixed`; fixed % slider (visible in Fixed); probe lines `name 34.5 °C`; `rpm · duty %`; alarm bar |
| LIVE | collapsed | existing big numbers and `live` grid, `assist` bar |
| MEMORY | collapsed | existing content |
| LIMIT REASONS | collapsed | existing 8 badges |
| STATUS | collapsed | existing grid + charge limit buttons `60 % / 80 % / 100 %` |
| LOGGER | collapsed | existing Start/Stop logging + label |

The `assist`, `mem_warn` and `pw_warn` bars also raise an alert, so a collapsed group never hides a warning.

### 1.4 Live page (`log`)
- Toolbar: window `5 / 15 / 60 min`; series toggles (W, CPU °C, board °C, VID, P MHz, RAM, F1, F2, ZC probes, ZC rpm, ZC duty); `Save graph as PNG` (`png_btn`, `png_lbl`); `Reset min/max`.
- `Graph` (existing class, extended): event ticks on the time axis with a hover tooltip.
- Min/Max/Avg table for W, CPU, board, P eff, RAM, each ZenCool probe, rpm.
- Existing logger table (`table`), last 14 rows, updated only while visible.

### 1.5 Sessions page (`sess`)
- Left column, "Record": Name; Setup dropdown + `New setup…`; Tags entry; Notes entry; Ambient °C spin (optional, empty by default); "Scene during session" dropdown (default None) + "Restore after" check (default on); "Also write CSV" check (default off); `Start` / `Stop`.
- Right column, "Now": elapsed, samples, running avg/max W, max CPU, throttle seconds by cause, ZenCool hottest probe, top 5 apps by CPU time.
- Bottom: event timeline list (time, icon, text), newest first. Marker entry bound to Ctrl+M.

### 1.6 Benchmarks page (`bench`)
Everything existing stays in place and behaves the same, including `Fan full` (still ends with both fans on auto). Added row under the Label/Notes row:
- Setup dropdown
- "Scene during run" dropdown (default None) + "Restore after" (on)
- "Wait for cooldown ≤ [50] °C" check (default off; spin 35–70)
- "Repeat ×[1]" spin 1–10
- `Queue…` button: popover with an ordered list of benchmarks, add/remove, run all
- `Custom ▾` menu listing custom workloads

Pre-flight strip above the terminal: six small indicators (AC, start temp, background load, power profile, zones agree, ZenCool OK), each green/amber with a tooltip. Informational only; it never blocks a run.

Result card (replaces the plain `result` text visually; the `result` label still holds the same text): score, Δ vs baseline, Δ vs previous same-setup run, validity score with reasons, "limited by" line (top two causes in seconds).

### 1.7 History page (`cmp`)
Toggle at top: `Runs | Compare`.
- **Runs** (default): filter entry (Ctrl+F), filters for kind, setup, date range, "Hide invalid", "Starred only". `Gtk.ColumnView` with columns Date, Kind, Name, Label, Setup, Score, Δ, Validity, Avg W, Max °C, Limited by, Notes. Row actions: star, set baseline, edit label/notes/tags/setup, export CSV, add to report, delete (soft). Selecting a row opens the detail pane on the right (460 px): conditions, summary metrics, replay graph from stored samples, events, top apps.
- **Compare**: the existing controls and `cmp_grid`, unchanged, plus a trend chart (score and avg W over time) for the selected benchmark and setup. The grid shows the last 300 rows at most.

### 1.8 Mod Lab page (`lab`)
- Setup dropdown; Scene dropdown; Ambient °C; "Add Cinebench 10 min" check (off); load minutes spin (default 10); `Run protocol` / `Cancel`.
- Step list with live state: Pre-check, Cooldown, Idle baseline, Load, Recovery, (Cinebench), Report.
- Results table of past lab runs; select two rows, then `Before / after report`.
- Sweep panel: preset checklist (default `90_45, 90_55, 90_65, 90_75`), minutes per step (default 3), `Run sweep`. Result table and chart; the "best" row is marked.

### 1.9 Sensors page (`sens`): see §3.

### 1.10 Control page (`ctl`)
Five panels in a scrolled column:
1. **Scenes**: list (name, summary such as "F1 full · ZC MAX · 90/75"), `Apply`, `Edit`, `Duplicate`, `Delete`, `New`. The editor dialog has one row per controller, each with a "leave unchanged" option, plus a "Quick button" switch.
2. **Automation**: scene dropdowns for "At startup", "On charger plugged", "On charger unplugged", "At benchmark start (default)", "At session start (default)". All default to None.
3. **Rules**: list with enable switch, name, state (idle / active since …), `Edit`, `New`. Editor: up to 3 conditions (metric, operator, value), "for N s", scene, release ("when false for N s"), "Restore previous state" check, "Notify" check.
4. **Laptop**: same controls as the sidebar for fans, power (all presets as a list with PL2 / PL1 / tau) and charge limit.
5. **ZenCool**: connection state, port, firmware, probe count; mode buttons; fixed % slider (0–100, step 5, warning text below 25); curve start (21–61) and full (start+4 … 65) spins + `Apply curve`; "Send CPU watts" switch; `Rescan probes`; probe name entries (4); "On exit" dropdown; `Reconnect`; last 10 device replies.

### 1.11 Memory page (`mem`): unchanged.

### 1.12 Settings (`Adw.PreferencesDialog`, Ctrl+,)
Pages: General, Recording, Benchmarks, Alerts, ZenCool, Data, Advanced. Keys and defaults are in §4.4.

### 1.13 Health (dialog from menu)
Check list with green/amber/red and a one-line fix hint each (§5 `health`, plus user-side checks: ZenCool port and permission, udev rule file, brltty conflict, zbmon running, DB quick-check, benchmark paths). A live budget table shows current values against §0.

### 1.14 Shortcuts (AZERTY-safe: letters, comma, function and navigation keys only)

| Keys | Action |
|---|---|
| Ctrl+PgUp / PgDn | previous / next page |
| Alt+L, S, B, H, A, N, C, M | Live, Sessions, Benchmarks, History, Mod Lab, Sensors, Control, Memory |
| Ctrl+R | start / stop session |
| Ctrl+M | add marker |
| Ctrl+L | start / stop CSV logger |
| Ctrl+B | re-run last benchmark |
| Ctrl+F | filter (History, Sensors) |
| Ctrl+E | export selected run |
| Ctrl+, | Settings |
| F1 | shortcuts window |
| F9 | toggle sidebar |
| Ctrl+Q | quit |
| Ctrl+Shift+C / A | terminal copy / select all (existing) |

Toasts use `Adw.ToastOverlay`. The Copy button label trick in `toast()` stays in place for the copy actions, so tests see the same label.

---

## 2. Controllers, scenes, rules, ZenCool

### 2.1 Controllers (`zb/core/controllers.py`)

| Key | Allowed values | How applied |
|---|---|---|
| `fan1` | `auto`, `full` | helper `fan1_auto` / `fan1_full` |
| `fan2` | `auto`, `full` | helper `fan2_auto` / `fan2_full` |
| `power` | `script` or a name from the helper's `PROFILES` (from `info`) | helper `power_profile` |
| `hold` | `true`, `false` | GUI `hold_chk` |
| `charge` | `60`, `80`, `100` | helper `charge_limit` |
| `zc_mode` | `AUTO`, `QUIET`, `MAX`, `FIX` | serial |
| `zc_fix` | integer 0–100 (used with `FIX`) | serial `FIX n` |
| `zc_curve` | `[start, full]`, integers, 21 ≤ start ≤ 61, start+4 ≤ full ≤ 65 | serial `CURVE a b` |
| `zc_watts` | `true`, `false` | GUI flag |

Validation happens in `controllers.validate(key, value)` before anything is sent. Unknown keys or values are dropped with a toast.

**Charge 60.** Add `60` to the helper's `CHARGE_LIMITS`. It follows the existing whitelist pattern and matches ASUS's own 60/80/100 battery modes.

**Extra power presets** (helper table only, all at or below the existing 75 W / 90 W ceilings, AC-only like today, tau 448 s unless noted):

| Name | PL2 | PL1 | tau |
|---|---|---|---|
| `90_75` (existing) | 90 | 75 | 448 |
| `80_75` (existing) | 80 | 75 | 448 |
| `90_65` | 90 | 65 | 448 |
| `90_55` | 90 | 55 | 448 |
| `90_45` | 90 | 45 | 448 |
| `75_75` | 75 | 75 | 448 |
| `65_65` | 65 | 65 | 448 |
| `55_55` | 55 | 55 | 448 |
| `45_45` | 45 | 45 | 448 |
| `35_35` | 35 | 35 | 448 |
| `90_75_t56` | 90 | 75 | 56 |
| `90_75_t28` | 90 | 75 | 28 |

No fan duty control: the EC only offers full/auto on the registers already verified. No new EC writes.

### 2.2 Scenes
A scene is `{id, name, quick, set: {controller key: value}}`. Missing keys are left unchanged.

- **Apply order:** `power`, `hold`, `fan1`, `fan2`, `charge`, `zc_curve`, `zc_mode` (+ `zc_fix`), `zc_watts`.
- Each step reports ok or failed. One failure does not stop the rest. A toast summarises ("Max cooling: 4 applied, power refused: charger offline"). An event `scene_applied` is logged.
- ZenCool keys are skipped with a note when the device is not connected. For the startup scene they are applied on connect if that happens within 30 s.

**Shipped scenes** (editable; none is applied automatically):

| Name | Sets | Quick |
|---|---|---|
| Max cooling | fan1 full, fan2 auto, zc_mode MAX, power 90_75 | yes |
| Quiet dev | fan1 auto, fan2 auto, zc_mode QUIET, power script | yes |
| Benchmark | fan1 full, fan2 auto, zc_mode AUTO, zc_watts true | yes |
| Stock | fan1 auto, fan2 auto, zc_mode AUTO, power script | yes |

**Temporary application (restore).** When a trigger applies a scene with "restore":
- Snapshot the current value of only the keys the scene sets, and push it on a stack.
- On trigger end, pop and re-apply.
- If the user changes a controller by hand meanwhile, that key is removed from the snapshot (manual wins).
- Snapshot sources: `fan1`/`fan2` from the helper's forced state mirrored in the GUI; `power` from the override name or `script`; `charge` from sysfs; ZenCool from the tracked state.

**Triggers.**
- **Startup:** after the helper is ready.
- **Charger plugged / unplugged:** from the `ac_online` change in the sample.
  - The existing unplug fallback to `script` runs first and is not configurable.
  - `power` values other than `script` are ignored in the unplug scene; the editor greys them.
- **Benchmark start / end and session start / end:** restore optional.
- **Rules.**
- **Exit:** fans always go to auto (helper invariant). Power behaves as today. ZenCool follows `zencool.on_exit`.

### 2.3 Rules (`zb/core/rules.py`)
Rule: `{id, name, enabled, when: [{metric, op, value}] (1–3, all must hold), for_s, scene_id, release_s, restore, min_on_s, notify}`.

- **Metrics:** `pkg_w, cpu_temp, board_temp, zc_t_max, zc_t0…zc_t3, zc_rpm, zc_duty, zc_alarm, limit:<NAME>, ac, bat_pct, assist_w, mem_psi_some, mem_avail_gb, fan1_rpm, fan2_rpm, bench_running, session_recording`.
- **Operators:** `>=, <=, ==, !=`.
- **Evaluation:** once per tick.
  - A rule turns on after its conditions hold for `for_s`.
  - It turns off after they fail for `release_s`, and not before `min_on_s` (default 30).
- **Priority:** list order. A key held by a higher active rule is not overwritten by a lower one. A manual change takes that key away from the rule until the rule next turns on.
- **Missing data:** a rule whose metric is `None` (hidden `min` level, device absent) is not evaluated. If any enabled rule needs a `full`-only metric, the sampler stays at `full`. The Rules panel shows "keeps full sampling on" next to such rules.

**Shipped rules (disabled):**
- "VRM hot → ZenCool MAX": `zc_t_max >= 55` for 5 s; release 60 s; restore.
- "Heavy load → Fan 1 full": `pkg_w >= 45` for 10 s; release 60 s; restore.

### 2.4 ZenCool integration (`zb/core/zencool.py`, class `ZenCool`)

**Why user-side, not the helper.** No root is needed, it keeps the root surface unchanged, and the device has its own fail-safes.

**Permissions.** `install.sh` installs `/etc/udev/rules.d/70-zencool.rules` (number below 73, so `uaccess` works) with one line per USB ID:

`SUBSYSTEM=="tty", ATTRS{idVendor}=="1a86", ATTRS{idProduct}=="7523", TAG+="uaccess", ENV{ID_MM_DEVICE_IGNORE}="1"`

- IDs: `1a86:7523`, `1a86:5523`, `1a86:55d4` (CH340/CH341/CH9102); `0403:6001` (FT232); `2341:0043`, `2a03:0043`, `2341:0001` (ATmega16U2/8U2); `10c4:ea60` (CP2102).
- Then `udevadm control --reload` and `udevadm trigger --subsystem-match=tty`.
- This gives the logged-in user access without the `dialout` group or a re-login, and stops ModemManager probing. `uninstall.sh` removes the file.

**Discovery.**
1. If `ZENBENCH_ZENCOOL_PORT` is set (tests), use it.
2. If `zencool.port` is not `auto`, use that path.
3. Otherwise list `/sys/class/tty/ttyUSB*` and `ttyACM*`. For each, walk up from `realpath(device)` at most 4 levels to find `idVendor`/`idProduct`, and keep those in the ID list.
4. Probe candidates one at a time.
5. On success, store the matching `/dev/serial/by-id/…` path in `zencool.port` (pinned). Other serial devices are then never opened, which matters because opening a Nano resets it.

**Open.** `os.open(path, O_RDWR|O_NOCTTY|O_NONBLOCK)`; `termios` raw mode, 115200 8N1, `CLOCAL|CREAD`, no flow control; `TIOCEXCL`. No pyserial (it is not installed).

**Handshake.** Within 4 s accept either a `{"hello":"ZenCool vX.Y",…}` line or a status line containing `t, rpm, duty, mode, alarm`. Anything else: close and mark "not a ZenCool".

**Reading.** `GLib.io_add_watch(fd, IN|HUP|ERR)`. Read what is available, split on `\n`, `json.loads` each line; lines over 256 bytes or invalid JSON are dropped and counted.

**States.**
- `disabled`
- `searching`
- `no_device`
- `no_permission` (EACCES; Health shows the udev fix)
- `connecting`
- `connected`
- `stale` (no status line for 3 s, checked on the sampler tick)
- `lost` (HUP/ERR or stale for 10 s; the port is closed)

**Hot-plug.** `Gio.FileMonitor` on `/dev`, filtered to names starting `ttyUSB` / `ttyACM`. On create, wait 1.5 s, then run discovery. No polling. Suspend/resume is covered by `hello`.

**Commands.** One queue, at least 60 ms between writes, at most 30 bytes per line.
- `AUTO`, `QUIET`, `MAX`, `FIX n`, `CURVE a b`, `SCAN`: wait for the matching `{"ok":…}`, `{"err":…}` or `{"probes":n}` for 1.5 s; retry up to 2 times; then confirm from the next status line (`mode`). Failure raises a toast and a `zc_cmd_failed` event.
- `W x`: no reply expected. Sent once per sampler tick as `W %.1f` when connected, `zc_watts` is on, and watts are known. All rates (1/2/5 s) are inside the firmware's 10 s timeout. If the helper is down, nothing is sent and the firmware falls back to its curve.

**On `hello`** (first connect or any later reset):
- Log `zc_boot`.
- Set tracked state to firmware defaults (AUTO, curve 45/60).
- If `zencool.apply_on_connect` is true (default), re-send the desired curve and mode.
- If connected without a `hello`, the curve is shown as "unknown until set".

**Probes.** Names come from `zencool.probe_names` by index. If the probe count changes, show a banner: "Probe count changed 2 → 3: check the names".

**ZenBench-side alarm logic** (the firmware reports only one alarm; see firmware notes):
- `HOT` if any probe ≥ 75 °C.
- `NO_PROBE` if `t` is empty or all null.
- `STALL` and `NO_RPM_SIGNAL` are taken from the `alarm` field.

**Recording.** The latest status is copied into each sample (`zc_t0…3, zc_rpm, zc_duty, zc_mode, zc_alarm`). These fields are also added to the CSV logger as new columns at the end, to Live graphs, session summaries, History detail and reports.

**Exit.** `zencool.on_exit` = `auto` (default: send `AUTO`, blocking write ≤ 100 ms, in `cleanup()`), `keep`, or `max`. On a crash nothing is sent; the firmware's own protections remain.

### 2.5 Firmware notes (v1.1 as read)
Risks and bugs that ZenBench works around:
1. **Reset on connect.** Opening the port resets the Nano (DTR): beep, 3 s at 100 %, mode back to AUTO, curve back to 45/60. Hence one open per app run and re-apply on `hello`.
2. **Nothing is persisted.** `CURVE` is lost on every reset.
3. **One alarm at a time**, in priority STALL > NO_RPM_SIGNAL > NO_PROBE > HOT. With no tach wire, `NO_RPM_SIGNAL` hides `HOT` and `NO_PROBE` forever (the buzzer still sounds).
4. **No read-back** of curve or fixed %; the status line does not carry them.
5. **Probes have no IDs.** Index follows bus order, so adding a probe can shift names.
6. **`FIX` bypasses `MIN_RUN_DUTY`**, and stall detection needs duty ≥ 30. `FIX 5`–`FIX 29` can leave a stopped blower undetected until 65 °C. `FIX` with no number means 0 %.
7. **Loose parsing.** Any line starting with `W` sets watts (`W` alone = 0). Prefix matches (`AUTOx`). No checksum; a dropped byte can corrupt a command (covered by ack + retry).
8. **`T_PANIC` is fixed at 65 °C**, so a curve "full" above 65 has no effect. The GUI caps full at 65.
9. **Boost threshold fixed at 75 W.** With PL1 = 75 W the package sits right on it; the slow ramp-down (3 %/s) hides most flapping.
10. **A mode set by the PC stays forever** if the PC goes away (for example QUIET or FIX 0). Only the 65 °C panic protects.
11. **brltty on Ubuntu** can grab CH340 adapters so no `ttyUSB` appears. Health detects "USB 1a86 device present, no tty" and shows the fix. ZenBench does not change it.

Optional firmware v1.2 (separate, not required; ZenBench detects it from the `hello` version):
- `INFO` command: version, uptime, curve, fixed %, probe ROM addresses.
- Curve and mode stored in EEPROM.
- `alarms` as an array.
- Host heartbeat: if mode ≠ AUTO and no line from the host for 30 s, return to AUTO.
- `BOOST n` to set the watt threshold.
- Clamp `FIX` 1–24 up to 25.
- Stricter command matching.
- Hardware option: 10 µF capacitor RESET–GND to stop reset-on-connect (must be removed to upload).

---

## 3. Sensors page

### 3.1 Layout
- Top bar: search entry (matches name, category, tooltip); `Expand all` / `Collapse all`; `Reset min/max/avg` with "since HH:MM"; `Copy all as text`; "Show only pinned" toggle.
- Body: one `Gtk.ColumnView` on a `Gtk.TreeListModel` (category → sensor). Columns: star (pin), Name, Value, bar (with min/max ticks, where a range exists), Min, Max, Avg, unit.
- Every row has a tooltip: one plain sentence on what it is and one on how to read it, plus the source in brackets.
- Colours: amber/red per catalogue thresholds. Booleans show Yes/No; Max means "ever yes"; Avg means "% of time".
- **Default fold:** Pinned, Temperatures and Throttling open; everything else collapsed. Fold state saved in `sensors.folds`.
- **Pinning:** star adds to Pinned; "Show in status strip" (max 4) from the row menu.
- **Last category:** "Not available on this laptop", listing each missing item with its reason.

### 3.2 Reading and tiers
- A category is read only if it is expanded or contains a pinned sensor. Nothing is read while the page is hidden, except strip-pinned sensors while the window is visible.
- **Tiers:** fast (every tick), slow (5 s), very slow (30 s for NVMe temperature, 60 s for NVMe SMART), static (once, from `info`).
- **NVMe:** every temperature or SMART read is an admin command that wakes the drive from its low-power state. NVMe is therefore never read unless its category is open, and never faster than 30 s.
- Root-only data comes from the helper's `read_sensors`. Everything world-readable is read by the GUI in `zb/core/sensors_user.py`.
- Min/Max/Avg are kept GUI-side per sensor.

### 3.3 Catalogue (`zb/core/sensor_catalog.py`; one entry = id, category, name, tooltip, unit, precision, source, tier, warn, crit)
"H" = helper `read_sensors` group; "U" = user-side; "S" = existing sample; "ZC" = ZenCool.

**Temperatures** (fast)
- CPU (EC sensor); Board (EC sensor): S
- CPU package; hottest core; core average; P-cores max; E-cores max; each core (6 P + 8 E): H `temps` (MSR 0x1B1, 0x19C)
- Distance to throttle point (TjMax − offset − hottest): H `temps` + `info`
- ZenCool probes 1–4 (user names): ZC
- ACPI thermal zones (each): U `/sys/class/thermal`
- Other hwmon temperatures (PCH, Wi-Fi, …): U
- NVMe composite / sensors: U hwmon, 30 s

**Throttling** (fast)
- "Anything limiting the CPU right now": derived
- Limit reasons now: PROCHOT, Thermal, Residency regulation, Running-average thermal, VR thermal, VR current (TDC), Other/IccMax, PL1, PL2, Max turbo, Turbo attenuation: H `throttle` (0x64F bits 0–13)
- "Limit reasons seen since boot" (log bits 16+, text): H `throttle`
- iGPU limit reasons; ring limit reasons: H `throttle` (0x6B0, 0x6B1)
- Core flags (any core): thermal throttling, PROCHOT, critical, power-limit notice, current limit, cross-domain: H `temps`
- Package flags: thermal, PROCHOT, critical, power-limit notice: H `temps`
- Kernel throttle counters (core/package events, time, events/s): U `thermal_throttle`
- Cooling devices (each): U

**Power** (fast)
- CPU package W: S
- Cores (P+E); iGPU; Platform total (PSys, if present); Rest of package: H `power`
- Package vs PL1 %; vs PL2 %: derived
- Battery charge/discharge W; system power on battery: U
- Estimated current (W ÷ VID): S

**Power limits** (slow)
- Effective PL1 / PL2 (lowest enabled)
- MSR PL1, PL1 enabled, tau, PL2, PL2 enabled, lock bit
- PL4
- TDP
- PSys PL1/PL2
- Cores limit (PP0)
- MMIO PL1/PL2/PL4/tau/enabled
- Allowed range (DPTF)
- ZenBench override and hold state

Source: H `limits` (0x610, 0x601, 0x614, 0x65C, 0x638 + powercap).

**Clocks** (fast)
- P effective / active median and max; E the same; requested P / E: S
- Per-thread effective clock (20); max active clock; average effective: H `threads`
- Ring/uncore clock: H `threads` (0x621)
- Bus clock; TSC: H `threads`

**CPU usage** (fast, U `/proc/stat`, `/proc/loadavg`)
- Total, user, system, IRQ, I/O wait; P-cores avg; E-cores avg; max thread; per thread (20); load 1/5 min; runnable tasks; context switches/s; interrupts/s
- CPU and I/O pressure: U `/proc/pressure`

**Voltage** (fast)
- Max / average core VID; per-core VID (14): H `threads` (0x198)

**Core clocks and ratios** (fast): per-core clock and ratio (14): H `threads`.

**C-states** (fast, only when open)
- Package C2/C3/C6/C7/C8/C9/C10 %; threads active (C0) %; cores C1/C6/C7 %: H `cstates`

**Fans and cooling** (fast)
- Fan 1 rpm, mode; Fan 2 rpm, mode: S
- ZenCool rpm, duty, mode, alarm, watts received: ZC
- ASUS thermal policy; fan boost mode; platform profile; power-profiles-daemon profile: U

**iGPU** (fast, U `/sys/class/drm`)
- Actual / requested / min / max / boost clock; hardware max/min; idle (RC6) %; busy %
- Power: H `power`
- iGPU memory: existing `mem_top` (only on the Memory page; shown here as "see Memory")

**Memory** (fast, from the existing `read_mem` plus two fields)
- Used GB / %; available; total; page cache; shared; dirty; swap used / total; zswap; swap in/out; major faults; pressure some/full; committed; OOM kills
- Type / speed / part / voltage: static, `info`

**Storage** (U block stats fast; SMART 60 s)
- Read / write MB/s; IOPS; active %: U `/sys/block/*/stat`
- Health %; spare; data written / read; power-on hours; power cycles; unsafe shutdowns; media errors; error log entries; critical warnings; time above warning/critical temperature; thermal throttle counts and times; power state: H `nvme`
- Firmware; APST latency: U

**Battery and charger** (slow, U)
- Status; level; voltage; current; power; energy remaining; full capacity; design capacity; health %; wear; time to empty/full; cycle count; charge limit; battery model
- AC online; USB-C voltage / max current / contract W / type

**Network** (fast, U `/proc/net/dev`): per interface download / upload MB/s (loopback, docker, veth, bridges skipped).

**System info** (static)
- CPU model; topology; microcode; base clock; min ratio; turbo ratio limits; turbo enabled; TjMax; TCC offset (read-only); throttle point; cpufreq driver; governor; EPP; pstate limits; HWP boost; kernel; uptime; BIOS version; product name

**Not available on this laptop**: zbmon's fixed list (per-core power, P/E power split, measured Vcore, VR current, DRAM temperature, laptop fan duty, iGPU voltage, motherboard/VRM temperatures other than the ZenCool probes) plus whatever failed to read, each with its reason.

### 3.4 Old zbmon
ZenBench never touches it. If `/run/zbmon/sensors.json` exists, Health shows: "zbmon's own root service is running and samples every second. ZenBench's Sensors page covers it." A `Copy uninstall commands` button copies the lines from zbmon's `uninstall.sh`. Its CSV logs in `~/zbmon-logs` are not imported.

---

## 4. Data model

### 4.1 Files

| Path | Status |
|---|---|
| `~/.config/zenbench/config.json` | unchanged keys and format; `interval` may also be `auto`; new stack names allowed in `tab` |
| `~/.config/zenbench/settings.json` | new; all new options (§4.4); written atomically, debounced 2 s |
| `~/.config/zenbench/results.jsonl` | still appended by `finalize()`, same record |
| `~/zenbench-results.txt` | still appended, same line |
| `~/vrlog-*.csv` | still written by the logger; new columns only appended at the end |
| `~/zenbench-graph-*.png` | unchanged |
| `~/.config/zenbench/zenbench.db` (+ `-wal`, `-shm`) | new |
| `~/zenbench-reports/` | new, reports |
| `/run/zenbench/override` | unchanged |

Output folders become settings, but the defaults above do not change.

### 4.2 Schema (`PRAGMA journal_mode=WAL; synchronous=NORMAL; auto_vacuum=INCREMENTAL; foreign_keys=ON`)

**`meta`**: `key TEXT PRIMARY KEY, value TEXT`. Rows: `schema_version=1`, `created`, `last_maintenance`.

**`setups`**: `id INTEGER PK, name TEXT UNIQUE NOT NULL, description TEXT, created REAL, archived INTEGER DEFAULT 0`.

**`sessions`**:
- Identity: `id INTEGER PK`, `kind TEXT` (`bench|log|work|lab|sweep`), `parent_id INTEGER` (lab/sweep/queue group), `name TEXT`, `label TEXT`, `notes TEXT`, `tags TEXT`, `setup_id INTEGER`.
- Time: `t_start REAL` (epoch), `t_end REAL`, `duration_s REAL`, `interval_s REAL`.
- Benchmark: `bench_key TEXT`, `bench_kind TEXT`, `bench_name TEXT`, `score REAL`, `unit TEXT`, `score_text TEXT`, `passes TEXT` (JSON), `warmup REAL`, `exit_code INTEGER`, `cancelled INTEGER`.
- Validity: `valid INTEGER` (NULL / 0 / 1 = kernel-log check, as today), `hw_errors TEXT` (JSON), `validity INTEGER` (0–100), `validity_reasons TEXT` (JSON).
- Blobs: `conditions TEXT` (JSON), `summary TEXT` (JSON), `legacy TEXT` (raw old record), `legacy_hash TEXT UNIQUE`.
- Housekeeping: `csv_path TEXT`, `starred INTEGER DEFAULT 0`, `baseline INTEGER DEFAULT 0`, `deleted INTEGER DEFAULT 0`, `samples_res TEXT` (`full|10s|none`), `app_version TEXT`.
- Indexes: `(kind, t_start)`, `(bench_name, setup_id)`.

**`samples`** (`PRIMARY KEY (session_id, t)`, `WITHOUT ROWID`; `t` = seconds since session start; all REAL unless noted):
- `w, tc, tb`
- `p_req, e_req, max_mhz, peff, pefx, pact, pacx, eeff, eefx, eact, eacx`
- `vcore, amps`
- `bst INTEGER` (0 unknown, 1 charging, 2 discharging, 3 full, 4 not charging), `bw, assist`
- `f1rpm, f1mode INTEGER` (0 full, 1 manual, 2 auto), `f2rpm, f2mode INTEGER` (0 full, 2 auto)
- `lim INTEGER` (bit i = `LIMITS[i]`), `raw64f INTEGER`
- `pl1_mmio, pl2_mmio, pl1_msr, pl2_msr, ovr TEXT`
- `mem_used, mem_avail, mem_cache, swap_used, swap_in, swap_out, psi_mem_some, psi_mem_full, psi_cpu_some, psi_io_some, majflt, commit_gb, oom INTEGER`
- `zc_t0, zc_t1, zc_t2, zc_t3, zc_rpm, zc_duty, zc_mode INTEGER` (0 AUTO, 1 QUIET, 2 MAX, 3 FIX), `zc_alarm INTEGER` (bit 0 STALL, 1 NO_RPM_SIGNAL, 2 NO_PROBE, 3 HOT, 4 disconnected)
- `extra TEXT` (JSON of pinned sensors, only if `recording.pinned_sensors` is on)

**`events`**: `id INTEGER PK, session_id INTEGER NULL, t REAL` (epoch), `t_rel REAL, kind TEXT, severity INTEGER` (0 info, 1 warning, 2 critical), `text TEXT, data TEXT`. Index `(session_id, t)`, `(t)`. Events outside sessions are stored too (rare writes) and kept 30 days.

Event kinds:
- Limits and power: `limit_on, limit_off, preset_changed, hold_reapplied, hold_paused, ac_plugged, ac_unplugged, charge_limit_changed, assist_on, assist_off`
- Fans and memory: `fan_mode_changed, mem_warning, oom_kill`
- Helper: `helper_lost, helper_back`
- ZenCool: `zc_connected, zc_lost, zc_boot, zc_alarm, zc_mode_changed, zc_cmd_failed, zc_probe_count`
- Automation and runs: `scene_applied, scene_restored, rule_on, rule_off, alert, marker, bench_start, bench_end, session_start, session_end`

Limit events are debounced (on after 2 consecutive samples, off after 5).

**`app_usage`**: `session_id INTEGER, app TEXT, cpu_s REAL, mem_peak_mb REAL, PRIMARY KEY (session_id, app)`.

**`reports`**: `id INTEGER PK, created REAL, kind TEXT` (`single|before_after|sweep`), `session_a INTEGER, session_b INTEGER, path TEXT`.

**`conditions` JSON keys:** `ac, bat_pct, charge_limit, ppd_profile, epp, governor, thermald, override, zones, hold, fan1_mode, fan2_mode, zencool {connected, fw, mode, fix, curve, send_watts, probe_names}, scene, ambient_c, start_tc, start_tb, pre_load_pct, kernel, bios, helper_version, interval_s`.

**`summary` JSON keys:**
- Power and temperature: `n, avg_w, max_w, sustained_w, energy_wh, avg_tc, max_tc, p95_tc, max_tb, secs_ge_90, time_to_thermal_s`
- Limits and clocks: `limits_pct{}, limits_s{}, clocks{peff, pact, eeff, eact, pact_max, eact_max}, p_req_med, e_req_med, vcore_max, amps_max`
- Battery, fans, memory: `assist_s, assist_max_w, fan1_max, fan2_max, mem{peak_used, min_avail, psi_max, psi_full_max, swap_in_mb, swap_peak, oom, limited}`
- ZenCool: `zc{t_max[], t_avg[], rpm_max, duty_avg, alarm_s{}}`
- Derived: `pl_start, pl_end, pl_changed, score_per_w, rise_per_w, c_per_w, tau_s, recovery_s`

### 4.3 Migration, retention, failure
- **Import:** on first start, read `results.jsonl` line by line and insert as `kind='bench'` with `legacy` = the raw line and `legacy_hash` = SHA-1 of the line. `INSERT OR IGNORE`, so re-running is safe. No samples (`samples_res='none'`). The source file is never changed. The import also runs at each start for lines not yet seen (covers a downgrade/upgrade cycle).
- **`zenbench-results.txt`:** kept as is, not parsed.
- **Old `vrlog-*.csv`:** imported only on demand (History → `Import CSV log…`), as `kind='log'`. The file stays.
- **Retention** (idle job 60 s after start, one session per idle callback):
  - Sessions older than `data.full_res_days` (30) are reduced to 10 s averages.
  - Events without a session older than 30 days are deleted.
  - Then `PRAGMA incremental_vacuum`.
  - Summaries, starred and baseline sessions are never reduced or deleted.
- **DB cannot be opened or written:** the recorder switches to an in-memory database for the run, shows one toast, and Health goes red. Legacy files are still written, so benchmark results are not lost.

### 4.4 `settings.json` keys and defaults

| Key | Default |
|---|---|
| `version` | `1` |
| `ui.theme` | `"dark"` (`dark`, `light`, `system`) |
| `ui.folds` | fold map from §1.3 |
| `ui.sidebar_visible` | `true` |
| `ui.graph_window_min` | `5` |
| `ui.graph_series` | `["w","tc","tb","vcore","p_mhz"]` |
| `ui.strip_pins` | `[]` |
| `ui.renderer` | `"default"` (`default`, `cairo`) |
| `paths.results_txt` | `"~/zenbench-results.txt"` |
| `paths.csv_dir` | `"~"` |
| `paths.png_dir` | `"~"` |
| `paths.reports_dir` | `"~/zenbench-reports"` |
| `recording.commit_s` | `30` (10–120) |
| `recording.csv_flush_s` | `5` |
| `recording.app_cpu` | `true` (cgroup CPU time per app, every 30 s, sessions only) |
| `recording.pinned_sensors` | `false` |
| `data.full_res_days` | `30` |
| `data.event_days` | `30` |
| `bench.default_scene` | `null` |
| `bench.restore_scene` | `true` |
| `bench.cooldown_enabled` | `false` |
| `bench.cooldown_c` | `50` |
| `bench.cooldown_timeout_s` | `600` |
| `bench.repeat` | `1` |
| `bench.custom` | `[]` (items: `{id, name, cmd, cwd, score_regex, unit, higher_is_better}`) |
| `validity.start_temp_c` | `55` |
| `validity.pre_load_pct` | `10` |
| `sessions.default_scene` | `null` |
| `sessions.restore_scene` | `true` |
| `sessions.last_setup` | `null` |
| `scenes` | the four from §2.2 |
| `automation.startup` | `null` |
| `automation.ac_plug` | `null` |
| `automation.ac_unplug` | `null` |
| `rules` | the two from §2.3, disabled |
| `alerts.notify_hidden` | `true` (desktop notification when the window is hidden) |
| `alerts.rules` | see below |
| `zencool.enabled` | `true` |
| `zencool.port` | `"auto"` |
| `zencool.send_watts` | `true` |
| `zencool.apply_on_connect` | `true` |
| `zencool.on_exit` | `"auto"` |
| `zencool.probe_names` | `["VRM plate","Probe 2","Probe 3","Probe 4"]` |
| `zencool.last` | `{"mode":"AUTO","fix":50,"curve":[45,60]}` |
| `sensors.folds` | Pinned, Temperatures, Throttling open |
| `sensors.pinned` | `[]` |
| `lab.cool_c` | `50` |
| `lab.idle_s` | `60` |
| `lab.load_min` | `10` |
| `lab.recovery_s` | `180` |
| `lab.cinebench` | `false` |
| `sweep.presets` | `["90_45","90_55","90_65","90_75"]` |
| `sweep.step_min` | `3` |

**Default alerts** (`{id, enabled, metric, op, value, for_s, severity}`):

| id | Enabled | Condition | For | Severity |
|---|---|---|---|---|
| `cpu_hot` | on | `cpu_temp >= 97` | 10 s | 2 |
| `thermal` | on | `limit:THERMAL` | 10 s | 1 |
| `prochot` | on | `limit:EC-PROCHOT` | 3 s | 2 |
| `vr_hot` | on | `limit:VR-HOT` | 3 s | 2 |
| `vr_tdc` | off | `limit:VR-TDC` | 30 s | 1 |
| `assist` | on | `assist_w >= 1` | 10 s | 1 |
| `fan1_stopped` | on | `fan1_rpm == 0` and `cpu_temp >= 70` | 10 s | 2 |
| `hold_failing` | on | hold paused | 0 | 1 |
| `helper_lost` | on | helper stopped | 0 | 2 |
| `mem_pressure` | on | `mem_psi_some >= 10` | 10 s | 1 |
| `zc_stall` | on | ZenCool STALL | 0 | 2 |
| `zc_no_probe` | on | ZenCool NO_PROBE | 5 s | 2 |
| `zc_hot` | on | ZenCool HOT | 0 | 2 |
| `zc_no_rpm` | on | ZenCool NO_RPM_SIGNAL | 0 | 1 |
| `zc_lost` | on | ZenCool lost after having been connected | 5 s | 1 |

Each alert has a 60 s re-arm delay. `fan1_stopped` needs fan rpm, which the `min` level still supplies every 5 s (§5).

---

## 5. Helper spec (`zenbench-helper`, still one `-I` file)

**Ready line:** `{"id":0,"ok":true,"ready":true,"pid":N,"version":2}`. If `version` is missing (old helper still installed), the GUI uses only the old commands and Health says "helper is older than the app: run install.sh".

**Loop change:** `select` timeout is `1.0` only while a fan is forced full, else `None`. Watchdog, guardian, EOF, signal and `exit_safety` behaviour are unchanged.

| Command | Arguments | Returns | Writes |
|---|---|---|---|
| `read_sample` | optional `level`: `"full"` (default) or `"min"`; anything else = full | as today; in `min`: `t, energy_uj, energy_range_uj, cpu_temp, msr_64f, limits, pl1_w, pl2_w, tau_s, power, pwm1_enable`; plus `board_temp, fan_rpm, fan1_rpm_ec, fan2_rpm, fan2_ctl, fan2_mode` when its cached copy is older than 5 s (always when fan 2 is forced, for the re-assert); `clk` and `vcore*` are `null` | fan 2 re-assert only (existing) |
| `ping` | none | `{"ok":true}`; counts as activity for the watchdog | none |
| `info` | none | `version; bios{vendor,version,date}; product; cpu{model, microcode, cores[{key,name,type,cpus}], base_mhz, min_ratio, tjmax, tcc_offset, turbo_limits, turbo_disabled, rapl_units}; mem_hw (+ mfr, part, mv); profiles; charge_limits; watchdog_s; verified_bios:"311"; sensor_groups; nvme[{name,model,fw}]` | none |
| `health` | none | `{"ok":true,"checks":[{id, ok, text}]}` for: `msr`, `acpi_call`, `ec_temp` (1–127), `ec_fan2` (`fan2_byte_ok`), `asus_hwmon`, `rapl_mmio`, `rapl_msr`, `zones_agree`, `script` (`script_check`), `override`, `battery_threshold`, `bios_verified`, `fan_auto_service` (enable symlink exists), `kmsg`, `modules_conf` | none |
| `read_sensors` | `groups`: list of 1–8 strings, each in `temps, power, limits, throttle, cstates, threads, nvme`; otherwise `{"ok":false,"error":"group not allowed"}` | `{"ok":true,"t":…, "groups":{…}}` | none |
| `dmesg_mark` / `dmesg_check` | optional `slot`: `bench` (default), `session`, `lab` | as today, one mark per slot | none |
| `charge_limit` | `value`: integer in `(60, 80, 100)` | as today | battery threshold |
| `power_profile` | `name`: `script` or a key of `PROFILES` | as today | RAPL zones, override marker (existing) |
| `fan_full`, `fan_auto`, `fan1_full`, `fan1_auto`, `fan2_full`, `fan2_auto`, `mem_top` | none | unchanged | unchanged |

**`read_sensors` groups** (all `O_RDONLY`; state is kept separately from `Clocks`, so `read_sample` deltas are not disturbed):
- `temps`: MSR 0x19C on the first thread of each core, giving `{key: [temp, flags]}`; 0x1B1 for the package.
- `power`: energy counters and ranges for package, cores, iGPU, PSys from powercap sub-zones, with MSR fallback 0x639/0x641/0x64D. The GUI turns them into watts.
- `limits`: 0x610, 0x601, 0x614, 0x65C, 0x638 decoded with the units from 0x606, plus all powercap constraints and `enabled` for both zones.
- `throttle`: 0x64F status and log bits, 0x6B0, 0x6B1.
- `cstates`: package residencies 0x60D, 0x3F8, 0x3F9, 0x3FA, 0x630, 0x631, 0x632; core 0x660, 0x3FD, 0x3FE; TSC 0x10; returned as percentages.
- `threads`: per-thread effective clock, active clock, C0 %, ratio and VID (0xE7, 0xE8, 0x10, 0x198), ring ratio 0x621, bus clock.
- `nvme`: SMART log (admin opcode 0x02, log 2) and power state (opcode 0x0A, feature 2) per controller. Results are cached in the helper for at least 30 s and returned with their `age_s`.

**Justification for the one new capability class (NVMe ioctl):** it is a read; the opcodes are constants in the helper; the controller name comes from the helper's own `/sys/class/nvme` listing (must match `^nvme\d+$`); nothing from the GUI reaches the command structure.

**Internal changes, no protocol effect:**
- One `ec_batch()` holding the ACPI lock once for all EC reads of a sample.
- Cache `cpu_list`, `asus_hwmon()`, `battery_dir()` and the Mains list at start (re-scan on a read error).
- Cache `script_check()` for 10 s.

**Unchanged invariants:**
- MSRs read-only.
- No BIOS/UEFI variables; no `tcc_offset` write.
- The only EC write is bit 0x40 of 0x37, with read-modify-write and read-back.
- `/usr/local/bin/power-profile-auto` is only executed, after `script_check()`, never edited.

**Policy file:** only the message text gains "read hardware sensors (including NVMe health)". Same action id.

---

## 6. Module and file layout

Installed under `/usr/local/lib/zenbench/`. The package is named `zb` so it cannot clash with `zenbench.py`.

| File | Responsibility |
|---|---|
| `zenbench.py` | entry point; applies `ui.renderer`; exports `App`, `Win`, `HelperClient`, `Graph`, `MemGraph`, `bench_def`, `parse_result`, `parse_cinebench`, `RESULTS`, `RESULTS_DB`, `CFG_FILE`, `NOISE_PTS`, `LIMITS` (names the tests import) |
| `zb/perf.py` | `PERF` counters, `setl()`, `FastFile`, overhead meter maths |
| `zb/core/config.py` | `load_cfg`, `save_cfg` (unchanged), `Settings` (typed defaults, debounce, atomic write) |
| `zb/core/helper_client.py` | `HelperClient` (moved), version handling |
| `zb/core/sampler.py` | the tick; level/rate choice; builds the sample dict (same keys as today plus `zc_*`, `psi_cpu`, `psi_io`); `read_mem`, `user_reads`, `pe_clocks` merged into one pass |
| `zb/core/recorder.py` | `Recorder`: start/stop sessions, row buffer, events, markers, `rows(session_id)` in legacy shape, app CPU from cgroups |
| `zb/core/store.py` | SQLite open/schema/migration/retention/queries |
| `zb/core/metrics.py` | `stats_text`, `clock_stats`, `mem_stats` (moved, same output), summary SQL, derived metrics |
| `zb/core/validity.py` | validity score and reasons, noise groups |
| `zb/core/benchdefs.py` | `bench_def`, `missing_exe`, custom workloads |
| `zb/core/parsers.py` | `parse_result`, `parse_cinebench`, custom regex parser |
| `zb/core/controllers.py` | controller table, validation, apply, snapshot/restore stack |
| `zb/core/scenes.py` | scene CRUD, triggers |
| `zb/core/rules.py` | rule engine |
| `zb/core/alerts.py` | alert engine, `Gio.Notification` |
| `zb/core/events.py` | change detection, producing events from consecutive samples |
| `zb/core/zencool.py` | `ZenCool`: discovery, serial, queue, state |
| `zb/core/sensor_catalog.py` | catalogue |
| `zb/core/sensors_user.py` | user-side readers (ported from zbmon `collector.py`: `/proc/stat`, hwmon, thermal zones, drm, battery, block, net) |
| `zb/core/sensors.py` | tier scheduler, merge of helper and user data, min/max/avg |
| `zb/core/lab.py` | Mod Lab protocol and sweep state machines |
| `zb/core/report.py` | HTML (inline SVG) and PDF (cairo) |
| `zb/core/health.py` | user-side checks |
| `zb/ui/window.py` | `Win`: assembly, compatibility attributes, cleanup |
| `zb/ui/strip.py`, `sidebar.py`, `graph.py` | status strip, sidebar groups, `Graph` / `MemGraph` |
| `zb/ui/pages/live.py, sessions.py, bench.py, history.py, lab.py, sensors.py, control.py, memory.py` | one page each |
| `zb/ui/dialogs/settings.py, health.py, scene_edit.py, rule_edit.py, shortcuts.py, paths.py` | dialogs (`paths_dialog` kept) |
| `zenbench-helper` | §5 |
| `70-zencool.rules` | udev rule |
| `install.sh` / `uninstall.sh` | also install/remove `zb/` and the udev rule; no new apt packages |
| `tests/sim.py` | extended: MSRs for the sensor groups (ported from `zbmon/tests/sim.py`), powercap sub-zones, thermal zones, coretemp, drm, block, net, fake NVMe files, tty sysfs tree, cgroup files |
| `tests/fake_zencool.py` | see Phase 3 |
| `tests/test_*.py` | per phase; all added to `run_all.sh` |

**Fixed analysis rules (so nothing is left to decide):**
- **Validity.** Start at 100 and subtract:

  | Condition | Points |
  |---|---|
  | Start temperature above threshold | 1 per °C, max 20 |
  | Background load above threshold in the 10 s before start | 15 |
  | Charger offline | 30 |
  | Battery assist at any time | 10 |
  | Battery assist for more than 10 % of the run | 20 (replaces the 10) |
  | Power limits changed during the run | 25 |
  | Zones disagree | 10 |
  | Power profile not `performance` (benchmarks only) | 10 |
  | Fan mode changed mid-run | 10 |
  | Memory-limited | 20 |
  | ZenCool alarm during the run | 10 |
  | ZenCool lost mid-run | 5 |
  | More than 5 % of samples missing | 10 |

  A kernel hardware error keeps `valid = 0` and shows INVALID as today. Labels: ≥ 85 clean, 60–84 usable, < 60 doubtful.
- **Noise.** Group = benchmark name, setup, power limits at end, fan modes, ZenCool mode. With ≥ 3 valid runs: noise = max(2 × standard deviation, 0.3 % of mean). Otherwise 100 pts for Cinebench (existing `NOISE_PTS`) and 1 % of the baseline for other kinds.
- **Derived metrics.**
  - `sustained_w` = median W over the last half.
  - Steady temperature = median CPU °C over the last 30 %.
  - `rise_per_w` = (steady − start) ÷ sustained W.
  - `c_per_w` = (steady − ambient) ÷ sustained W, only if ambient was typed.
  - `tau_s` = time to reach start + 63.2 % of the rise (stress and lab runs only).
  - `time_to_thermal_s` = first sample with THERMAL.
  - `recovery_s` = time after load end to fall below 60 °C.
- **Mod Lab protocol "ZB-Lab v1".**
  1. Pre-check: charger online, helper ready, nothing running.
  2. Cooldown: until CPU ≤ `lab.cool_c` and change ≤ 1 °C over 30 s. After 10 min it continues and flags the run.
  3. Idle baseline, 60 s.
  4. Load: `stress-ng --cpu 0` for `lab.load_min`.
  5. Recovery: 180 s recorded.
  6. Optional Cinebench 10 min.
  7. Report.
- **Sweep.** For each preset: apply by name, cooldown gate, stress for `sweep.step_min`, record.
  - Abort: on cancel, charger loss or helper loss, restore the previous override name, or `script`.
  - Best: highest score with THERMAL < 2 % of time, EC-PROCHOT 0 % and no assist.
- **Report content.** Title, date, device (DMI product), setup and description, conditions table, metrics table (A, B, Δ), overlay graph (W, CPU °C, board °C, ZenCool probes), throttle seconds by cause, validity, notes. A4, one page.

---

## 7. Phases

Every phase ends with `tests/run_all.sh` fully green, including all earlier tests.

### Phase 0: foundation and lightness (no visible change except the overhead chip)
**Scope:** package split; `Settings`; `perf` counters; all waste fixes in §0; sampler with levels and the Auto rate; helper `version`, `ping`, `info`, `level`, `slot`, `select` timeout change, internal caching; `install.sh` installs `zb/`.

**Tests added:**
- `test_unit_core.py` (no GTK): `parse_*`, `bench_def`, metrics text identical to recorded fixtures.
- `test_helper_v2.py`: `min` returns the reduced field set with ≤ 16 file operations (counted by a helper test hook); the watchdog still fires at 10 s; `ping` keeps a full fan alive; unknown `level`/`slot` are safe; bad `groups` rejected.
- `test_budget.py`: the deterministic gates of §0 in four states (hidden idle, hidden recording, visible Live, Auto rate), plus CPU % with generous limits for the sim (GUI ≤ 1.5 %, helper ≤ 1.0 % hidden at 1 s).

**Acceptance:** all 8 existing tests pass unmodified; budget test passes; the app looks and behaves as before.

### Phase 1: data, sessions, history
**Scope:** `store`, `recorder`, `events`, migration, Sessions page, History page (Runs + legacy Compare), markers, setups, result card deltas, CSV export, on-demand CSV import. Benchmarks and the logger record through `Recorder`; legacy files still written.

**Tests:**
- `test_store.py`: schema creation; import of a fixture `results.jsonl` twice gives no duplicates; a truncated last line is tolerated; retention reduces to 10 s and keeps summaries; an unwritable DB path falls back to memory and still writes `results.jsonl`.
- `test_sessions.py`: start a session; drive `sim/ac`, `sim/load`, `sim/batmode`; assert `ac_unplugged`, `limit_on`, `assist_on` events, a marker, a summary matching the samples, and ≤ 3 commits/min.
- `test_history.py`: after a fake Cinebench run the Runs list has the row, baseline Δ is right, and `cmp_grid` still has the old cells.

**Acceptance:** record a work session, add markers, browse old and new runs; old data all present.

### Phase 2: UI shell
**Scope:** status strip, foldable sidebar, Live page, Settings dialog, Health dialog (helper + user checks), shortcuts, toasts, alerts with notifications, theme setting.

**Tests:**
- `test_ui_shell.py`: screenshot at 1440×900; sidebar in default folds needs no scroll (`upper <= page_size`); strip natural width ≤ window width; folds persist across restart; hidden window gives 0 label updates and 0 draws; each shortcut triggers its action.
- `test_alerts.py`: `sim/load 0.95` raises `thermal` after 10 s, re-arms after 60 s; `sim/hang` raises `helper_lost`; notification is requested only when hidden.

**Acceptance:** fits the screen; warnings are visible with all groups collapsed.

### Phase 3: ZenCool
**Scope:** `zencool.py`, sidebar group, Control → ZenCool panel, strip item, graphs, sample columns, CSV columns, events, alerts, udev rule, Health checks, exit behaviour.

**`tests/fake_zencool.py`:** a pty-backed emulator faithful to v1.1.
- Emulated behaviour: hello on open; status every second; prefix command matching; `FIX` clamp; `CURVE` validation; watts timeout 10 s; boost at 75 W; panic at 65 °C; ramp +25/−3 per second; stall logic; single-alarm priority.
- Control files under `$ZENBENCH_ROOT/sim/`: `zc_temps`, `zc_fault` (`none|stall|notach`), `zc_reset`, `zc_unplug`, `zc_garble` (drops one byte of the next command).
- Log of received lines: `zc_rx.log`.
- Slave path exported as `ZENBENCH_ZENCOOL_PORT`.

**Tests (`test_zencool.py`):**
- Handshake by hello and by status line; a non-ZenCool pty is rejected in 4 s.
- A `W` line every tick with the same value as `w.last['w']`; none when the helper is down or `send_watts` is off.
- Mode, fixed % and curve commands acked; out-of-range curve never sent.
- Garbled command retried and confirmed.
- Reset: state re-applied after `hello`.
- Unplug gives `lost`, an alert and an event within 5 s; re-plug reconnects via the monitor without polling (0 timer wakeups counted).
- Stall, no-probe and ≥ 75 °C raise the right alerts, including HOT while `notach` is active.
- Probe count change banner.
- Samples and CSV contain the `zc_*` values.
- Exit sends `AUTO` (and nothing with `keep`).
- Discovery against the fake sysfs tty tree picks only whitelisted IDs.
- Budget test still passes with ZenCool connected.

**Acceptance:** plug in the real controller: the state line shows "connected", probes and rpm update live, the blower reacts to the mode buttons, and the `w` field in the status shows the PC's watts.

### Phase 4: controllers, scenes, rules
**Scope:** `controllers`, `scenes`, `rules`, Control page (Scenes, Automation, Rules, Laptop), sidebar SCENES group, benchmark/session scene dropdowns, extra presets + `More ▾`, charge 60.

**Tests:**
- `test_scenes.py`: "Max cooling" sends exactly `power_profile 90_75`, `fan1_full`, `fan2_auto`, `MAX` (checked in the helper request log and `zc_rx.log`); partial failure with the charger offline; restore after a benchmark returns to the earlier state; manual change during a temporary scene is not undone; startup scene applies ZenCool keys on late connect; unplug scene cannot set a non-script preset.
- `test_rules.py`: for/release timing, `min_on_s`, priority, manual-wins, metric `None` not evaluated, a `full`-only metric keeps level full.
- `test_presets.py`: each new name applies and reads back in both zones; unknown name rejected; refused off AC; the unplug fallback still runs the script; charge 60 accepted, 70 rejected.
- `test_fuzz_controllers.py`: random scene JSON never produces a helper request outside the command/value whitelist.

**Acceptance:** one click sets fans, preset and ZenCool; a rule drives ZenCool to MAX and back.

### Phase 5: Sensors page
**Scope:** helper `read_sensors`, catalogue, user-side readers, tier scheduler, page UI, pin to strip, zbmon notice in Health.

**Tests:**
- `test_sensors_helper.py`: each group against sim values (TjMax 100, PL1/PL2 decode, C-state percentages, per-thread clocks, SMART fields from a fake 512-byte log); NVMe cache enforces ≥ 30 s.
- `test_sensors_page.py`: page hidden and nothing pinned gives 0 `read_sensors`; only expanded categories are requested; search filters; min/max/avg and reset; a pinned sensor appears in the strip and is read while the page is hidden but the window visible; missing sensors land in "Not available" with a reason.
- Budget test for the Sensors-visible state.

**Acceptance:** everything zbmon showed is findable by search with a plain-language tooltip.

### Phase 6: analysis
**Scope:** validity, pre-flight strip, cooldown gate, repeat and queue, noise groups, derived metrics, History detail replay, trend chart, custom workloads, per-app CPU.

**Tests:**
- `test_validity.py`: hot start, charger off, assist, limits changed, memory-limited each give the documented deduction and reason; a kernel error still shows INVALID.
- `test_noise.py`: three fake Cinebench runs give the computed noise; fewer give the fallback.
- `test_cooldown.py`: gate waits for the sim temperature and times out as flagged.
- `test_custom.py`: a fake custom workload is parsed by its regex and stored.
- `test_queue.py`: a queue of 3 with repeat 2 gives 6 linked sessions.

**Acceptance:** each result says how trustworthy it is and what limited it.

### Phase 7: Mod Lab, reports, sweep
**Scope:** `lab.py`, `report.py`, Mod Lab page, before/after report, sweep.

**Tests:**
- `test_lab.py` (durations shortened via `ZENBENCH_STRESS_SECS` and test overrides): all steps run in order; metrics present; cancel restores state.
- `test_report.py`: HTML and PDF exist, are non-empty, and contain both run names and the metric table.
- `test_sweep.py`: only table names are sent; refused off AC; on cancel or helper EOF the previous override or `script` is back (checked in `sim/script-runs.log`).

**Acceptance:** a one-click thermal test and a one-page before/after report.

---

## 8. Risks and what is deliberately not done
- **Refactor regressions** are the largest risk. Phase 0 ships with no visible change and the old tests untouched.
- **Budgets are targets.** Python + GTK 4 has a floor. If the hidden-idle target is missed, the first levers are the Auto rate and `ui.renderer = cairo`.
- **NVMe wake-ups:** handled by tiers (§3.2).
- **ZenCool reset on connect** cannot be avoided in software with a stock Nano. It happens once per app start.
- **CH340 udev rule** gives the logged-in user access to any CH340 device, not only ZenCool.
- **Sticky limit bits** (0x64F log bits) are shown read-only as "seen since boot". They are never cleared, since that needs an MSR write. Throttle seconds stay sample-based.
- **Not done:**
  - free-form watts or any numeric power input from the GUI
  - a root-editable preset file
  - laptop fan duty control
  - any new EC register
  - ZenCool through the root helper
  - background mode after the window closes
  - automatic removal of zbmon
  - automatic changes to brltty
  - firmware flashing from ZenBench
  - support for other laptop models

---

## 9. Open questions (defaults apply if unanswered)
1. **Sample rate default.** Switch to `Auto` when `interval` was never set in `config.json`, and keep any value the user chose? Default: yes. Visible behaviour is identical; only hidden-and-idle drops to 5 s.
2. **Presets above 90/75.** Add any, for example 95/80? Default: no.
3. **Optional firmware v1.2** (§2.5). Do it later as a separate task? Default: not now; ZenBench works fully with v1.1.
4. **zbmon after Phase 5.** Default: keep it installed until you confirm the Sensors page replaces it; ZenBench only shows the reminder.

---

**Used from memory (for the main session):**
- Fan 1 is always run at full and forcing Fan 2 hurt the score, hence fan2 auto in every shipped scene.
- The laptop is now TDC-limited, hence the VR-TDC alert and metric.
- The ZenCool hardware is a Nano + DS18B20 on the VRM plate with a blower, hence the default probe name.
- There are no measuring tools, hence manual ambient entry.
- The laptop-cooling business idea is why reports are in scope.

**Worth remembering:**
- "Light mode" in the tests means low overhead, not a theme.
- The user wants plans exhaustive enough that the builder makes no design decisions.