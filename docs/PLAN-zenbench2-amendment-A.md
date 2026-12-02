# ZenBench 2 spec — Amendment A: live free-value control

Nothing was written or run; this is still read-only planning. Sections below replace or extend the same-numbered parts of the previous spec. Everything not mentioned stays as specified.

Two points need attention before the detail:

- **Firmware fact that contradicts the brief.** In `zencool.ino`, `FIX` mode returns `fixedDuty` before the watts check (`case M_FIXED: return fixedDuty`). So in FIX and software-curve mode the 75 W boost does **not** apply; only the 65 °C panic, the no-probe fail-safe and the stall fail-safe do. The software curve therefore ships its own "≥ 75 W → 100 %" boost entry.
- **Two earlier hard rules are relaxed.** "GUI never sends numbers" is relaxed for power, as requested. "Never write tcc_offset" is relaxed in this design (bounded, kernel sysfs path only, no MSR write). I recommend it, but it reverses an explicit rule, so it is open question 1.

## Changelog vs the previous spec

| Area | Change |
|---|---|
| Principle P5 | Two numeric helper commands allowed (`power_set`, `tcc_set`), bounded by constants in the helper. Everything else is still names only. |
| Helper | New: `power_set`, `tcc_set`, `tcc_restore`. `info` and `power_state` extended. Override marker format extended. Policy message text updated. |
| Controllers | `power` accepts a custom object; new `tcc`; `fan1`/`fan2` gain `policy`; `zc_mode` gains `SW`; new `zc_sw_curve`. |
| New engines | Fan policy (software full/auto switching), ZenCool software curve, ZenCool crash guardian, undo stack. |
| UI | Control page rebuilt around "Presets + Custom" per controller with applied/refused state, Undo, Back to defaults, Save current as scene, curve editor. Sidebar gains folded Custom rows. |
| Scenes / rules | Can carry custom PL values, TCC offset, fan policy, software curve; rules may set controllers inline; thresholds editable inline. |
| Settings | New keys (§4.4 additions). |
| Data | Two condition keys, one event kind, no schema change. |
| Phases | Phase 4 extended; new Phases 4B and 4C; sweep in Phase 7 can step PL1 freely. |
| Unchanged | All presets, scenes, defaults, the user's script, fan safety paths, MSRs read-only, no new EC writes. |

---

## 0. Principles (amended)

**P5 (replaces the old P5).** The helper accepts names and whitelisted values, with exactly two numeric exceptions: `power_set` and `tcc_set`. For those:
- Hard bounds are constants in the root-owned helper.
- The helper validates type, step and range, and rejects (never clamps silently).
- It writes through the same code path as presets and verifies by read-back.
- The GUI may add narrower "soft" ranges, but the helper never trusts them.

**P7 (new). Live edits are event-driven.** A change applies after a one-shot debounce timer. No new periodic timer, no extra polling.

**Budget additions**
- Live editing: 0 cost when idle; at most 5 helper writes/s while a slider moves (helper rate limit).
- Software curve: evaluated on events that already wake the app (ZenCool status line or sampler tick). At most one `FIX` line per duty change, target ≤ 12 serial command lines/min in steady state.
- ZenCool guardian process (only while mode is FIX or software curve): 0 % CPU, 0 wakeups, ≤ 10 MB.
- New deterministic gates: `fix_lines` in 60 s at constant input = 0; `power_set` requests while no control is touched and Hold is satisfied = 0.

---

## 2. Controllers (replaces §2.1–2.3 tables; ZenCool §2.4 extended)

### 2.1 Controller table

| Key | Allowed values | Applied by |
|---|---|---|
| `power` | `"script"`, a preset name, or `{"pl1": W, "pl2": W, "tau": s}` | `power_profile` (names) / `power_set` (object) |
| `hold` | `true`, `false` | GUI |
| `tcc` | integer 0–15, or `"default"` | `tcc_set` / `tcc_restore` |
| `fan1`, `fan2` | `auto`, `full`, `policy` | helper fan commands; `policy` hands the fan to the fan-policy engine |
| `charge` | `60`, `80`, `100` | `charge_limit` |
| `zc_mode` | `AUTO`, `QUIET`, `MAX`, `FIX`, `SW` | serial; `SW` = software curve (sends `FIX n`) |
| `zc_fix` | integer 0–100 | `FIX n` |
| `zc_curve` | `[start, full]`, 21 ≤ start ≤ 61, start+4 ≤ full ≤ 65 | `CURVE a b` |
| `zc_sw_curve` | id of a stored software curve | GUI |
| `zc_watts` | `true`, `false` | GUI |

