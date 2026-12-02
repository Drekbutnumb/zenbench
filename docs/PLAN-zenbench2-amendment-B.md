# ZenBench 2 spec — Amendment B: AI (zenbrain merged into ZenBench)

Read-only planning: nothing was written, installed or run, so CPU/RAM figures are design targets. Sections 0–9 amend the same-numbered parts of the base spec and Amendment A; sections 10–15 are new. The user's answers and both corrections from the coordinator are folded in.

Read in full:
- `/mnt/user-data/attachments/ef67cedd-d6ea-5f67-8e85-b3d9de6ba020/f1338cdf-zenbrain`
- `/mnt/user-data/attachments/ef67cedd-d6ea-5f67-8e85-b3d9de6ba020/2aeb7bad-zenbrain.service`
- `/mnt/user-data/attachments/ef67cedd-d6ea-5f67-8e85-b3d9de6ba020/b2d4c351-zencool.ino`
- `/home/claude/zenbench/docs/PLAN-zenbench2.md`
- `/home/claude/zenbench/docs/PLAN-zenbench2-amendment-A.md`
- `/home/claude/zenbench/zenbench-helper`, `/home/claude/zenbench/zenbench.py`, the install/uninstall/fan-auto files and `/home/claude/zenbench/tests/`

Not available to me: the real `/usr/local/bin/power-profile-auto` and `pl-tuner.service`. I assumed the script behaves like the fake in `tests/sim.py` (AC 75/90/448, battery 15/25/56) and resets the TCC offset to 2.

## Points needing attention before the detail

**What the user decided**
- All ten intelligence upgrades are in the build (map in §7).
- The AI never sets limits below the user's script (75 / 90 / 448 on AC). That is a floor, not a cap.
- Default AI behaviour is learn, classify, recommend. It changes nothing. One click applies a recommendation or saves it as a scene.
- Automatic switching is an opt-in toggle, off by default, with strict anti-flapping (§15).
- Whenever the AI is not confident, the user's script with normal fans is what runs.
- Learning sessions run only when the user starts one. Passive learning changes nothing.
- ZenCool: the blower is 100 % in heavy work, by a fixed rule, never learned.
- Laptop fans: a fan setup is recommended only after real A/B evidence, per job class.

**Design decisions**
1. **The brain runs inside the root helper.** An optional background host (same binary under systemd) only observes unless auto-switching is on. One master at a time, by kernel file locks.
2. **What the AI produces is a profile per job class**: a static triple (PL1, PL2, tau) plus a fan setup (and EPP if enabled). The CPU's own hardware enforces it. The AI never servoes limits second by second; zenbrain's 5 Hz loop with PL1 = PL2 is dropped.
3. **"Never below the script" holds by construction**, not by tuning: only profiles that are at least the script on every axis can be applied, and every fallback is the script itself (§13.3).
4. **Predict, don't probe.** The helper keeps a ledger of what the machine has actually run cleanly. No profile may exceed it. Only a user-started session may step above it, 5 W at a time.
5. **Split by trust.** Observation, the ledger and the switching gate are root-side. Profile synthesis, evidence and A/B statistics are user-side and read the session database.

**Earlier rules this amendment reverses**
- "Helper is one `-I` file": a second root-owned file `zb_brain.py` is loaded lazily when AI is first turned on.
- "Not done: background mode": the GUI still quits on close; an optional root service keeps observing (open question 1).
- "Helper has 0 wakeups between requests": true in Manual; with AI on it self-clocks only when the GUI is not polling fast enough.
- A new write capability, EPP (open question 2).
- Amendment A's `zc-guardian.py` grows into `zc-keeper.py` (§2.5b).

**Corrections to the brief's findings**
- Finding 3 is worse than stated: at idle zenbrain parks PL1 = PL2 = 115 W, so every heavy load starts uncapped.
- The planned `fan2_byte_ok` tightening must be asymmetric (strict to set full, permissive to clear), or a fan could get stuck at full.
- More zenbrain bugs: §A.1 rows 6–24.

**One consequence to be aware of.** Installing this disables `zenbrain.service`. From then on nothing adjusts limits automatically; the user's script is in charge until auto-switching is turned on.

## Changelog vs base spec + Amendment A

| Area | Change |
|---|---|
| Principles | New P8–P12; AI budget rows and gates |
| Modes | `Manual`, `AI recommends`, `AI auto`; baseline; ownership; hand-over (§10) |
| Helper | Brain host, gate, ledger, hand-back, background host, lock handover; `brain_*`, `epp_*` commands; `read_sample` gains `ai` and `zc`; marker name `ai` |
| ZenCool | Heavy-work rule (all modes), filtered watts, keeper replaces guardian |
| Controllers | New `epp`; controllers gain an owner |
| New code | `zb_brain.py` (root), `zb/core/ai/*`, `zb-load.py`, `zc-keeper.py` |
| UI | AI page, control chip, lock lines, EPP panel, Settings → AI |
| Data | Schema v2: 8 sample columns, table `ai_profiles`, session and event kinds |
| Install | zenbrain retired and migrated; `zenbench-ai.service` + `.path` |
| Phases | New 4D, 4E, 8A, 8B |
| Unchanged | Script/service/timer never modified; fan safety paths; MSRs read-only; no new EC registers; Amendment A bounds |

---

## A. Findings

### A.1 zenbrain bugs (line numbers in `f1338cdf-zenbrain`)

| # | Lines | Bug | Resolved by |
|---|---|---|---|
| 1 | 106–111, 394–395, 434, 480 | On battery, pause or exit it writes the AC constants 75/90/448. `learn` keeps its all-core load running on battery at those limits. | Every fallback runs the user's script; no limit constants in the brain |
| 2 | 77, 138–141, 431–434 | `found` is captured at start. After its own crash while boosted, the restart records "full" and later restores full, with no watchdog. A failed fan 2 read at start means it is never restored. EPP is taken from cpu0 and goes stale. | AI only ever releases fans to auto; EPP restore value tracked live |
| 3 | 98–104, 222, 324 | PL1 = PL2 = cap; PL2 is 75 for the first second, then 115/115 at idle. | Separate PL1/PL2/tau, floor, ledger |
| 4 | 120–130 | No lock around `/proc/acpi/call`; fan 2 write not read back. | All EC access through the helper's lock |
| 5 | 65–66, 75, 90–92, 408–412 | `StopIteration` if the zone is missing; `int(None)`; wrap uses `emax`; status file not atomic. | MSR 0x1B1 with fallbacks; wrap `range + 1`; atomic status |
| 6 | 424–432 | `continue` on battery or pause skips the idle counter: a boosted setup (fans full, EPP performance) is never released until AC returns plus 30 s idle. | Unplug hand-back releases within one tick |
| 7 | 281–287 | EC and VR-HOT learning store `max(P, cap)`, normally the cap, not the power drawn. It converges by −8 W per real EC throttle. | Pre-event window (§12.7) |
| 8 | 246, 287 | Floor 75 W clamps the learned EC cap: a trip below 75 W repeats every 30 s. | AI never below the script; it explains and alerts instead (§12.7) |
| 9 | 198, 254, 498 | Net trained with the slope feature fixed at 0, run with a non-zero slope through untrained random weights. | Net dropped |
| 10 | 226, 295 | `clean_since = 0` against a monotonic clock: +0.1 °C target on the first hot tick after every restart. | Margin from measured error |
| 11 | 385, 399 | Fan setup used as model key is never re-read. | Actual fan state and RPM read as inputs |
| 12 | 413 vs 445–480 | `learn` and `run` not exclusive; the daemon's 60 s save overwrites `learn` results. | One master lock |
| 13 | 271, 299, 393 | Fixed DT assumed. | Measured dt |
| 14 | 27 | Hold point 98 °C hard-coded. | Trip read live |
| 15 | 40 | VR-TDC (bit 7) and IccMax (bit 8) never read. | §12.5 |
| 16 | 227–234 | `max` and `pause` forgotten on restart. | Config in `/etc/zenbench/ai.json` |
| 17 | 336–337 | Best setup = highest mean with n ≥ 2, no noise test; rounds back to back. | Blocked A/B with noise tests (§13.6) |
| 18 | 132–134 | EPP write not verified. | Read-back |
| 19 | service 12–14 | A start-up crash restarts every 5 s forever and runs the user's script each time; a watchdog kill leaves fans as they were. | Start limit; hand-back sets fans auto |
| 20 | 389, 405 | Log never rotated. | No root logs |
| 21 | 278–282 | Shared debounce drops a VR-HOT right after a thermal event. | Separate edges |
| 22 | 458 | `--cmd` runs a shell string as root. | Loads run as the user |
| 23 | 75, 89–95 | Stale energy baseline across pause, battery, suspend. | Gap detection |
| 24 | 368–373 | Control file read then removed. | No control file |

### A.2 Contradictions and their resolution

| Contradiction | Resolution |
|---|---|
| Both write RAPL limits; zenbrain's cache hides external writes | One owner per controller. While an AI profile is active the helper compares both zones with it every tick and re-asserts. GUI `power_logic` does nothing while the marker is `ai`. |
| Both drive fans | Helper tracks `full_user[n]` and `full_ai[n]`; existing watchdog, guardian, EOF and exit paths cover both. |
| Two root loops | One sampler in the helper (§11.3). |
| Script button vs zenbrain overwrite | In `AI auto` the Script button means "leave auto, script in charge". |
| `ExecStopPost` script run resets the TCC offset | Hand-back re-applies a user TCC override after the script, except on charger change. |
| `Conflicts=pl-tuner.service` | Background unit keeps `Conflicts=zenbrain.service pl-tuner.service`; session mode refuses `AI auto` while either runs. Neither is modified. |
| Hard-coded 75/90/448 and 98 °C | Read from the zones after the script runs; trip read live. |
| P_MAX 115 as PL1 | Amendment A bounds: PL1 ≤ 95, PL2 ≤ 115. Defaults 95 / 100. |
| Root CSV logs | Recorder samples and events. |
| `learn --cmd` | Sessions use ZenBench's benchmark, cooldown, validity and noise machinery. |
| Validity "limits changed" −25 | Not applied to runs under an AI profile; noise group gains the profile id. |
| Package temperature only | Package, board and VRM plate models; TDC, VR-HOT, EC and charger learning (§12). |

---

## 0. Principles and budgets (additions)

**P8. One master.** Every controller has exactly one owner. No engine writes a controller it does not own.

**P9. The brain proposes, the gate disposes.** `zb_brain.py` is pure computation. Everything passes the helper's gate (§14).

**P10. Predict, don't probe.** Margins come from measured prediction error. Power above the proven ledger is reachable only in a session the user started.

**P11. Never below the script.** No AI action sets a limit below what the user's script sets.

**P12. Quiet by default.** With AI on, nothing changes unless the user clicks, or has turned auto-switching on. Auto-switching never acts at idle.

**Budgets (added rows, % of one core)**

| State | Helper extra | GUI extra |
|---|---|---|
| Manual | 0 (module not loaded) | 0 |
| AI on, idle, hidden | ≤ 0.02 % (one step per 5 s) | ≤ 0.01 % |
| AI on, under load, hidden | ≤ 0.06 % (1 Hz, ≤ 16 file ops + `/proc/stat`) | ≤ 0.01 % |
| AI page visible | as above | ≤ 1.5 % |
| Background host | active ≤ 0.08 %; dormant ≤ 0.005 % | n/a |
| ZenCool keeper | n/a | 0 while ZenBench runs; ≤ 0.01 % and ≤ 10 MB when keeping |

- Brain step target ≤ 0.3 ms in CPython. No numpy. Brain RAM ≤ 1.5 MB.
- Limit writes: 0 in `AI recommends`. In `AI auto`: one write-set per profile change, plus re-asserts.
- Disk: `state.json` ≤ 1 write per 300 s; journal ≤ 1 line per 10 s; `/run/zenbench/brain.json` (tmpfs) every 5 s.