`controllers.validate()` mirrors the helper bounds (read from `info`) so the UI can explain a refusal before sending, but the helper decides.

### 2.2 Power: presets plus free values

**Hard bounds (helper constants).**

| Constant | Value | Why |
|---|---|---|
| `PL1_MIN` | 5 W | Below this the machine is unusable; no safety issue. |
| `PL1_MAX` | 95 W | Highest sustained power the user has actually run on this mod; above it the 100 W charger is the limit. |
| `PL2_MAX` | 115 W | Intel's maximum turbo power for the i7-12700H. Never above the CPU's own specification. |
| `PL2 ≥ PL1` | required | Rejected otherwise. |
| Step | 0.5 W | Value × 2 must be an integer. |
| `TAUS` | 1, 2, 4, 8, 16, 28, 56, 112, 224, 448 s | All exactly representable in the RAPL time format; includes the three values already in use. |
| `BAT_PL1_MAX` / `BAT_PL2_MAX` | 25 W / 35 W | Without the charger only low limits are accepted. |

Not touched, ever: PL4, enable/lock bits, PSys limits, the PL2 time window. EC PROCHOT, VR-TDC, VR-HOT and thermal throttling keep working underneath.

**Soft range (GUI only).** Sliders go to 75 W (PL1) and 90 W (PL2), the old preset ceilings. `power.extended_range` (default off, Settings → Advanced, with a one-line warning) widens them to 95 / 115.

**Semantics.**
- Same write order, both zones, read-back and mismatch report as `apply_profile`.
- The override marker records the values and whether the charger was online.
- Hold re-applies a custom override by re-sending the target the helper itself reports.
- Any charger state change while an override is active runs the user's script and clears the override. This extends `power_logic`: today only unplug does it; a battery-side override is also dropped on plug-in.
- Named presets stay charger-only, exactly as today.
- Helper exit: unchanged (`exit_safety` hands back to the script if the charger is offline).

**User presets.** Stored in `power.user_presets` as `{id, name, pl1, pl2, tau}` and applied through `power_set`, so the bounds always hold. They appear after the built-in presets in the `More ▾` menu and in the Control list, marked "(mine)". Built-in presets cannot be edited or deleted.

**Live apply.** `power.live` (default on): a change is sent 400 ms after the last movement. With live off, an `Apply` button sends it. Moving PL1 above PL2 pushes PL2 up with it; moving PL2 below PL1 pulls PL1 down.

### 2.3 Throttle point (TCC offset)

**Decision: add it, bounded, sysfs only.**
- Offset 0–15 °C, integer. With TjMax 100 that is a throttle point of 100 … 85 °C. The UI shows and edits the throttle temperature; the offset is derived.
- Written only to the kernel file `/sys/bus/pci/devices/*/tcc_offset_degree_celsius` (found once at helper start; exactly one match required). No MSR write. If the file is missing or the BIOS has locked it, the control is shown read-only with the reason.
- **Bound rationale:** 0 is Intel's own design point (TjMax); 15 is enough to trade performance for a cooler chassis. Values hotter than TjMax do not exist.
- **Default owner stays the user's script** (it sets offset 2). The first override records the value found (`prev`).
- **Restore paths:**
  - `tcc_restore` writes `prev` back.
  - Running the script (button, unplug fallback, exit on battery) clears the marker. If the value afterwards is not `prev`, the helper writes `prev` itself, so restore works whether or not the script sets it.
- Hold covers it: if the timer-driven script resets the value while Hold is on, the GUI re-sends it (same 5 s pacing and 3-failure pause as power).
- It persists for this boot after ZenBench closes, like a power override. `uninstall.sh` runs the script if either marker exists.

### 2.4 Laptop fans: software policy (full/auto only)

There is no verified duty register, so speed curves for the laptop fans are not possible. What is offered is automatic switching between the two verified states.

**Policy per fan** (`fans.policy.fan1`, `fans.policy.fan2`):

```
{ "on":  [ {metric, op, value} ],   # 1–3 conditions, ANY turns the fan to full
  "on_for_s": 5,
  "off": [ {metric, op, value} ],   # ALL must hold to go back to auto
  "off_for_s": 30,
  "min_on_s": 30, "min_off_s": 10 }
```

- Metrics are the rule metrics (§2.6). The editor creates the `off` list automatically as the `on` thresholds minus a hysteresis (default 8 °C / 10 W), editable.
- Shipped defaults (inactive until a fan is set to `policy`):
  - Fan 1: on at `cpu_temp >= 80` or `pkg_w >= 45`; off at `cpu_temp <= 70` and `pkg_w <= 30`.
  - Fan 2: on at `cpu_temp >= 92`; off at `cpu_temp <= 80`.
- Engine: `zb/core/fanpolicy.py`, evaluated once per tick, sends `fanN_full` / `fanN_auto` only on a state change.
- **Precedence:** pressing `Full` or `Auto` sets that mode and takes the fan out of policy. The legacy benchmark "Fan full" checkbox suspends policy for the run; afterwards the policy re-asserts on the next tick. Scenes and rules may set `policy`.
- Safety is unchanged: watchdog, guardian, EOF and exit all return both fans to auto. A policy needs ticks under 10 s apart, which every rate satisfies.
- Missing metric (helper down): the fan is left as it is; the helper's own paths return it to auto if the helper dies.

**Future work, not part of the build: "EC exploration".** A manual, read-only investigation the user would run by hand to look for a duty register. No register is assumed here.
- Dump EC RAM via the existing read method at idle, at full and at several loads.
- Diff the dumps against RPM.
- Separately check whether the kernel exposes `fan_boost_mode`, `throttle_thermal_policy` or `pwm1` auto-points for this model.
- Only a register verified by read-back on this BIOS could later become a whitelisted helper command.

### 2.5 ZenCool: live controls and software curve (extends §2.4)

**Direct live controls.**
- Fixed % slider: applies 150 ms after the last movement, only if the value changed.
- Firmware curve start/full spins: apply 400 ms after the last change, validated first (start 21–61, full start+4 … 65).

**Software curve mode (`zc_mode = "SW"`).** ZenBench computes a duty and sends `FIX n`.

Curve object (`zencool.sw_curves[]`):

```
{ "id", "name",
  "input": "zc_t_max" | "zc_t0".."zc_t3" | "cpu_temp" | "board_temp" | "pkg_w",
  "points": [[x, duty], …],          # 2–8 points, x strictly increasing, duty 0–100 non-decreasing
  "boosts": [ {metric, op, value, duty} ],   # 0–4; output = max(curve, active boosts)
  "hyst": 2.0,        # input units; duty rises at once, falls only after x drops by hyst
  "smooth_s": 3,      # moving average on the input; 0 = off
  "step": 5,          # duty rounded to this
  "min_run": 30 }     # a computed duty of 1…min_run−1 becomes 0 (below half) or min_run
```

- Interpolation is linear; below the first point the first duty applies, above the last the last.
- Hysteresis uses an effective input: `x_eff = max(x, min(x_eff, x + hyst))`; duty = curve(`x_eff`).
- **Sending:** only when the rounded duty differs from the last value sent. Decreases are spaced at least 2 s apart; increases go at once. The firmware adds its own ramp (+25 / −3 % per second).
- **When it runs:**
  - Probe inputs: evaluated on each ZenCool status line (already a wakeup).
  - CPU, board and watt inputs: evaluated on the sampler tick. While such a curve is active the sampler stays at 2 s or faster, and the panel says so.
- **Input lost** for 3 evaluations: send `AUTO`, show "input lost → firmware AUTO", log an event, and resume automatically when the input returns.
- **`min_run`:** below 30 the editor warns "stall detection is inactive below 30 %"; below 25 it adds "the blower may not start".
- **Shipped curve "VRM default":** input `zc_t_max`; points (35, 0), (40, 30), (50, 60), (58, 100); boosts `pkg_w >= 75 → 100` and `limit:VR-TDC → 100`.
- Watts are still sent (harmless in FIX; needed the moment the mode returns to AUTO).