**New deterministic gates**
- `zb_brain` absent from the helper's `sys.modules` in Manual.
- In `AI recommends`: writes to zones, fans, EPP = 0 over any run.
- `energy_uj` reads per second with the GUI polling at 1 s: exactly 1.
- Internal helper timer wakeups while the GUI polls fast enough: 0.
- `brain_session` requests without a click on `Start` in the Learn dialog: 0.
- AI page hidden: 0 label updates and draws for it.

---

## 10. Modes

### 10.1 The three modes

| Mode | What the AI does | What it changes |
|---|---|---|
| `Manual` (default) | nothing; brain not loaded | nothing |
| `AI recommends` (default once AI is turned on) | observes, learns, classifies the job, recommends the best known profile with its evidence | nothing. `Apply` is a click by the user and goes through the normal Manual controls. |
| `AI auto` (opt-in toggle) | the same, and applies validated profiles by itself under §15 | power limits; fans and EPP only if ticked |

**Baseline** = the user's script in charge, laptop fans on auto, EPP as the system set it. It is what runs in `AI auto` whenever no profile is active: at start, at idle, when not confident, after any fallback.

**Ownership in `AI auto`:** Power always; `Fans` (default on) and `EPP` (default off) are ticks. ZenCool is not owned by the AI at all (§2.5b).

**Learning sessions** are an activity the user starts with `Learn now…`. A session takes a temporary lease and restores the previous mode and state.

AI actuation is charger-only. On battery `AI auto` is in standby.

### 10.2 What is locked

Nothing is locked in `Manual` and `AI recommends`.

In `AI auto`:

| Control | State |
|---|---|
| Power presets, Custom PL, `More ▾` | insensitive; line "AI auto: your script" or "AI auto: profile for steady all-core, 92 / 100 W" |
| `Script (default)` button | active: leaves `AI auto` for `AI recommends` and runs the script |
| Hold checkbox | insensitive for power; TCC hold still follows it |
| Throttle point (TCC) | active, always user-owned; the brain reads the new trip within 5 s |
| Fan buttons, fan Policy, benchmark "Fan full" | insensitive if Fans is ticked, else active |
| EPP panel | insensitive if EPP is ticked, else active |
| ZenCool, charge limit | active |
| Undo, `All defaults` | undo entries for owned keys are not created; `All defaults` asks "Leave AI auto and restore defaults?" |

Each locked sidebar group shows one lock line with a `Take back` link.

### 10.3 Scenes, rules, automation, benchmarks, Mod Lab (in `AI auto`)

- **Scenes** apply, but keys owned by the AI are skipped and named in the toast, with a `Leave auto and apply all` action.
- **Rules and automation triggers** use the same filter.
- **Benchmarks** run unchanged; `conditions.ai` is recorded.
- **Mod Lab and sweep** pause the AI (`brain_pause`, reason `lab`), run, and resume.

### 10.4 Hand-over

**`Manual` ↔ `AI recommends`:** nothing to hand over. Turning AI on loads the brain; turning it off unloads it.

**Entering `AI auto`**
1. GUI cancels pending live-edit debounces, suspends the fan policy engine for owned fans, clears undo entries for owned keys.
2. GUI sends `brain_set {mode: "ai", …}`.
3. Helper checks, and refuses with the reason if any fails:
   - charger online
   - `script_check()` passes
   - package temperature and TjMax readable
   - no foreign controller: `/run/zenbrain/status.json` newer than 5 s, or processes in `system.slice/pl-tuner.service` or `system.slice/zenbrain.service`
4. If a manual override is active (including a profile the user applied by hand), the helper runs the script so the start state is the baseline. Owned fans the user had forced go to auto.
5. The helper reads the zones as the floor (§14.1) and waits. No profile is applied at entry.

**Applying a profile** (auto only): write marker `{"name": "ai", "since", "ac": true, "profile": id}`, write the triple through the `power_set` code path, then fans and EPP.

**`brain_handback(reason)`** (every way back to the baseline):
1. Fans the AI forced go to auto (subject to §15.5 for normal release; immediately for exit paths).
2. EPP back to the tracked external value.
3. If the marker is `ai`: remember a user TCC override, run the user's script, re-apply the TCC override. The TCC step is skipped when the reason is `unplug`.
4. If the script cannot run: on AC write the zone values captured as the floor; on battery write 25 / 35 W, tau 28. Alert `ai_handback_fallback`.
5. Save state, journal line, clear the marker.

While a profile is active the helper compares both zones with it each tick and re-asserts on mismatch (≤ 1 per second). 20 re-asserts in 5 minutes: state `contested`, hand-back, alert.

### 10.5 Lifecycle

| Event | What happens |
|---|---|
| Charger unplugged | Profile active: hand-back (`unplug`) within one tick. Baseline: nothing to do. State `standby_battery`. The GUI's own unplug fallback is skipped when the marker is `ai`. |
| Charger plugged | After 5 s the AI is eligible again. PROCHOT blips within ±5 s of a charger change are ignored for learning. |
| Window closed / GUI crash | Helper sees EOF; hand-back if a profile is active. The background host resumes within 2 s if enabled. The stored mode is unchanged. |
| Helper killed | Guardian child: fans auto; if the marker is `ai`, run the script and restore EPP. |
| Helper hung | With a profile active or a fan forced, the GUI kills the helper after 15 s without a reply; the guardian acts. |
| Background host hung or crashed | systemd watchdog (20 s); `ExecStopPost` hands back; ≤ 5 restarts in 300 s. |
| Suspend / resume | Detected by `CLOCK_BOOTTIME − CLOCK_MONOTONIC` jumping > 2 s. Filters re-seeded, no learning for 30 s, profile dropped to baseline, 10-minute dwell restarts. |
| Reboot | Learned state persists. ZenBench restores the last mode (`ai.resume_on_start`, default on). The background host starts after the script's service if enabled. |
| Bad sensors, limits that do not stick, brain faults | `failsafe`: hand-back, alert; `AI auto` drops to `AI recommends` until the user re-enables it. |

---

## 11. Architecture

### 11.1 Where the brain runs

| Option | Verdict |
|---|---|
| In the GUI sending `power_set` | No. It would stall when GTK is busy, die with the GUI, decide in an unprivileged process, and could not observe with the window closed. |
| Separate always-on daemon the GUI talks to | No. Two root processes while the GUI is open, and a user-reachable socket would bypass polkit. |
| **Inside the root helper (chosen)** | One root loop; status rides on `read_sample`; no socket; polkit model unchanged. |

**With the window closed:** `zenbench-helper --background` under systemd. It takes no commands; it reads the root-owned config written by the session helper. By default it only observes (learning continues, nothing changes). It applies profiles only if the mode is `AI auto` and "also when ZenBench is closed" is ticked.

### 11.2 One master, by locks

Two `flock` files in `/run/zenbench/`:
- `session.lock`: held for life by a session helper.
- `master.lock`: held by whichever process runs the loop.