**Crash safety: allowed on firmware v1.1, with a guardian.** Firmware v1.2 with a heartbeat is recommended but not required.
- While the mode is FIX or SW, ZenBench runs `zc-guardian.py` (started with `python3 -I`, the serial descriptor passed in, a pipe on stdin).
- It blocks on the pipe. When ZenBench dies for any reason, including SIGKILL, it writes `AUTO\n` and exits.
- Leaving FIX/SW disarms it (one byte on the pipe) so nothing is written.
- Clean exit from SW always sends `AUTO` (or `MAX` if `zencool.on_exit = "max"`); `keep` does not apply to SW.
- Remaining gap: a hard freeze of the whole laptop. Then only the firmware's 65 °C panic acts. The ZenCool panel states this in one line while SW or FIX is active on v1.1. With v1.2 (detected from `hello`), ZenBench enables the firmware heartbeat instead and still runs the guardian.

### 2.6 Scenes and rules (schema amended)

**Scene `set` may now contain:**
- `power` as a name or `{pl1, pl2, tau}`
- `tcc` (0–15 or `"default"`)
- `fan1` / `fan2` = `policy`
- `zc_mode` = `SW` with `zc_sw_curve`

Apply order: `power`, `tcc`, `hold`, `fan1`, `fan2`, `charge`, `zc_curve`, `zc_sw_curve`, `zc_mode` (+ `zc_fix`), `zc_watts`.

**Save current as scene** captures the live value of every controller (custom PL values as an object, the active curve by id) into a new scene and opens the editor.

**Rules:** `scene_id` may be replaced by an inline `set` object (same keys as a scene). The rule metric list gains `tcc_offset`. Thresholds, `for_s` and `release_s` are editable inline in the list and take effect on the next tick.

**Undo and defaults.**
- Every applied change is pushed as `{controller, before, after, source}` onto an undo stack (last 20, memory only). `Undo last change` re-applies `before` through the normal path. Changes made by rules, policy or Hold are not pushed.
- `Back to defaults` per panel:
  - power: script (also restores the throttle point)
  - fans: both auto, policy off
  - charge: untouched
  - ZenCool: `AUTO`, `CURVE 45 60`, watts on
- `All defaults` in the page header does all three.
- Every applied or refused change logs a `control_changed` event (`controller, from, to, source, ok, error`). Slider drags log once, when the debounced value is applied.

---

## 5. Helper (additions)

| Command | Arguments | Validation | Effect | Returns |
|---|---|---|---|---|
| `power_set` | `pl1`, `pl2` (numbers, W), `tau` (integer, s) | see below | writes both zones in the existing order, read-back, writes marker | same shape as `power_profile`: `ok, errors, mismatch, zones, error, power` |
| `tcc_set` | `offset` (integer) | see below | writes the sysfs file, read-back, writes marker | `{ok, offset, prev, error, power}` |
| `tcc_restore` | none | marker must exist (otherwise `ok` with no action) | writes `prev`, read-back, removes marker | `{ok, offset, error, power}` |

**`power_set` validation, in order; the first failure returns `{"ok": false, "error": …}` and writes nothing:**
1. `pl1`, `pl2` are `int` or `float`, not `bool`, finite. `tau` has type `int` exactly and is in `TAUS`.
2. `pl1 * 2` and `pl2 * 2` are whole numbers.
3. `PL1_MIN ≤ pl1 ≤ PL1_MAX`, `pl1 ≤ pl2 ≤ PL2_MAX`.
4. If `ac_online()` is not `True`: `pl1 ≤ BAT_PL1_MAX` and `pl2 ≤ BAT_PL2_MAX`, else "refused: charger is offline (max 25 / 35 W on battery)".
5. Rate limit: at least 200 ms since the last accepted `power_set`, else `{"ok": false, "error": "busy"}`. The GUI retries once after 250 ms.

**Marker `/run/zenbench/override`.**
- Presets: unchanged format plus `"ac": true`.
- Custom: `{"name": "custom", "pl1", "pl2", "tau", "since", "ac"}`.
- `read_override()` accepts `custom` only if the stored values pass checks 1–3; a tampered marker is ignored.
- In `power_state`, a custom override has `name: "custom"`, `label: "<pl2> / <pl1>"`, `target`, `match`, `ac`.

**`tcc_set` validation.** `offset` has type `int` exactly (rejects `True`, `2.0`, strings), 0 ≤ offset ≤ 15, and the sysfs file is present. A kernel refusal (locked) returns "TCC offset is locked by the BIOS". The marker `/run/zenbench/tcc` holds `{"offset", "prev", "since"}`; `prev` is captured only when no marker exists.