Session helper at start: take `session.lock`, then `master.lock` (retry every 50 ms for 3 s, then SIGTERM the holder's PID from the file, SIGKILL after 2 s).

Background host:
- While active it probes `session.lock` non-blocking each tick. If the probe fails, a session helper exists: hand back if a profile is active, save state, release `master.lock`, go dormant.
- While dormant it probes every 2 s and pings the systemd watchdog.
- It exits 0 when `/etc/zenbench/ai.background` is gone.

### 11.3 One sampling loop

- One `sample_core()` in the helper. Per tick: `energy_uj`, MSR 0x1B1, MSR 0x64F, `cpu0/thermal_throttle/package_throttle_count`, AC online, battery status and `power_now`, both zones (6 files), `pwm1_enable`. ≤ 16 file operations.
- From the existing 5 s cache: EC CPU and board temperature, fan RPMs, EC 0x37, battery %, TjMax and TCC offset, EPP.
- `/proc/stat` only above 20 W (busy threads). Per-thread APERF/MPERF only every 5th tick during steady limited load (for the work curve).
- The helper pins itself to the highest-numbered E-core and reads package MSRs through that CPU's device.
- A GUI `read_sample` and the brain share the sample: a brain sample younger than 0.3 s is reused; otherwise the GUI's request performs the sample and the brain steps on it.
- Brain period: 1 s at ≥ 25 W, ≥ 75 °C or any limit bit in the last 10 s; 5 s otherwise.
- Helper `select` timeout: `last GUI sample + 1.5 × brain period`, so the internal timer never fires while the GUI polls fast enough.
- With the brain on, the sample carries `bat {status, w, pct}` and `ac`; the GUI uses them instead of its own reads.
- With no session helper, the GUI reads `/run/zenbench/brain.json` and shows the AI page read-only.

### 11.4 IPC

No new channel; additions in §5. ZenCool readings travel GUI → helper as the optional `zc` field of `read_sample`: advisory, validated, age-limited.

### 11.5 Storage

| Path | Owner | Content |
|---|---|---|
| `/etc/zenbench/ai.json` | root 0644 | The only copy of the AI config. Written atomically by the session helper after validation; re-validated on every load. |
| `/etc/zenbench/ai.background` | root | Empty flag; exists while background is enabled and the mode is not `manual`. |
| `/var/lib/zenbench/brain/state.json` | root 0644 | Learned state (§12.9). Atomic, fsync; 3 backups on reset. |
| `/var/lib/zenbench/brain/journal.jsonl` | root 0644 | `{seq, t, kind, code, args}`, ≤ 256 KB, one rotation. The GUI imports new lines into `events`. |
| `/var/lib/zenbench/brain/legacy/` | root | zenbrain's unit file, state and setup statistics. |
| `/run/zenbench/brain.json` | root 0644 | Status for the CLI, the read-only GUI view and the keeper. |
| `/run/zenbench/override`, `/run/zenbench/epp` | root | Marker gains name `ai`; EPP restore marker. |

### 11.6 Retiring zenbrain

`install.sh`, only if `/etc/systemd/system/zenbrain.service` or `/var/lib/zenbrain` exists:
1. `systemctl disable --now zenbrain.service`. Not masked, not deleted.
2. Run `zenbench-fan-auto.sh`.
3. Run `zb-migrate-zenbrain` (root, `python3 -I`, idempotent, originals untouched):

   | Source | Destination |
   |---|---|
   | per-setup `th = [a, g, f, c]` | prior mean of the new model: `R_f = f`, `R_30 = g/(1−a) − f`, `T0 = c/(1−a)`; the difference between fan setups seeds the fan terms |
   | `ec`, `trip`, `vr` | EC table and VR-HOT record, with timestamps |
   | `sus` | shown as "zenbrain held about N W"; not entered in the ledger (it was a control value, not a proof) |
   | `arms`, `best` | `legacy/arms.json`; shown as a prior, not evidence |
   | `target`, `net.json` | not used; listed in the report |
   | `log-*.csv` | replayed through the new estimator (newest 200,000 rows; pairs 1 s apart, same fan setup, no flags), then copied to `~/zenbench-legacy/zenbrain/` owned by the installing user |

4. Print what was done, that the script is now in charge, and the line to remove the old binary.

`uninstall.sh` additions: `systemctl disable --now zenbench-ai.path zenbench-ai.service`; run `zenbench-helper --handback`; remove the units and `/etc/zenbench`; stop and remove the user unit of the keeper; keep `/var/lib/zenbench/brain` and say so.

| zenbrain | Now |
|---|---|
| `run` (service) | background host (observes; applies profiles only in `AI auto`) |
| `learn [N]`, `learn --cmd` | `Learn now…` (custom workload runs as the user) |
| `train` | dropped |
| `status`, `why` | AI page; `zenbench-ai status` / `why` |
| `pause`, `resume`, `max` | AI page, persisted |

### 11.7 Background units

```
# /etc/systemd/system/zenbench-ai.path
[Unit]
Description=Start the ZenBench AI observer when it is enabled
[Path]
PathExists=/etc/zenbench/ai.background
[Install]
WantedBy=paths.target

# /etc/systemd/system/zenbench-ai.service   (no [Install]: started only by the path unit)
[Unit]
Description=ZenBench AI observer/controller (background)
After=power-profile-auto.service systemd-modules-load.service zenbench-fan-auto.service
Conflicts=zenbrain.service pl-tuner.service
StartLimitIntervalSec=300
StartLimitBurst=5
[Service]
Type=notify
NotifyAccess=main
ExecStart=/usr/bin/python3 -I /usr/local/lib/zenbench/zenbench-helper --background
WatchdogSec=20
ExecStopPost=/usr/bin/python3 -I /usr/local/lib/zenbench/zenbench-helper --handback
Restart=on-failure
RestartSec=10
```

- Not enabled at boot on its own: an unconditional start would stop `pl-tuner.service` through `Conflicts=` even with the feature off.
- No sandboxing: `ExecStopPost` may run the user's script and must not change how it behaves.
- `READY=1` first, `WATCHDOG=1` on every tick or dormant probe.

---

## 12. The brain (root side, `zb_brain.py`)

Pure functions and one `Brain` class: `step(sample, cfg) → status (+ requests in auto)`. Imports `math` only.

### 12.1 Inputs per step

`dt` (valid 0.4–10 s), package watts `P`, package temperature `T` (integer °C), trip, 0x64F bits, throttle-count delta, AC, battery status / watts / %, fan states and RPMs, both zones, board temperature, busy-thread count, the `zc` block.

### 12.2 Models (upgrades a and f)

Filters: `E_τ ← a·E_τ + (1 − a)·P`, `a = exp(−dt/τ)`, τ ∈ {8, 30, 120, 480} s.

**CPU package, one model per Setup:**

`T̂ = T0 + (R_f + R_c·κ)·P + R_8·E_8 + R_30·E_30 + R_120·E_120 + R_480·E_480 + (G_1·ρ1 + G_2·ρ2 + G_z·s)·E_30`

- `κ = 1 − busy_threads / threads`: few busy cores run hotter per watt.
- `ρ1`, `ρ2` = fan RPM / highest RPM seen (8 s low-pass). A forced-full fan reads about 1.
- `s` = blower duty / 100.
- `G_1`, `G_2`, `G_z` are "how much each helps" in °C per watt: negative helps, positive hurts. The page shows them with their uncertainty, for example "Fan 2 at full: +1.6 °C at 85 W (hurts), ±0.5".

| Parameter | Prior mean | Prior sd | Bounds |
|---|---|---|---|
| T0 (°C) | 35 | 10 | 10–70 |
| R_f | 0.12 | 0.06 | 0.02–0.40 |
| R_c | 0.10 | 0.10 | 0–0.6 |
| R_8 | 0.08 | 0.08 | 0–0.8 |
| R_30 | 0.35 | 0.20 | 0–0.8 |
| R_120 | 0.08 | 0.10 | 0–0.8 |
| R_480 | 0.04 | 0.08 | 0–0.8 |
| G_1, G_2 | −0.03, 0.00 | 0.05 | −0.3 – +0.3 |
| G_z | 0.00 | 0.02 | −0.1 – +0.1 |

With all cores busy and fans at their usual speed the prior sum is about 0.67 °C/W, zenbrain's prior. The sum of the R terms stays within 0.2–1.5 °C/W.

**Board:** `T̂_b = b0 + b1·E_120 + b2·E_480` (priors 35 / 0.10 / 0.10; every 5 s). `b0` is shown as "ambient-equivalent".

**VRM plate** (with a valid probe): `T̂_v = v0 + (v1·(1 − s̄) + v2·s̄)·E_120`, `s̄` = 30 s average of duty / 100. Priors 28 / 0.18 / 0.03 (from the user's 42 °C without and 30 °C with the blower). The probe is on the external cooler, so the VR-HOT bit stays the hard truth; the plate model is a second, earlier signal.

### 12.3 Estimator

Recursive least squares in Kalman form per model, regressors `x` (watt terms / 100), covariance `C`, noise `r = 0.12`:

`e = T − xᵀθ` · `K = C·x / (xᵀC·x + r)` · `θ ← θ + K·e` · `C ← C − K·xᵀC + Q`

Then symmetrise, clip each diagonal entry to 4 × its prior variance, project θ onto the bounds.

- `Q`: T0 gets `0.0004·dt`; every other parameter `4e-4` (scaled) per update.
- Update only when: 0.4 ≤ dt ≤ 2.5 s; not within 5 s of a resume or charger change; EC-PROCHOT inactive; |e| ≤ 8 °C; and there is information (|P − E_8| > 2 W, or temperature changed in the last 3 s, or a fan/blower state changed in the last 60 s, or it is the 10th skipped tick).
- Residuals `r_fast` (10 s) and `r_slow` (60 s), clamped ±6 °C, make forecasts offset-free.
- **Forecast check (upgrade g):** each tick store the forecast for +5 s and +15 s at unchanged power; score it when the time comes if power stayed within ±5 %. `σ_5`, `σ_15` = running RMS over about 60 checks (initial 2.0 and 3.0 °C).
- **Confidence:** `conf = clamp(1 − σ_15/3, 0, 1) × min(1, n/300)`.
- Rows replayed from history (§13.8) use `r × 4`.

### 12.4 Temperature limits

`m_T = clamp(1.0 + 2·σ_15 + m_evt, 2.0, 8.0)` · `T_lim = min(trip − m_T, 96.0, user target if fixed)`

- `m_evt`: +0.5 °C per thermal-throttle event, capped 3.0, halved every 12 h of loaded time.
- `T_lim` is used for live estimates and the auto-mode supervisor.
- Profiles are built against `T_static = trip − max(4.0, m_T + 2.0)`, because a profile must be safe with nobody watching (open question 4).

### 12.5 Live estimates (the explanation engine)

For constant power the forecast at horizon `h` is affine, `T̂(h) = α_h + β_h·P`:

`α_h = T0 + r_fast + Σ R_i·e^(−h/τ_i)·E_i + G-terms` · `β_h = R_f + R_c·κ + Σ R_i·(1 − e^(−h/τ_i))`

| Estimate | Formula |
|---|---|
| Thermal sustained | `(T_lim − T0 − r_slow) / R_tot(κ, fans)` |
| Thermal burst (20 s) | `min over h ∈ {1,2,4,8,12,20} of (T_lim − α_h)/β_h` |
| VRM plate | same forms on the plate model against `vrm_limit` |
| VR-HOT, EC | from memory (§12.7) |
| Charger | `W_assist0 − 2` (§12.7) |
| Board | measured against its limit |
| TDC / IccMax knee | bit 7 or 8 active ≥ 50 % of the last 10 s and PL1 bit < 10 %: `E_8` |
| Work knee | §12.8 |
| Proven | ledger (§14.3) |

These are estimates for display, recommendation and supervision. They are never written as limits directly. The smallest one is "what limits you now" on the page.

### 12.6 Job classes (upgrade d)

Features: the four filters; `busy_n` (threads > 50 % busy, 10 s average); `bursts_300` (rising crossings of 45 W in the last 300 s); `duty_300` (share of the last 300 s at ≥ 45 W).

| Class (label on screen) | Enter | Leave |
|---|---|---|
| `idle` (Idle) | E_30 < 15 and E_120 < 15 W | E_30 > 20 W |
| `sustained_multi` (Steady, all cores: render, encode, long build) | E_30 ≥ 45 W, \|E_8 − E_30\| ≤ 0.25·E_30, `busy_n` ≥ 10 | E_30 < 38 W or `busy_n` ≤ 8 |
| `sustained_few` (Steady, few cores: emulator, game) | E_30 ≥ 25 W, E_120 ≥ 22 W, same steadiness, `busy_n` ≤ 9 | E_30 < 20 W |
| `bursty` (Bursts: builds and dev work) | `bursts_300` ≥ 3, 0.10 ≤ `duty_300` ≤ 0.70, E_120 ≥ 20 W | E_120 < 16 W |
| `light` (Light use) | anything else | |

First match wins, in the order idle, sustained_multi, sustained_few, bursty, light.

- `stable_s(c)`: seconds the raw class has been `c`, tolerating gaps ≤ 10 s (gap time is not counted; a longer gap resets).
- `conf(c)`: share of the last `T_ENTER[c]` seconds classified `c` (§15.1).
- The page says "Not sure yet" until one class has `conf ≥ 0.8` for 60 s.

Short spikes cannot make a class: a 5 s spike to 90 W moves E_30 by about 12 W.

### 12.7 Learned limits (upgrades a, e)

**EC throttle, by battery band (10 bands)**
- An EC-PROCHOT edge counts when the package is ≥ 3 °C below trip and no charger change happened within ±5 s.
- Record the highest 3 s average power of the previous 5 s, the assist watts, and the cause: `power` if the battery was discharging on AC beforehand, `thermal` if the board was at its limit, else `unknown`.
- Cap for profiles = recorded − 8 W; recovers +1 W per minute of clean limited operation up to recorded − 3; forgotten after 14 days; monotone across bands.
- If the recorded power is at or below the script's limits, the AI does not go lower (P11). It explains: "The EC throttled at 71 W at 15 % battery; that is below your script's limit."

**VR-HOT**
- On bit 6: record pre-event watts, estimated amps, plate temperature, clean seconds at that power, blower context (`none`, `weak` < 60 % duty, `strong`).
- Cap = recorded − 3 W for 14 days in that context and weaker ones.

**Charger limit (hard for sustained power)**
- A sample is "assist" when AC is online and the battery discharges ≥ 1.0 W for 3 samples.
- Fit `assist = k·(P − W_assist0)`, `k` in 0.8–1.6; bracket between the highest 10 s power seen without assist (−2) and the lowest seen with assist (+2).
- Until observed, the page shows "expected ≈ 0.88 × (0.95 × USB-C contract − 12) W".
- A profile's PL1 never exceeds `max(script PL1, W_assist0 − 2)`.
- A profile's burst above the charger must fit the assist budget: energy drawn from the battery in one full burst ≤ `assist_wh` (default 3.0 Wh), offered only at battery ≥ `assist_floor_pct` (default 40 %).

**Burst memory:** per 5 W band from 90 W, the longest clean continuous time at that power (feeds the ledger, §14.3).

### 12.8 Work per watt (upgrade b)

- **Throughput index (TI)** from effective clocks: per P-core `max(eff_a, eff_b) + 0.3·min(eff_a, eff_b)` over its two threads, plus `0.7 × Σ` E-core effective MHz, / 1000. Weights in `ai.ti_weights`.
- **Learned passively**, inside one job: when the class is steady and a power-limit bit is active ≥ 80 % of the last 10 s, the job naturally visits several power levels (script burst, then the drop to 75 W). For each pair of adjacent 5 W bins visited within the same job (same class, `busy_n` within ±1), accumulate the slope `ε = Δln(TI) / Δln(P + P_base)`, with `P_base` = 10 W (5–25).
- Stored per class and bin: `n`, mean, variance.
- **Knee:** the lowest bin at or above the script's PL1 whose slope is significantly below `gain_min` (default 0.10): `n ≥ 5` and `mean + 2·se < gain_min`. Profiles never raise PL1 past the knee: those watts make heat, not work.
- The page shows the relative work-versus-watts curve, work per watt at each level, and the knee.

### 12.9 Drift (upgrade i) and state

- **Fast:** against a frozen baseline copy of the model, a jump of ≥ 3 °C within 60 s at steady power (E_30 change ≤ 5 W): `ai_drift` ("running hotter than this setup's baseline: pad off, vent blocked or fan problem?"). Auto-mode profiles are not applied while it lasts.
- **Slow:** daily fingerprint (`R_tot` at κ = 0, `T0`, samples). A 7-day median more than 8 % above baseline on 3 qualifying days (≥ 300 loaded samples each): "same watts now run N % hotter than on <date>". All profiles for that Setup become `stale`.

```
{"version": 1, "saved": epoch,
 "setups": {"<id>": {"cpu": {"theta":[10], "cov":[55], "n", "sig5", "sig15"}, "board": {...}, "vrm": {...},
                     "ledger": {"auto|auto": {"sus", "burst", "burst_s": {"90": s, "95": s, …}, "t"}, …},
                     "baseline": {...}|null, "daily": [[day, rtot, t0, n], … ≤ 60]}},
 "cls": {"sustained_multi": {"slopes": {"75": [n, mean, var], …}, "kappa": f, "job_s": median, "tdc_w": W|null}, …},
 "ec": {"0".."9": {"w","assist","cause","t","n"}},
 "vr": {"none|weak|strong": {"w","amps","plate","secs","t","n"}},
 "charger": {"k","w0","no_assist_max","assist_min","contract_w","n","t"},
 "floor": {"pl1","pl2","tau","t"}, "m_evt": f,
 "stats": {"thermal_events","ec_events","vr_events","hours"}}
```

At most 8 setups. Models and ledger are per ZenBench Setup; EC, VR, charger and class tables are global. Every field is type- and range-checked on load; a bad part falls back to priors.

### 12.10 zenbrain's mechanisms, evaluated

| Mechanism | Verdict | Replaced by |
|---|---|---|
| One-pole model + RLS per fan setup | Right idea; too few poles; biased by the stepped sensor; accepted on 1-step error | §12.2–12.3 |
| 10 s bisection planner, PL1 = PL2 | Single constraint; removes burst headroom; servo behaviour | Static profiles, closed-form estimates |
| Sustainable-watts trend rule | Push-until-hot | Ledger and estimates |
| Target creep 94–97.3 | Probes into throttling | Margin from measured error |
| EC trip per battery decile | Good hypothesis, wrong data | §12.7 |
| VR-HOT watt memory | Static, context-free | Context + plate model |
| UCB over 8 setups | Confounded; EPP half meaningless under full load; no noise test | §13.6 |
| 8-16-1 net | Dropped: train/serve bug, opaque, numpy in root | Slow poles, fan terms, residual |
| Fast guard on raw slope | Fires on single 1 °C steps | Level-based guard |

---

## 13. Profiles and recommendations (user side, `zb/core/ai/`)

### 13.1 Goal

For each Setup and job class: the profile that delivers the most work, never less than the script would, using no watts past the knee. Work per watt is measured and shown for every profile. Ties go to fewer fans at full.

### 13.2 What a profile is

```
{id, setup_id, class, status,
 main: {pl1, pl2, tau} | null,       # usable any time
 late: {pl1, pl2, tau} | null,       # usable only once the script has dropped to its PL1 (auto only)
 fan1, fan2: "auto" | "full",        # held for as long as the profile is active
 epp: name | null,
 burst_s, gain_pct, gain_ci, evidence}
```

Status: `proven` (every number within the ledger), `validated` (A/B passed), `stale`, `rejected`.

### 13.3 Rules that make "never below the script" structural

Let the script's triple be `(P1s, P2s, τs)` = (75, 90, 448).

- **`main`** must satisfy `pl1 ≥ P1s`, `pl2 ≥ P2s`, `pl2 − pl1 ≥ 4 W`, and either `pl1 ≥ P2s` (family A, any tau from the list) or `tau ≥ τs` (family B). Either way the profile allows at least the script's power at every instant.
- **`late`** must satisfy `pl1 ≥ P1s`, `pl2 ≥ P2s`, gap ≥ 4 W. It may be applied only when the script is observed clamping at its PL1 (PL1 bit active ≥ 80 % of the last 60 s and |E_30 − P1s| ≤ 3 W). From that moment the script would allow only 75 W, so anything at or above it is not worse. This covers "the cooling sustains 86 W, less than the 90 W burst".
- **Every fallback is the script itself.** Going from a higher profile back to the script can never leave total delivered work behind what the script alone would have delivered. For an averaging limiter, an energy lead ΔE gives an average lead of at most ΔE/τ, and catching up costs the script at most that same ΔE. This assumes the CPU clamps at PL1, not below; the plant test and the real-machine acceptance test check it.

PL1 never equals PL2 in any profile (minimum gap 4 W; 5 W for `main`).

### 13.4 Synthesis (`profile.py`, pure, about 0.5 s, at most once per 30 min or after a session)

Inputs: the helper's model, ledger, limits, class tables (`brain_get`); the fan evidence (§13.6).

For each class with a profile (`bursty`, `sustained_few`, `sustained_multi`) and each fan setup that is the incumbent (auto/auto) or has evidence "helps":

1. Sustained ceiling `W1 = min(thermal sustained at T_static with the class κ and the fan setup, charger, EC and VR caps, work knee, ledger sus, max_pl1)`.
2. Burst ceiling `W2 = min(max_pl2, ledger burst, EC and VR caps)`.
3. Candidates:
   - Family A if `W1 ≥ P2s`: `pl1 = W1` (lowered to `W2 − 5` if needed), `pl2 = W2`, tau from the list 8…448.
   - Family B: `tau = 448`, `pl1 ∈ [P1s, min(W1, P2s − 0.5)]`, `pl2 ∈ [P2s, W2]`.
   - `late`: `pl1 = W1`, `pl2 = max(P2s, W1 + 4)`, tau = largest with `t_hw ≤ 0.8·t_safe`.
4. Safety of each candidate: simulate full demand from idle for 1,800 s with the hardware limiter (`t_hw = tau·ln((pl2 − 10)/(pl2 − pl1))` at pl2, then pl1) through the thermal, plate and assist models. Require `T̂ ≤ T_static`, plate ≤ limit, assist energy ≤ budget, and `t_hw ≤ ledger burst_s` for the band of pl2.
5. Score = simulated work over the class's reference job, using the learned curve (energy if no curve yet). Reference job: the median job length seen for the class; defaults 15 min for steady classes, ten 45 s bursts with 90 s gaps for `bursty`.
6. Keep the best. Recommend it only if the predicted gain over the script is ≥ 1.0 %; otherwise the answer is "your script is the best known for this job".

Whatever the estimates allow beyond the ledger is shown as potential only ("the model suggests about 92 W; a learning session can test it"), never as an applicable profile.

### 13.5 Recommend (the default behaviour)

- The GUI shows the profile for the current job when the class has `conf ≥ 0.8` for 60 s.
- Text pattern: "You're doing: Steady, all cores (4 min, 96 % sure). Best known for this: 92 / 100 W for about 95 s, then 92 W; Fan 1 full, Fan 2 auto. +4.1 % ± 0.9 % against your script, validated 14 Nov (4 runs)." Buttons `Apply`, `Save as scene…`, `Evidence…`.
- If nothing better is known: "Your script is the best known for this job. A learning session can test more." with `Learn now…`.
- **`Apply` (one click):** applies `main` statically through the normal controllers (`power_set` with Hold; fans to `full` or `auto`; `epp_set`). It stays until the user changes it. A `Back to my script` button appears. A toast offers `Undo`. The AI keeps observing; if the job changes it only updates the recommendation.
- **`Save as scene…`:** a normal scene named "AI: steady all-core 92/100", editable, usable in Manual, rules and automation. A fan at `full` in the scene can be changed to Amendment A's `policy` in the dialog.
- The control chip shows a small dot when a profile at least 1 % better than what is running exists and the job has been steady for 5 min. No desktop notification unless `ai.notify_recommend` is on (default off).

### 13.6 Laptop fans: evidence before committing

Starting point: normal fans (auto/auto). The model's fan terms (§12.2) only pre-screen. A setup is put into a profile only after both steps:

1. **Blocked rounds in a session**, for that class's kind of load. All four setups (each fan `auto` or `full`), random order per block, 60 s warm + 60 s measured, at the proven watts. Compare `ln(work)` and steady temperature against the block mean.
   - "Helps": work not lower than auto/auto beyond noise, and either work higher beyond noise or steady temperature lower by ≥ 1.0 °C; `z > 2.33` with pooled variance floored at (0.3 %)².
   - "Hurts": work lower beyond noise, or temperature higher by ≥ 1.0 °C, or any thermal-throttle second. Marked for 30 days and shown with its numbers.
2. **Confirmation A/B** (§13.7) of the resulting profile against the script.

Prior evidence is shown but does not count as proof: zenbrain's statistics, and old benchmark records with "fan full".

### 13.7 Learning sessions (only when the user clicks `Start`)

Built on the Mod Lab / sweep state machine (same pre-flight strip, abort and restore). Each round is a recorded session (`kind = 'ai_round'`, parent `kind = 'ai_learn'`).

| Goal | Rounds | Time |
|---|---|---|
| Sustain test | Hold the estimated sustainable watts (at most ledger + 5 W per step) until the plateau test passes (≥ 600 s, temperature slope ≤ 0.2 °C/min over the last 300 s), up to 20 min. Then +5 W if nothing else limits. | 12–25 min |
| Burst test | From a cooled state (≤ 55 °C), one burst each at 95 and 100 W (to `max_pl2`), held until the 20 s forecast reaches `T_lim`, the assist budget is used, or 5 min. Cooldown between. | about 16 min |
| Fan setups | §13.6 step 1; 2 blocks per class tested | 16 min per class |
| Work curve below the script (optional, display only) | Caps 35…75 W, 45 s + 45 s each | 10 min |
| EPP (if enabled) | 3 values on a bursty pattern (fixed work quantum, 6 s gap, 15 cycles) | 9 min |
| Validate | A B B A with a benchmark (below) | about 20 min |

- Durations 10, 20, 30 (default), 45, 60 min; the scheduler fills the time in that order; unfinished goals stay pending.
- Loads: built-in `zb-load` (default; `--procs 4` for the few-core class, burst pattern for the bursty class), Cinebench 3 min, Stress, or custom. Always as the user.
- Aborts: Cancel, charger loss, helper loss (abort and restore). EC-PROCHOT or VR-HOT ends the session after a 60 s cooldown. A temperature guard marks the round. Background load above 15 % marks a round invalid; it is repeated once.
- Sessions never start by themselves. A pending-learning line on the AI page is the only hint.

**Validation (A B B A)**
1. Pause the AI (reason `validate`). Everything goes through the normal Manual controls.
2. A = the script; B = the candidate profile. Benchmark: Cinebench 3 min if configured, else Stress 3 min. Cooldown gate between runs.
3. Each run needs validity ≥ 85 and no thermal-throttle second, EC-PROCHOT or VR-HOT.
4. `d = mean(ln score_B) − mean(ln score_A)`; noise = the ZenBench noise group value in ln units.

| Verdict | Condition | Result |
|---|---|---|
| better | `d` > noise | `validated` |
| equivalent | \|d\| ≤ noise | kept as `proven`, shown as "no measurable gain"; not used by auto |
| worse | otherwise | `rejected`, reason stored |

5. Restore the previous state and resume.

### 13.8 Learning from the session database (upgrade j)

- All AI evidence is sessions, samples and events in the existing database. No separate log files.
- Search and A/B statistics are SQL aggregates over those sessions.
- **History seeding** (`history.py`, on first AI start and on demand):
  - past benchmark runs give work-versus-watts points and fan priors
  - recorded sessions with the new `tpkg` column are replayed into the model with `brain_replay`
- History can only inform the model and the priors. The ledger is raised only by what the helper itself has measured.

---

## 15. Automatic switching (`AI auto`, opt-in, off by default)

### 15.1 Constants

| Constant | Value |
|---|---|
| `T_ENTER`: job must be steady this long | steady all-core 120 s; steady few-core 180 s; bursts 300 s |
| Class confidence over that window | ≥ 0.90 (gaps ≤ 10 s tolerated) |
| Minimum dwell between profile changes | 600 s (setting 5–60 min) |
| Changing from one profile to another | new class steady ≥ 300 s, dwell passed, and a material difference: PL1 ≥ 3 W, PL2 ≥ 5 W, or fans/EPP differ |
| Re-applying a profile that was left | not within 1,800 s |
| Release to the script | idle or light use continuously for 600 s (setting: or never) |
| Lockout after a safety fallback | 1,800 s |
| Profile changes | ≤ 4 per hour |
| Fan state changes by the AI | ≤ 2 per hour per fan, ≥ 600 s apart |
| No action at idle | nothing is applied or changed while the class is idle or light, or E_30 < 20 W |

### 15.2 When a profile is applied

All must hold:
- mode `AI auto`, charger online, helper healthy, no session, not paused, not in lockout
- the class is steady for `T_ENTER` with confidence ≥ 0.90
- its profile is `validated`, for the current Setup, not stale
- model confidence ≥ 0.6 and no drift alert
- the forecast for the profile's full burst stays under `T_lim`
- dwell and rate limits allow it

Then one switch: limits, fans and EPP together. If only the fan rate limit blocks, the limits are applied and the fans stay as they are (raising a limit is inaudible).

`late` is applied instead of `main` when the class has no `main`, the script is observed clamping at its PL1 (§13.3), and the same conditions hold.

### 15.3 What it does not do

- It does not react to spikes: a class needs minutes, not seconds.
- It does not act at idle. The single idle-time action is the release after 10 quiet minutes, which only makes things quieter.
- It does not move limits within a profile. A profile is a fixed triple.
- It does not go A → B → A: a profile that was left cannot return for 30 min.
- It does not lower limits when a lighter job follows a heavier one: limits are ceilings, so a lighter job simply does not reach them. The profile changes only under the "profile to profile" rule.

### 15.4 Supervisor (while a profile is active)

Any of these causes one fallback to the script:
- package ≥ trip − 1 on 2 consecutive ticks
- THERMAL bit or throttle counter advanced
- EC-PROCHOT
- VR-HOT
- the 20 s forecast above `T_lim + 1.0` for 5 consecutive ticks
- actual temperature more than max(3·σ_15, 3 °C) above the 15 s forecast on 3 consecutive checks
- drift alert
- assist beyond the budget
- board at its limit for 60 s
- limits that do not read back
- contested

Then:
- limits go back to the script at once (inaudible)
- fans follow the normal release rule, not an immediate toggle
- lockout 30 min
- the profile becomes `stale`, with the reason in the timeline

A stale profile returns to `validated` without a new A/B only if a re-synthesis gives numbers that are lower or equal on every axis with the same fans.

### 15.5 Fans and EPP in auto

- A profile's fan setup is held for as long as the profile is active. No load-following toggling.
- Fans change only with a profile switch or at release.
- Backstop in the gate: a fan forced by the AI goes to auto after 900 s below 20 W whatever the brain says.
- EPP changes only with a profile switch and is restored at release.

### 15.6 Small upward steps during real work (`explore_real`, off by default)

With a profile active, the class steady and 90 clean seconds: PL1 + 2 W, at most ledger + 2 W and `max_pl1`, one step per 90 s. Any fallback returns to the profile's numbers. Inaudible, and the only form of exploration outside a session. It exists only in `AI auto` and only when ticked.

---

## 14. Safety

### 14.1 Fixed envelope (constants in the helper; not learned, not settable)

| Constant | Value |
|---|---|
| AI actuation | charger online only, re-checked at every write |
| Floor | the zone values read after the user's script ran on AC (75 / 90 / 448 today). Refused if above the bounds. |
| PL1 | floor PL1 … 95.0 W |
| PL2 | max(floor PL2, PL1 + 4) … 115.0 W |
| Step | 0.5 W |
| tau | 8, 16, 28, 56, 112, 224 or 448 s |
| Profile shape | §13.3 rules, checked by the helper at registration and again at apply time |
| Ledger | no profile number above it; step +5 W only inside a session's exploring round, +2 W with `explore_real` |
| Anti-flapping | the §15.1 dwell, hourly limits and "no action below 20 W" are enforced by the gate, not only by the brain |
| Temperature target | ≤ min(trip − 2.0, 96.0 °C) |
| Supervisor | §15.4; always toward the script |
| AI fan full | only as part of an active profile or a session round; backstop §15.5 |
| EPP | whitelist; only with a profile switch |
| Assist | budget ≤ 15 Wh; floor 30–80 % |
| VRM plate / board limits | 40–60 °C (default 50) / 55–75 °C (default 65) |
| Failsafe | 3 bad ticks; sample gap > 10 s; 3 writes that do not read back; 5 brain faults in 60 s |
| Contested | 20 re-asserts in 300 s |
| Session lease | ≤ 60 min |

### 14.2 The gate (`AiGate`, in the helper file)

- In `advise` mode the actuation functions are unreachable: the gate refuses every write.
- In `ai` mode, per request:
  1. preconditions
  2. supervisor
  3. type check of the brain's request (NaN, wrong type or an exception counts as a fault)
  4. profile re-check against envelope, shape rules and ledger
  5. dwell and rate limits
  6. write through the `power_set` code path with read-back
  7. fans and EPP
  8. ledger update
- A unit test parses `zb_brain.py` and fails on any import other than `math` and on any use of `open`, `exec`, `eval`, `__import__`, `os` or `subprocess`.

### 14.3 Proven ledger (kept by the helper in every AI mode, per Setup and forced-fan setup)

"Clean" = no PROCHOT, THERMAL or VR-HOT bit, throttle counter unchanged, temperature ≤ min(trip − 2, 96).

- `sus`: the mean power of a clean hold of ≥ 600 s that ended on a plateau (temperature slope ≤ 0.2 °C/min over the last 300 s). Seed: script PL1. The script's own 90 W phase can prove 90 W passively if it plateaus.
- `burst`: highest clean 5 s average with 10 clean seconds after. Seed: script PL2.
- `burst_s[band]`: longest clean continuous time at that 5 W band. Seed for the band of the script's PL2: `τs·ln((P2s − 10)/(P2s − P1s))` (750 s today).
- A violation at pre-event power W: `sus = min(sus, W − 5)`, `burst = min(burst, W − 3)`, and that band's `burst_s` = the clean seconds before it × 0.7. Never below the seeds.
- Not re-confirmed for 30 days: −1 W per day down to the seeds.

### 14.4 What the AI may and may not touch

**May** (only in `AI auto` or a user-started session):
- PL1 / PL2 / tau of both zones
- Fan 1 `pwm1_enable`
- Fan 2 bit 0x40
- EPP from the whitelist
- running the user's script

**Never:**
- anything below the script's limits
- TCC offset, charge limit, PL4, enable or lock bits, PSys limits
- any MSR write; any new EC register
- platform profile or power-profiles-daemon; governor; turbo switch; CPU hotplug
- ZenCool (root never opens the serial port; the AI makes no blower decision)
- `systemctl`
- any program other than the user's script

### 14.5 Watchdogs

- User-forced fans: unchanged.
- AI-forced fans: release rule and backstop; hand-back on every exit; guardian on SIGKILL; GUI kills a silent helper after 15 s; systemd watchdog in background.
- Hardware: every applicable profile's full burst was simulated safe and is within the ledger, so it stays safe if all software stops. The CPU's throttle point, EC and VRM protections stay underneath.

---

## 2. Controllers and ZenCool (amended)

### 2.1 New controller

| Key | Allowed values | Applied by |
|---|---|---|
| `epp` | `performance`, `balance_performance`, `balance_power`, `power`, `default` | helper `epp_set` / `epp_restore` |

Scene apply order: `power`, `tcc`, `epp`, `hold`, then as in Amendment A. `controllers.apply()` takes an owner map and skips keys owned by `ai`.

### 2.5b ZenCool heavy-work rule (fixed, not learned; all modes; `zencool.heavy_rule`, default on)

`zb/core/zencool_rule.py`, evaluated on the sampler tick with its own two filters of package watts.

| | Condition |
|---|---|
| Heavy ON (any) | E_30 ≥ 40 W (`zencool.heavy_w`, 25–60); E_8 ≥ 60 W; VR-HOT or VR-TDC bit in the last 10 s; hottest probe ≥ 45 °C; load unknown (no sample for 10 s) |
| Heavy OFF (all, for 120 s continuous) | E_30 ≤ 30 W, E_8 ≤ 30 W, probe ≤ 42 °C |

- On entering heavy: send firmware `MAX`. It does not depend on FIX or the 75 W boost, and it persists if ZenBench dies.
- On leaving: re-send the user's selected mode (and fixed % or curve).
- While heavy, any lower setting chosen by the user, a scene, a rule or the software curve is held back and applied on leaving. The panel says "Heavy work: blower at 100 % (your setting returns when the load ends)".
- Spikes do not trigger it: 5 s at 90 W moves E_30 to about 22 W and E_8 to about 47 W.
- With the rule on, the `W` line carries E_8 instead of the instantaneous watts (`zencool.watts_filter_s` = 8; 0 restores the base behaviour), so the firmware's own 75 W boost does not jump on spikes either.
- While the last sample was ≥ 30 W the sampler stays at 2 s or faster, so the worst-case delay from idle is one 5 s tick plus the filter (about 15 s at full load). The VRM plate moves in minutes.
- Without helper watts: use `/run/zenbench/brain.json` if fresh. Otherwise CPU utilisation from `/proc/stat` (heavy at ≥ 35 % of all threads busy over 30 s or ≥ 60 % over 8 s; off at ≤ 20 % for 120 s). If nothing is readable: `MAX`.
- The AI makes no ZenCool decision. In light load the user's ZenCool setting applies. Blower duty is a model input only (§12.2).

**`zc-keeper.py` (replaces Amendment A's `zc-guardian.py`; user-side, `python3 -I`, no GTK)**
- **Guardian duty:** started by ZenBench at connect with the serial descriptor and a socket pair. When ZenBench dies it writes `MAX` if the heavy rule is on and the state was heavy or unknown, else `AUTO` (Amendment A behaviour).
- **Keeper duty** (`zencool.keep_when_closed`, default on with the rule): after ZenBench exits, cleanly or not, it keeps the descriptor (no Nano reset, no beep) and applies the rule itself every 2 s from `brain.json` or `/proc/stat`. It sends `W` lines when watts are known.
- **Handover:** a starting ZenBench finds the keeper on `$XDG_RUNTIME_DIR/zenbench/zc.sock`, receives the open descriptor (SCM_RIGHTS), and the keeper returns to guardian duty.
- With `keep_when_closed` off it exits after the guardian action.
- Optional user unit `zenbench-zc.service` starts it at login (one port open, so one firmware reset per login).

---

## 1. UI map (amended)

### 1.1 Header
Nine pages: Live, Sessions, Benchmarks, History, Mod Lab, Sensors, Control, **AI [`ai`]**, Memory.

### 1.2 Status strip: control chip (replaces the preset chip)

| State | Text |
|---|---|
| Manual | as before (`Script`, `90/75 HOLD`) |
| AI recommends | `AI · steady all-core · your script` (a dot is added when a better profile is ready) |
| AI recommends, profile applied by the user | `AI profile 92/100 (applied by you)` |
| AI auto | `AI auto · your script` / `AI auto · steady all-core 92/100` |
| Other | `AI paused` · `AI standby (battery)` · `AI learning 3/12` · `AI stopped: <reason>` (red) |

Click opens a popover: mode buttons, the current job, the recommendation with `Apply`, `Pause`, `Open AI page`.

### 1.3 Sidebar
No new group. In `AI auto` each owned group keeps its widgets insensitive and shows one lock line with `Take back`. ZENCOOL shows the heavy-rule line.

### 1.9b AI page (`ai`), 1080 × 775, no scrolling at 1440 × 900. It is for watching; nothing on it is required.

**Row 1, 40 px:** mode buttons `Manual | AI recommends | AI auto`; state chip; `Pause` (auto only); `Learn now…`; menu (`Reset learning…`, `Export…`, `Learn from my history`, `Show zenbrain import`).

**Row 2, 112 px: "Now" band**
1. "You're doing: **Steady, all cores** · 96 % sure · 4 min" (or Idle, Light use, Bursts, Steady few cores, Not sure yet).
2. "Running: **your script (75 / 90 W, normal fans)**" or "AI profile for steady all-core since 14:02" or "Applied by you: AI profile …" with `Back to my script`.
3. The recommendation line of §13.5 with `Apply`, `Save as scene…`, `Evidence…`.
4. In auto, what happens next and why:
   - "Switching when this job has been steady for 2 min (1:10 to go)"
   - "Holding: 10 min between changes (6:20 left)"
   - "Not switching: this profile is not validated yet"
   - "Back to your script after 10 quiet minutes (7:15 left)"
   - "Not switching for 30 min: <reason>"

**Row 3, 280 px**
- Left, 640 px: `AiGraph`.
  - Time −120 s … +30 s with a "now" line.
  - Temperature: actual; "forecast made 15 s earlier" (dotted); forecast for the next 20 s with a ±2σ band; target and trip lines.
  - Right axis: package W with PL1 and PL2 as step lines.
  - Toggle `CPU | VRM`.
- Right, 412 px: **Model and confidence**:
  - confidence bar (learning < 40 %, fair, proven > 75 %)
  - forecast error at 5 s and 15 s; samples
  - °C per watt by time scale
  - "what helps": Fan 1, Fan 2, blower, each with ± and helps / hurts / no effect
  - ambient-equivalent; drift vs baseline
  - `Set as baseline`
- Below it: **What limits you**: the §12.5 estimates as a sorted ladder (Thermal, VRM, VR-HOT, EC, Charger, TDC, Work knee, Proven, Your max), the smallest highlighted, with the script's 75 / 90 marked as the floor.

**Row 4, 280 px**
- Left: **Job profiles**, one row per class: status, PL1 / PL2 / burst seconds, fans, gain ± noise, evidence count, last used, `Apply`, `Save`, `Validate`.
- Under it: **Work per watt** (relative work versus watts for the selected class, with the knee) and **Learning**: pending goals with times, proven-watts history.
- Right: **Timeline** (last 200 entries; filter chips Decisions / Events / Learning).
- Right, fold **Settings**, each row a live value widget (400 ms debounce, state chip):

| Control | Default | Range |
|---|---|---|
| Switch profiles automatically (= `AI auto`) | off | |
| … also when ZenBench is closed | off | |
| Keep learning when ZenBench is closed | on (open question 1) | |
| AI may set: Fans, EPP | on, off | |
| Minimum time between changes | 10 min | 5–60 |
| Back to my script after quiet time | 10 min | 10–60, or never |
| Small upward steps during real work | off | |
| Max sustained (PL1) | 95 W | script PL1–95 |
| Max burst (PL2) | 100 W | script PL2–115 |
| Temperature target | Auto (shows the value) | or 70–96 |
| Minimum gain | 0.10 | 0–1, 0.05 |
| VRM plate limit / board limit | 50 °C / 65 °C | 40–60 / 55–75 |
| Battery help per burst / only above | 3.0 Wh / 40 % | 0.5–15 / 30–80 |

The fold also shows the fixed switching rules of §15.1 as read-only text.

**`Learn now…` dialog:** duration (30 min), load (Built-in), "Test above proven watts in 5 W steps" (on), goal list with times, pre-flight strip, `Start`. A step list like Mod Lab's shows progress.

**`Evidence…` dialog:** the rounds and A/B runs (links into History), the fan table, forecast against actual.

**Redraw rules:** page built on first show; `ai: "full"` only while it is visible; the graph redraws once per sample when mapped, from `array('f')` rings of 180 points; labels go through `setl`.

**Explanation table** (`explain.py`; a test checks every code has a template):

| Code | Text |
|---|---|
| `script_best` | Your script is the best known for this job. |
| `rec_ready` | Best known for this job: {profile}. {gain} against your script, {status}. |
| `potential` | The model suggests about {w} W could hold. A learning session can test it. |
| `wait_steady` | Switching when this job has been steady for {n} min ({left} to go). |
| `wait_dwell` | Holding: {n} min between changes ({left} left). |
| `not_validated` / `not_confident` | Not switching: this profile is not validated yet. / Not switching: forecast error is {s} °C. |
| `lockout` | Not switching for {left}: {reason}. |
| `release_wait` | Back to your script after {n} quiet minutes ({left} left). |
| `fallback` | Back to your script: {reason}. |
| `lim_thermal` | At {w} W the CPU would settle at {t} °C; the target is {tgt} °C. |
| `lim_vrm` / `lim_vrhot` | The VRM plate would reach {t} °C (limit {lim}). / VR-HOT happened at {w} W on {date}. |
| `lim_ec` | The EC throttled at {w} W at {b} % battery on {date}. |
| `lim_charger` | Above {w} W the charger cannot keep up and the battery drains. |
| `lim_tdc` | The CPU is limited by VRM current at about {w} W; more watts would not be used. |
| `lim_knee` | Beyond {w} W, 1 % more power gives less than {g} % more work. |
| `lim_proven` | {w} W is the highest power proven on this cooling so far. |
| `below_floor_event` | {event} happened at {w} W, which is below your script's limit. The AI does not go lower. |
| `session` | Learning: {goal}, round {i} of {n}. |
| `standby_battery` / `paused` / `failsafe` / `contested` | On battery: your script is in charge. / Paused. / Stopped: {reason}. / Another program keeps changing the limits; AI auto stopped. |

### 1.10 Control page
- New panel **CPU energy preference (EPP)**: four buttons, `Default`, state chip, a note that the power-profiles service may change it.
- ZenCool panel gains the heavy-rule switch, threshold, and "Keep the rule working when ZenBench is closed".

### 1.12 Settings → AI
`ai.resume_on_start`, `ai.notify_recommend`, default session load and duration, `P_base`, TI weights, reset buttons.

### 1.14 Shortcuts (AZERTY-safe)

| Keys | Action |
|---|---|
| Alt+I | AI page |
| F8 | pause / resume AI auto |
| Shift+F8 | back to my script now |

### Alerts added

| Alert | Severity |
|---|---|
| `ai_failsafe` | 2 |
| `ai_helper_stall` | 2 |
| `ai_handback_fallback` | 2 |
| `ai_contested` | 1 |
| `ai_drift` | 1 |
| `ai_background_failed` | 1 |
| `ai_fallback` | 0 |
| `ai_limit_learned` | 0 |
| `ai_session_done` | 0 |

Rule and alert metrics added: `ai_class`, `ai_conf`, `ai_profile_active`.

---

## 5. Helper (additions)

**Launch modes:** no arguments (session helper), `--background`, `--handback`. `zb_brain.py` is loaded with `importlib` from the helper's directory after the same checks as `script_check()`.

| Command | Arguments | Effect / returns |
|---|---|---|
| `read_sample` | + `ai`: `"min"` / `"full"`; + `zc`: `{t: [≤4 numbers or null, −20…125], rpm 0…20000, duty 0…100, mode, alarm 0…31, age 0…60}` (ignored whole if any part is invalid) | `data.ai`; `data.bat`, `data.ac` when the brain is on |
| `brain_get` | none | `{ok, config, ai (full), model, ledger, cls, ec, vr, charger, floor, legacy, bounds}` |
| `brain_set` | any subset of the keys below | validates the whole resulting config, rejects (never clamps), persists; `{ok, error, ai, power}` |
| `brain_pause` | `on`, `reason`: `user`, `lab`, `validate` | hand-back or resume |
| `brain_session` | `action`: `start` / `stop`; `minutes` 1–60 | opens or closes the session lease |
| `brain_round` | `pl1_w`, `pl2_w` (within envelope and ledger + step), `tau`, `fan1`, `fan2`, `epp`, `explore` (bool), `label` (≤ 32 chars) | session only |
| `brain_replay` | `rows`: ≤ 600 of `[dt, w, tpkg, busy, rpm1, rpm2, duty]`, each range-checked | model update at low weight; ≤ 2 calls per second; never touches the ledger |
| `brain_reset` | `what`: list from `model`, `limits`, `ledger`, `classes`, `all` | backs up, resets |
| `brain_export` | none | the state file content |
| `epp_set` / `epp_restore` | `name` from the whitelist / none | writes every cpufreq policy with read-back; "locked: governor is performance" on refusal |

**`brain_set` keys and bounds**

```
mode: "manual" | "advise" | "ai"
owns: subset of ["fans", "epp"]
setup: integer 0–9999
goal: {gain_min 0–1 step 0.05, t_target "auto" | 70–96 step 0.5, base_w 5–25}
limits: {max_pl1 floor…95, max_pl2 floor…115, vrm_limit_c 40–60, board_limit_c 55–75,
         assist_wh 0.5–15, assist_floor_pct 30–80, explore_real bool}
auto: {dwell_s 300–3600, release_s 600–3600 | 0 (never)}
profiles: {"bursty" | "sustained_few" | "sustained_multi":
           {id, validated: bool, main: {pl1, pl2, tau} | null, late: {pl1, pl2, tau} | null,
            fan1, fan2: "auto" | "full", epp: name | null}}
background: {observe: bool, actuate: bool}
```

Exact types; watts in 0.5 steps; profiles must pass §13.3 and §14.1 or the whole request is rejected. Rate limit 5 per second.

**Status block `data.ai`**
- `min`: `{v, mode, state, job: [class, conf], active: [kind, class], why: [code]}`
- `full` adds:
  - `job {raw, stable_s, conf}`
  - `active {kind: script|profile|user|session, id, since}`
  - `next {code, left_s}`
  - forecasts: `t`, `trip`, `tgt`, `m`, `fc` (6 × [h, °C]), `fc_v`, `sig`, `conf`, `r`
  - `est` (all §12.5 estimates), `model` (parameters with sd), `drift`, `led`, `ec`, `vr`, `chg`, `curve`
  - `fans`, `epp`, `heavy`, `sess`
  - counters: `cnt {writes, reasserts, switches_h, faults}`, `seq`

States: `off, observing, auto_script, auto_profile, standby_battery, paused, session, failsafe, contested, dormant, unavailable`.

**Other helper changes**
- `read_override()` accepts name `ai`; `power_state().override` for it is `{name: "ai", label: "AI", target, match, profile}`.
- While an AI profile is active, named presets, `power_set` and fan commands for owned fans are refused with "owned by AI"; `power_profile script` is accepted and leaves auto.
- EPP tracking: marker `/run/zenbench/epp {prev, owner, since}`; while an override is active EPP is re-read every 5 s; a value that is neither ours nor `prev` becomes the new `prev`; `run_script()` restores `prev` if a marker existed.
- Guardian and `exit_safety()`: after `fan_auto_quiet()`, if the marker is `ai` or an EPP marker exists, run `brain_handback("exit")`.
- `clk` gains per-thread effective clocks grouped by core (for TI).
- `info` gains `ai_available`, `ai_bounds`, `epps`.
- `health` gains `brain_file`, `ai_config`, `ai_state`, `pkg_temp_msr`, `foreign_controller`, `epp_writable`, `background_unit`, `master_lock`.
- Policy message adds: "observe and learn how the laptop heats up; if you turn automatic switching on, apply learned power and fan profiles within fixed bounds". Same action id.

**CLI:** `/usr/local/bin/zenbench-ai status | why` (unprivileged, reads `/run/zenbench/brain.json`).

---

## 4. Data and settings (additions)

**Schema v2** (idempotent `ALTER TABLE … ADD COLUMN`)
- `samples`: `tpkg`, `ai_cls INTEGER`, `ai_conf`, `ai_pred15`, `ai_active INTEGER` (0 script, 1 profile, 2 user-applied, 3 session), `ai_pl1`, `ai_pl2`, `ti`.
- New table `ai_profiles`: `id, created, setup_id, class, status, main_json, late_json, fan1, fan2, epp, burst_s, gain_pct, gain_ci, evidence_json, fingerprint_json, scene_id`.

**Session kinds:** `ai_learn`, `ai_round`, `ai_ab`.
- `conditions.ai = {mode, class, profile_id, conf}`
- `conditions.ai_round = {goal, pl1, pl2, tau, fan1, fan2, epp, block, explore}`

**Event kinds:** `ai_mode, ai_class` (steady class changed), `ai_recommend, ai_apply` (by user or auto), `ai_release, ai_fallback, ai_limit_learned, ai_drift, ai_session_start, ai_session_end, ai_round, ai_profile, ai_handback`.

**Validity:** "limits changed" and "fan mode changed" are not deducted for a change made by an AI profile switch; the noise group gains the profile id.

**`settings.json`** (UI and optimiser only)

| Key | Default |
|---|---|
| `ai.resume_on_start` | `true` |
| `ai.notify_recommend` | `false` |
| `ai.session_minutes` / `ai.session_load` | `30` / `"builtin"` |
| `ai.base_w` | `10` |
| `ai.ti_weights` | `{"ht": 0.3, "e": 0.7}` |
| `ai.graph` | `"cpu"` |
| `ai.reset_marks` | `{}` |
| `zencool.heavy_rule` | `true` |
| `zencool.heavy_w` | `40` |
| `zencool.watts_filter_s` | `8` |
| `zencool.keep_when_closed` | `true` |

---

## 6. Files (additions)

| File | Role |
|---|---|
| `/usr/local/lib/zenbench/zb_brain.py` | root, pure: models, estimator, estimates, classes, learners, curve, drift, auto-switch logic |
| `zenbench-helper` | brain host, `AiGate`, ledger, hand-back, locks, background mode, EPP, new commands |
| `/usr/local/lib/zenbench/zb-migrate-zenbrain` | one-shot migration |
| `/usr/local/lib/zenbench/zb-load.py` | user-side load: `--secs N [--procs K]`, or `--quantum Q --gap G --cycles C`; one JSON line per second or burst; test hook `ZENBENCH_LOAD_CMD` |
| `/usr/local/lib/zenbench/zc-keeper.py` | §2.5b |
| `zb/core/zencool_rule.py` | heavy rule |
| `zb/core/ai/client.py` | modes, status mirror, `zc` feed, stall kill, journal import |
| `zb/core/ai/profile.py` | synthesis, §13.3 checks, scene conversion |
| `zb/core/ai/optimizer.py` | blocked statistics, fan verdicts, A/B verdicts |
| `zb/core/ai/session.py` | session state machine and scheduler |
| `zb/core/ai/history.py` | seeding and replay |
| `zb/core/ai/explain.py` | templates |
| `zb/ui/pages/ai.py`, `zb/ui/widgets/ai_graph.py`, `limit_ladder.py`, `zb/ui/dialogs/learn.py`, `evidence.py` | AI page |
| `zenbench-ai.service`, `zenbench-ai.path`, `/usr/local/bin/zenbench-ai`, user unit `zenbench-zc.service` | background pieces |
| `tests/plant.py`, `tests/sim.py` (plant mode) | §7 |

No new apt packages.

---

## 7. Phases (amended)

Order: 0, 1, 2, 3, 4, 4B, 4C, **4D**, **4E**, 5, 6, 7, **8A**, **8B**. Every phase ends with `run_all.sh` green.

**Where each of the ten upgrades lands**

| Upgrade | Phase |
|---|---|
| a. Real limiter as inputs and constraints | 4D |
| b. Work per watt, curve, knee | 4D (passive), 8A (history, optional sweep) |
| c. PL1 / PL2 / tau planned separately | 4D (profile rules, synthesis), 8A (burst test) |
| d. Job classes with a profile each | 4D (classify, recommend), 8B (auto) |
| e. Charger limit | 4D |
| f. Blower duty and fans as inputs; what helps | 4D (model), 8A (A/B) |
| g. Uncertainty | 4D |
| h. Exploration only in consented sessions | 8A; `explore_real` 8B |
| i. Drift | 4D (fast), 8A (slow) |
| j. Session database | 4D (samples, events), 8A (rounds, seeding, replay) |

### Test plant

**`tests/plant.py`** (pure Python, virtual time, shared with `sim.py`): `Plant.step(dt, pl1, pl2, tau, fan1, fan2, zc_duty, demand, threads) → sensors`.

- **Limits:** power = min(demand, PL2), clamped so the tau-weighted average stays ≤ PL1 (clamp at PL1, never below); PL1 / PL2 bits; lower of the two zones.
- **Current:** `P / V` above `tdc_a` holds power at `tdc_a·V`, bit 7.
- **Thermal:** the brief's first-order form extended to the model's poles: `T = Tamb + (R_f + R_c·κ)·P + Σ R_i·E_i`. Fan 1 full multiplies the R's by 0.92; Fan 2 full by 1.03 (it hurts, as measured); `degrade` multiplies them all. Fans on auto follow a temperature curve for RPM.
- **Throttle point:** at `T ≥ TjMax − offset`, power × 0.85 per step, bit 1, throttle counter files advance.
- **Charger:** `P / 0.88 + 12` above `charger_w` puts the battery on "Discharging" with the deficit.
- **EC trip:** assist above `ec_assist_max(batt %)` or power above `ec_trip_w`: bit 0, power 12 W for 3 s.
- **VRM:** plate follows a 120 s pole with gain `rv·(1 − 0.85·duty)`; at `vrhot_c`: bit 6, power × 0.7.
- **Work:** `K·(P − 7)^0.35`, flattening above `knee_w` if set; written into the APERF counters and `sim/work_total`.
- **Outputs:** package temperature rounded to whole degrees.
- **Load generators:** `steady(W, threads)`, `bursty(on_s, off_s)`, `idle_spikes(1–5 s to 60–90 W every 20–60 s)`, `alternate(a, b, period)`.

**`sim.py` plant mode** (`sim/plant` = 1; default 0 keeps today's behaviour). Parameters from `sim/plant_json`, plus `sim/demand`, `sim/batt_pct`, `sim/plant_degrade`, `sim/timescale`. It also writes MSR 0x1B1 and 0x1A2, an `x86_pkg_temp` zone, the throttle counter files, `/proc/stat`, and `sim/zc_temps`.

### Phase 4D: AI core in `AI recommends` (no AI actuation in this phase)

**Scope**
- `zb_brain.py` without the auto-switch part
- ledger (passive), floor capture, profile acceptance checks
- single sampler
- `epp` controller and commands
- ZenCool heavy rule and filtered watts
- AI page with all panels (auto controls present but disabled with "arrives with Phase 8B")
- recommendation, `Apply`, `Save as scene…`
- control chip, alerts, schema v2
- zenbrain retirement and migration
- plant

**Tests**
- `test_brain_model.py`:
  - identification within ±10 % of the plant after 600 s of stepped load with whole-degree readings
  - 15 s forecast RMS < 1.0 °C
  - fan terms recover the plant's signs (Fan 1 helps, Fan 2 hurts) after forced-fan periods
  - the few-core term recovers κ
  - bounds respected; resume gap resets filters
- `test_brain_estimates.py`:
  - closed-form estimates match brute-force simulation within 0.5 W on 500 random states
  - margin follows σ
  - target never above min(trip − 2, 96)
  - trip moved to 90 followed within one step
- `test_brain_limits.py`:
  - EC throttle learned from pre-event power on the first event
  - PROCHOT at a charger change ignored
  - bands monotone; 14-day forgetting
  - VR-HOT context
  - charger limit within ±3 W
  - TDC knee
  - an event at or below the script's limit produces the explanation and no lower limit
- `test_brain_classes.py`:
  - each generator maps to its class
  - `idle_spikes` never leaves idle/light
  - threshold dithering (E_30 between 40 and 50 W) changes the raw class at most once per 30 s and never the steady class
  - gaps ≤ 10 s tolerated
- `test_brain_curve.py`: slopes learned from a job that visits 90 then 75 W; knee found within one bin of the plant's `knee_w`; no knee without significance.
- `test_profile_rules.py`:
  - §13.3 acceptance on 2,000 random triples
  - for every accepted `main`, simulated power ≥ the script's at every second under full demand
  - for every fallback time, cumulative work ≥ the script's at every second
  - synthesis returns "script is best" when nothing proven beats it
- `test_ai_recommend_changes_nothing.py` (helper + sim, 60 simulated minutes of mixed load in `advise`): zone files, `pwm1_enable`, EC 0x37, EPP files and `ec_writes.log` unchanged; the helper request log holds no write command; recommendations appear for the right class.
- `test_ai_helper.py`:
  - `brain_set` fuzz, ≥ 3,000 requests, config file always valid
  - profiles violating §13.3 or the ledger rejected
  - bad temperature file gives failsafe
- `test_ai_single_sampler.py`: the sampler gates of §0.
- `test_epp.py`: whitelist fuzz; read-back; refusal under a fake `performance` governor; external change tracked; restore after script.
- `test_zencool_rule.py` (fake device):
  - `idle_spikes` for 30 min gives zero mode commands
  - steady load gives `MAX` within 20 s
  - release 120 s after the load ends, and the user's mode (FIX, curve, QUIET) returns
  - no `AUTO`, `QUIET` or `FIX` line while heavy, even when the user clicks one (applied on release)
  - helper silent for 10 s gives `MAX`
  - `W` lines carry the 8 s average
- `test_migrate_zenbrain.py`: conversion; idempotent; corrupt input tolerated; originals unchanged.
- `test_ai_page.py`:
  - 1440 × 900, no scroll
  - each explanation code renders
  - recommendation text per class
  - `Apply` sends exactly `power_set`, the fan commands and `epp_set` of the profile
  - `Back to my script`; `Save as scene…` creates the expected keys
  - chip dot only after 5 steady minutes
  - no notification
  - hidden page asks `ai: "min"` and makes 0 updates
- `test_zenbrain_conflict.py`: fresh zenbrain status or a pl-tuner cgroup with processes makes `brain_set ai` fail with the reason; Health red.
- Existing tests pass unmodified, except the documented `fan2_byte_ok` change (quick fix 1).

**Acceptance (real laptop)**
- With AI on for a working day, limits, fans and EPP are never touched by it.
- The job line matches what is running (render, emulator, builds, idle).
- The blower is at 100 % within about 15 s of real load and never drops during it.
- zenbrain is disabled and its EC/VR data shows on the page.
- Overhead chip within the §0 rows.

### Phase 4E: background observer and keeper

**Scope:** `--background` (observe only), `--handback`, both locks, flag file, units, `brain.json`, CLI, journal import, read-only AI page, `zc-keeper.py`.

**Tests**
- `test_ai_background.py`:
  - READY and WATCHDOG datagrams
  - observes and learns with zero writes
  - a starting session helper makes it dormant within 1.5 s
  - SIGKILL of the session helper: background resumes within 3 s
  - flag removed: exit 0
  - hung host: no watchdog pings
  - journal lines imported once
- `test_zc_keeper.py`:
  - `kill -9` of ZenBench while heavy puts `MAX` in `zc_rx.log` within 2 s
  - while light with the rule on, the keeper keeps the port and sends `MAX` when the sim load rises
  - a restarted ZenBench receives the descriptor with no second `hello` (no reset)
  - with `keep_when_closed` off it sends the guardian line and exits
  - 0 CPU over 30 s while ZenBench is alive

**Acceptance:** close ZenBench, start a render: the blower goes to 100 %; `zenbench-ai status` names the job; reopening ZenBench does not beep the controller.

### Phase 8A: learning sessions and evidence (after 6 and 7)

**Scope:** session lease, `brain_round`, sustain and burst tests, fan A/B per class, optional curve sweep, EPP test, validation, `ai_profiles` statuses, history seeding and replay, slow drift and baseline.

**Tests**
- `test_optimizer.py`:
  - block normalisation removes a linear drift
  - "helps" and "hurts" verdicts on the plant (Fan 2 full is marked "hurts" within 3 blocks on ≥ 90 % of 200 seeds)
  - no verdict without significance
  - the three A/B verdicts
- `test_ai_session.py` (shortened):
  - no `brain_session` request is ever sent without a click on `Start` (30 simulated minutes with learning pending)
  - `brain_round` outside a lease is refused
  - the sustain test proves the plant's sustainable watts within 3 W and never steps more than 5 W above the ledger
  - the burst test records clean seconds
  - Cancel, charger loss and a guard each restore the previous state
- `test_ai_profile.py`:
  - candidate synthesised from the ledger
  - A/B with the fake benchmark gives `validated`
  - an "equivalent" result is not offered to auto
  - a drift alert marks profiles stale
- `test_history.py`: benchmark history yields curve points and fan priors; replay improves the forecast error and leaves the ledger untouched.

**Acceptance:** after one 30-minute session, the page shows for the steady all-core job a validated profile with its gain and noise, or says the script is already best. Applied by one click, a 10-minute Cinebench shows 0 thermal-throttle seconds and a score not below the script's within noise.

### Phase 8B: automatic switching

**Scope:** the auto-switch state machine in the brain, gate enforcement of §15.1, supervisor, release, lockout, `explore_real`, `late` profiles, background actuation, lock states, hand-over.

**Tests** (`test_ai_noswitch.py`, virtual time, brain + gate + plant, validated profiles supplied)

| Scenario (60 simulated minutes unless stated) | Must hold |
|---|---|
| `idle_spikes` | 0 profile changes, 0 limit writes, 0 fan commands, 0 EPP writes |
| Steady all-core 30 min from idle, then idle | exactly 1 switch at 120 ± 2 s; no other change during the load; exactly 1 release 600 s after it ends |
| Alternate all-core / few-core every 90 s | 0 switches |
| Alternate every 4 min | ≤ 1 switch per 600 s; no A → B → A within 1,800 s |
| E_30 dithering 40–50 W | ≤ 1 switch |
| Dev pattern (20 s builds every 90 s) | ≤ 1 switch; ≤ 1 fan change per fan |
| Two renders 3 min apart | 1 switch, 0 releases between them |
| Plant degraded × 1.4 mid-profile | exactly 1 fallback to the script, then no re-apply for 1,800 s; profile stale |
| Hostile brain stub asking to switch every tick | ≤ 1 change per 600 s, ≤ 4 per hour, ≤ 2 fan changes per hour per fan, nothing below 20 W, limits never below the script's |
| Any scenario | cumulative work ≥ the script-only run at every second (tolerance 0.1 %) |

More:
- `test_ai_auto_helper.py`:
  - entering auto with a manual override runs the script first
  - presets refused while a profile is active
  - Script button leaves auto
  - unplug with a profile active: script within 1.5 s; replug eligible after 5 s
  - EOF, SIGTERM, SIGKILL with a profile active: fans auto and script
  - external zone overwrite re-asserted within 1.5 s; contested after 20
  - `late` applied only after the script clamp is observed
- `test_ai_modes.py` (GUI): every row of §10.2; scenes skip owned keys; Mod Lab pauses and resumes; `Take back`; stall kill.
- `test_ai_auto_bg.py`: background applies profiles only with `actuate`; exactly one writer at any time across a session-helper start and stop.

**Acceptance:** with auto on for a working day, the timeline shows at most one switch per job and none at idle; a long render gets its profile after 2 minutes and the laptop returns to the script 10 minutes after it ends; the user cannot point to a moment where fans or speed "jumped".

---

## 8. Risks and what is deliberately not done

- **More code runs as root.** Contained by: a pure brain module, a gate that refuses all writes outside `AI auto` and sessions, strict validation, no socket.
- **"Never below the script" relies on the CPU clamping at PL1, not below it.** Checked in the plant and in the real-machine acceptance; if hardware behaves differently, the fallback rule needs a dwell at the script's PL2 first.
- **Protection events at or below the script's limits** (weak charger, low battery, pad off) are explained but not prevented. That is the price of the floor.
- **Auto-switching gives its benefit only after the entry delay.** A job shorter than 2–5 minutes runs on the script.
- **Static profiles need more margin than a live controller would** (4 °C below the throttle point). That costs a few watts against zenbrain's 97.3 °C riding (open question 4).
- **The software cannot see the cooling pad.** Per-Setup models, the drift detectors and the supervisor cover it; the CPU's own throttle point is underneath.
- **The ledger trusts what was proven then.** It decays and drops on any violation.
- **EPP belongs to the power-profiles service.** Off by default.
- **The user's script timer** may overwrite an active profile. The helper re-asserts; if it happens too often auto stops with `contested`.
- **thermald**, if active, can act through paths the brain cannot see. Health warns.
- **The keeper** holds the serial port after ZenBench exits; another program cannot open it until the keeper is stopped (user unit).
- **Without a learning session the AI may never recommend more than the script**, unless normal use happens to prove more.

**Not done**
- AI on battery
- limits below the script
- second-by-second limit control
- automatic sessions of any kind
- AI control of the blower
- load-following fan toggling by the AI
- AI writes to TCC, charge limit or platform profile
- a root-reachable socket
- the neural net; numpy
- any change to `power-profile-auto`, its service or timer, or to `pl-tuner`

**Suggested later**
- A work signal from retired instructions through the kernel's perf interface.
- Platform power (PSys) for `P_base`.
- Job names from the top application.
- Automatic Setup detection by running stored models side by side.
- A battery-efficiency AI.

---

## 9. Open questions (defaults apply if unanswered)

1. **With ZenBench closed.** zenbrain ran all the time. Default: after install the script is in charge; the background observer keeps learning (it changes nothing) once AI is turned on; it applies profiles only if auto-switching and "also when ZenBench is closed" are both ticked. Should AI start in `AI recommends` right after install when zenbrain data was migrated? Default: yes.
2. **EPP.** Add the `epp_set` write to the helper and let profiles carry an EPP value when ticked (off by default)? Default: yes. If no, EPP stays read-only.
3. **Auto-switching timings**, if ever turned on: 2–5 min steady before a switch, 10 min between changes, back to the script after 10 quiet minutes (or never). Default: as written; all three are settings.
4. **How close to the throttle point a profile may sit.** Default: 4 °C below it for profiles (they must be safe unwatched), never above 96 °C for anything. Less margin means more watts and a higher chance of touching the throttle point once.

---

## Builder's quick fixes

Independent of the merge.

**ZenBench**
1. `fan2_byte_ok`: make it asymmetric.
   - To set full, require exactly 0x8B.
   - To clear, keep the permissive check and clear only bit 0x40.
   - Read twice and require both reads equal before any write.
   - Update `tests/test_fans_clocks.py` lines 94–100: 0x9B → full is now refused; 0xDB → auto still gives 0x9B.
   - `zenbench-fan-auto.sh` stays permissive.
2. ACPI lock: take it non-blocking with a 250 ms deadline and return `None` on timeout. Today a stuck lock holder or a hung `/proc/acpi/call` read blocks the single-threaded helper, and its fan watchdog cannot fire.
3. GUI: if a fan is forced full and the helper has not answered for 15 s, kill the helper so the guardian sets auto.
4. While zenbrain is still installed: detect a fresh `/run/zenbrain/status.json`, show "zenbrain is controlling the power limits" in `pw_warn`, and pause Hold.

**zenbrain** (only if it keeps running before 4D lands)
5. Battery, pause and exit: run `/usr/local/bin/power-profile-auto` instead of `restore_safe()`; abort `learn` on charger loss.
6. Wrap `_ec` in `flock` on `/run/lock/zenbench-acpi_call.lock`, hold it across the fan 2 read and write, read back.
7. Release the boosted setup on battery and pause; only ever restore fans to auto.
8. EC/VR learning: record the highest power of the previous 5 s, not `max(P, cap)`.
9. Delete `/var/lib/zenbrain/net.json` and do not run `train`.
10. `clean_since = time.monotonic()` at start; `next(…, None)`; `emax + 1`; guard `int(None)`; atomic `status.json`.
11. Stop the service before `zenbrain learn`; add `StartLimitBurst=5`, `StartLimitIntervalSec=300` and `ExecStopPost=/usr/local/lib/zenbench/zenbench-fan-auto.sh` to the unit.
12. Run `zenbrain max 95` after each start; the 115 W idle cap is otherwise in force.

---

**Used from memory (for the main session)**
- VR-TDC limited: the TDC estimate and its explanation.
- Wants prediction, not push-until-throttle; 98 °C is the limit: P10, ledger, strict zero.
- 75 / 90 works well, bursts to 100 W, never lose performance: the floor and the default maxima.
- Set and forget, unsure about self-switching, no jumping at idle: recommend by default, §15.
- Blower always 100 % in heavy work; the probe sits on the external cooler and VR-HOT is the real signal: the heavy rule, and the plate model as a secondary signal.
- Fan 1 usually at full, Fan 2 at full lowered the score: fan evidence rule, the plant's Fan 2 penalty.
- Runs phone emulators: the "steady, few cores" class.
- No measuring tools, one probe: ambient-equivalent estimate.
- Each teardown is costly: drift alerts are informational.

**Worth remembering (from the attached files)**
- zenbrain lives at `/usr/local/bin/zenbrain` with data in `/var/lib/zenbrain`.
- A unit named `pl-tuner.service` exists on the machine (from the `Conflicts=` line of `zenbrain.service`)."}],"container":null,"stop_reason":"end_turn","stop_sequence":null,"stop_details":null,"usage":{"input_tokens":4,"cache_creation_input_tokens":464475,"cache_read_input_tokens":0,"output_tokens":81365,"output_tokens_details":{"thinking_tokens":43814},"server_tool_use":{"web_search_requests":0,"web_fetch_requests":0},"service_tier":"standard","cache_creation":{"ephemeral_1h_input_tokens":0,"ephemeral_5m_input_tokens":464475},"inference_geo":"global","iterations":[{"input_tokens":4,"output_tokens":81365,"cache_read_input_tokens":0,"cache_creation_input_tokens":464475,"cache_creation":{"ephemeral_5m_input_tokens":464475,"ephemeral_1h_input_tokens":0},"type":"message"}],"speed":"standard","fallback_credit":null},"input_transformations":[],"diagnostics":null,"context_management":null,"resumable":false},"serverClassifierRequest":"1790c244-8d7e-4fd1-ba1c-0bd5120f900a","apiBlockIndex":1,"requestId":"req_011Ch5jjyPSAJJ52yfkz7boi","requestedModel":"claude-fable-5-2","promptCacheRequested":"5m","attributionAgent":"general-purpose","attributionMcpServer":"memory","attributionMcpTool":"memory_read","type":"assistant","uuid":"58aca851-1d66-46aa-bcb7-fedababe270e","timestamp":"2026-11-16T01:41:06.477Z","advisorModel":"claude-fable-5-2","effort":"max","perTurnEffort":"max","madeBy":"model","userType":"external","entrypoint":"remote_cowork","cwd":"/home/claude/zenbench","sessionId":"ef67cedd-d6ea-5f67-8e85-b3d9de6ba020","version":"2.1.325","gitBranch":"HEAD","slug":"eventual-crunching-clarke"}