**Other helper changes.**
- `run_script()`: after the script, clear both markers. If a TCC marker existed and the file does not read `prev`, write `prev`.
- `power_state()` gains `tcc: {available, offset, tjmax, locked, override: {offset, prev, since, match} | null}`. This is one extra small file read per sample; it is in the `min` level because Hold needs it.
- `info` gains `power_bounds {pl1_min, pl1_max, pl2_max, step, bat_pl1_max, bat_pl2_max}`, `taus`, `tcc_bounds [0, 15]`, `tcc_available`.
- Docstring "Writes ONLY" list gains the two items.
- Policy message adds: "set custom power limits within fixed bounds and the CPU throttle temperature offset (0–15 °C)". Same action id.

GUI side: `power_logic()` drops an override to the script when `override.ac` differs from the current charger state. `set_profile()` gains a sibling `set_power_custom(pl1, pl2, tau, why)` sharing `pw_busy`, messages and Hold counters.

---

## 1. UI map (amended parts)

### 1.3 Sidebar additions
All new rows are inside folds that are collapsed by default, so the default layout still fits 775 px.

- **POWER LIMITS**, fold "Custom ▸" (key `power_custom`):
  - PL1 spin (0.5 W steps), PL2 spin, tau dropdown
  - `Live` toggle, `Apply` (visible when live is off), `Save as preset…`
  - State chip: `applied ✓ 14:02:11`, `applying…` or `refused: <reason>`
  - Line "now: MMIO 75/90 · MSR 75/90 — requested 70/85"
- **POWER LIMITS**, fold "Throttle point ▸" (key `tcc`): "Throttle at [98] °C" spin (85–100), `Default` button, state chip. Shown as text only when unavailable or locked.
- **FANS:** each row gets a third button `Policy` beside `Full speed` / `Auto` (the existing two are unchanged; `fan_btns[tag]` stays a 2-tuple, the new button is in `fan_policy_btns[tag]`). A small line shows the policy state, e.g. "policy: full since 14:01 (CPU 84 °C)".
- **ZENCOOL:** mode buttons become `Auto / Quiet / Max / Fixed / Curve`. In Curve mode the line shows "curve VRM default: 41.5 °C → 35 %".
- Under the helper bar: `Undo` button (insensitive when the stack is empty) with a tooltip naming the change it would revert.

### 1.10 Control page (replaces the previous §1.10)

Header row: `Save current as scene…`, `Undo last change`, `All defaults`, and a one-line log of the last change.

Panels, each with the same structure: **Presets** row, **Custom** row, state chip, `Back to defaults`.

1. **Scenes**: as before, plus `Save current as scene…`.
2. **Automation**: as before.
3. **Rules**: as before, with threshold, for and release as inline spins. Action is either a scene or "Set…" (inline controller values).
4. **Power**
   - Presets: list of built-in presets (name, PL2 / PL1 / tau, `Apply`) and user presets (`Apply`, `Rename`, `Delete`).
   - Custom: PL1 slider + spin, PL2 slider + spin, tau dropdown, `Live` toggle, `Apply`, `Save as preset…`.
   - Read-out table: requested vs MMIO vs MSR for PL1, PL2, tau, with a mismatch mark.
   - Hold checkbox (same state as the sidebar).
   - Note line with the active range: "Range 5–75 / 90 W. Extended range is off (Settings → Advanced)."
5. **Throttle point**: slider + spin 85–100 °C; "script default: 98 °C (offset 2)"; `Default`; state chip; current distance to the throttle point.
6. **Laptop fans**: per fan, mode buttons `Auto / Full / Policy`. Policy editor in place:
   - "Full when" rows (metric, operator, value, add/remove, max 3) and "for N s"
   - "Auto when" rows and "for N s"
   - minimum on/off seconds
   - A small state diagram line shows the current state and the next switching condition.
   - Fixed text: "Speed control is not available on this laptop: only full and auto are verified."
7. **Charge limit**: 60 / 80 / 100.
8. **ZenCool**
   - Connection block as before.
   - Mode buttons: `Auto / Quiet / Max / Fixed / Curve`.
   - Fixed: live slider 0–100 with the under-25 and under-30 warnings.
   - Firmware curve: start and full spins, live.
   - Software curve:
     - curve dropdown with `New`, `Duplicate`, `Rename`, `Delete`; input dropdown
     - **curve editor** (`Gtk.DrawingArea`, 420×220): drag a point; double-click adds; right-click or Delete removes; x is clamped between neighbours and duty is kept non-decreasing. A vertical marker shows the current input and resulting duty; a dashed line marks the firmware's 65 °C panic for probe inputs.
     - beside it, a table of points with x and duty spins for keyboard entry
     - hysteresis, smoothing, step and min-run spins
     - boost rows (metric, operator, value, duty)
   - Dragging or editing applies immediately. The editor redraws only on edit events and when the marker moves (at most once per second, only while visible).
   - Safety line while Fixed or Curve is active on v1.1: "If the laptop freezes, the blower keeps its last speed until the probe reaches 65 °C."

Alerts thresholds are editable in Settings → Alerts as before and also inline from the alert popover (`Edit threshold`).

---

## 4. Data and settings (additions)

**Settings keys.**

| Key | Default |
|---|---|
| `power.live` | `true` |
| `power.debounce_ms` | `400` |
| `power.extended_range` | `false` |
| `power.user_presets` | `[]` |
| `power.custom_last` | `{"pl1": 75, "pl2": 90, "tau": 448}` |
| `tcc.debounce_ms` | `400` |
| `fans.policy.fan1` | on `cpu_temp >= 80` or `pkg_w >= 45`, `on_for_s` 5; off `cpu_temp <= 70` and `pkg_w <= 30`, `off_for_s` 30; `min_on_s` 30; `min_off_s` 10 |
| `fans.policy.fan2` | on `cpu_temp >= 92`, `on_for_s` 5; off `cpu_temp <= 80`, `off_for_s` 30; `min_on_s` 30; `min_off_s` 10 |
| `fans.mode` | `{"fan1": "auto", "fan2": "auto"}` (remembered for display only; never applied at start unless a startup scene says so) |
| `zencool.fix_debounce_ms` | `150` |
| `zencool.sw_curves` | `[VRM default]` (§2.5) |
| `zencool.sw_active` | `"vrm_default"` |
| `zencool.guardian` | `true` |

**Session `conditions`** gain `tcc_offset` and `power_custom` (object or null). **Validity** gains: throttle point changed during the run, −10. **Event kind** added: `control_changed`. `samples.ovr` holds `custom` for free values; the actual watts are already in the `pl*` columns. No schema change.

**Files:** `/run/zenbench/tcc` (new marker, tmpfs); `zc-guardian.py` installed next to the helper (runs as the user).

**Modules added:** `zb/core/fanpolicy.py`, `zb/core/swcurve.py` (pure maths, no GTK), `zb/core/undo.py`, `zb/ui/widgets/curve_editor.py`, `zb/ui/widgets/live_value.py` (spin/slider + debounce + state chip, used by every Custom row).

---

## 7. Phases (amended)

**Phase 4** keeps its scope and adds: the Presets + Custom panel framework, the state chip, undo stack, Back to defaults, Save current as scene, the `control_changed` event, inline rule thresholds, and the fan policy.

New tests:
- `test_fanpolicy.py`:
  - on after `on_for_s`, off after `off_for_s`, `min_on_s` and `min_off_s` respected, with sim load steps
  - no command when the state does not change
  - manual `Full` / `Auto` leaves policy
  - the legacy benchmark "Fan full" suspends it and it resumes after
  - closing the app leaves both fans on auto
  - the helper watchdog still fires if ticks stop
- `test_undo.py`: undo restores fan, preset and ZenCool mode; rule and Hold changes are not on the stack; All defaults issues exactly `power_profile script`, both fan autos, `AUTO`, `CURVE 45 60`.

**Phase 4B: free power values and throttle point.**

Scope: `power_set`, `tcc_set`, `tcc_restore`, marker changes, `power_logic` change, Power and Throttle panels, sidebar folds, user presets, scene/rule support, sim additions (TCC file at `…/0000:00:04.0/tcc_offset_degree_celsius` = 2, control file `sim/tcc_locked`).

Tests:
- `test_power_set_fuzz.py`: at least 5,000 requests mixing valid values with wrong types (bool, string, null, list, object), NaN, infinities, negatives, 0.25 steps, out-of-range values, `pl2 < pl1`, tau outside the list, and missing keys. After every request the zone files are either unchanged or exactly the request and inside the bounds; the helper never dies; the rate limit answers `busy`.
- `test_power_custom.py`:
  - both zones written and read back; marker content
  - Hold re-applies after the sim script overwrites the zones
  - unplug runs the script
  - battery: 25 / 35 accepted, 26 / 35 refused
  - battery override then plug-in runs the script
  - tampered marker ignored
  - preset buttons and their tests behave exactly as before
  - live debounce sends one request per settled value
  - user preset saved, applied, deleted
  - extended range off keeps the sliders at 75 / 90 while the helper still enforces 95 / 115
- `test_tcc.py`:
  - fuzz of `offset` (bool, float, string, −1, 16, 63)
  - set and read-back; `prev` captured once; `tcc_restore`
  - script run clears the marker and restores `prev` when the script does not
  - locked file and missing file reported and shown read-only
  - Hold re-applies
  - an MSR write is never attempted (the sim MSR files are opened read-only and their modification time is checked)

Acceptance: move the PL1 slider and watch package power follow within a second; the chip shows applied or the refusal reason; Script returns everything to the user's defaults.

**Phase 4C: ZenCool live controls and software curve.**

Scope: live FIX slider and curve spins, `swcurve`, curve editor, boosts, guardian, v1.2 detection, scene/rule support.

Tests:
- `test_swcurve_unit.py` (no GTK): interpolation, clamping at the ends, hysteresis sequence up and down, smoothing, rounding, `min_run` mapping, boosts, validation of 1 or 9 points and of non-increasing x.
- `test_zencool_curve.py` with the fake device:
  - ramp `sim/zc_temps` up and down and compare the `FIX` lines in `zc_rx.log` with the expected sequence
  - constant input for 60 s gives zero `FIX` lines
  - editing a point changes the duty within one status line
  - CPU-input curve keeps sampling at 2 s or faster while hidden
  - input lost gives `AUTO` and recovers
  - `pkg_w >= 75` boost gives `FIX 100`
  - fixed slider sends one line per settled value
  - invalid firmware curve values are never sent
- `test_zc_guardian.py`:
  - `kill -9` of the GUI in Curve mode puts `AUTO` in `zc_rx.log` within 2 s
  - leaving Curve mode first means a later kill writes nothing
  - clean exit sends `AUTO` once
  - the guardian uses no CPU over 30 s

Acceptance: drag a curve point and hear the blower follow; kill ZenBench and the blower returns to the firmware curve.

**Phase 7 (sweep):** besides the preset checklist, "PL1 from [45] to [75] step [5] at PL2 [90]" using `power_set`. Same abort and restore rules.

Order: 0, 1, 2, 3, 4, 4B, 4C, 5, 6, 7.

---

## 8. Risks (additions)

- **Higher power than before is now reachable** (95 / 115 W with extended range on). The CPU, EC and VRM protections remain, but sustained draw above the charger drains the battery, and the VRM runs hotter. The extended range is off by default and the bounds cannot be raised from the GUI.
- **Throttle point at 100 °C** is within Intel's limit but 2 °C hotter than the user's own default. It is an explicit choice each boot and returns to the script's value on any script run.
- **Script timer vs overrides:** the user's timer may reset limits and the throttle point. Hold handles it, as today, with the same 3-failure pause.
- **Fan policy toggling** is bounded by the minimum on/off times; full/auto remains the only actuation.
- **Software curve on firmware v1.1:** the gap is a whole-laptop freeze (§2.5).
- **Serial reliability:** software curve sends more commands than before; ack and retry (already specified) cover dropped bytes.
- **Not done:**
  - invented EC registers
  - MSR writes
  - PL4 or lock-bit changes
  - clamping bad values silently
  - raising bounds from settings
  - laptop fan duty control

---

## 9. Open questions (defaults apply if unanswered)

1. **Throttle-point control reverses the earlier "never write tcc_offset" rule.** Confirm it should be built as specified (0–15 °C, sysfs only). Default: yes. If no, the panel stays read-only and `tcc_set` / `tcc_restore` are dropped.
2. **Hard power bounds 95 W (PL1) / 115 W (PL2).** Lower them to 90 / 95? Default: keep 95 / 115, with the extended range off.
3. **Custom limits on battery up to 25 / 35 W.** Allow, or keep all overrides charger-only like the presets? Default: allow.