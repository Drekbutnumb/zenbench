# ZenBench 2 spec — Amendment B: AI control (zenbrain merged into ZenBench)

Read-only planning: nothing was written, installed or run, so CPU/RAM figures are design targets, not measurements. Sections numbered 0–9 amend the same-numbered parts of the base spec and Amendment A; sections 10–14 are new. Everything not mentioned stays as specified.

Read in full:
- `/mnt/user-data/attachments/ef67cedd-d6ea-5f67-8e85-b3d9de6ba020/f1338cdf-zenbrain`
- `/mnt/user-data/attachments/ef67cedd-d6ea-5f67-8e85-b3d9de6ba020/2aeb7bad-zenbrain.service`
- `/mnt/user-data/attachments/ef67cedd-d6ea-5f67-8e85-b3d9de6ba020/b2d4c351-zencool.ino`
- `/home/claude/zenbench/docs/PLAN-zenbench2.md`
- `/home/claude/zenbench/docs/PLAN-zenbench2-amendment-A.md`
- `/home/claude/zenbench/zenbench-helper`
- `/home/claude/zenbench/zenbench.py`
- the install/uninstall/fan-auto files and `tests/`

Not available to me: the real `/usr/local/bin/power-profile-auto` and `pl-tuner.service`. I assumed the script behaves like the fake in `tests/sim.py` (AC 75/90/448, battery 15/25/56) and also resets the TCC offset to 2.

## Points needing attention before the detail

**Decisions**
1. **The brain runs inside the root helper**, not in the GUI and not as a separate always-on daemon. An optional background host (same helper binary under systemd) takes over only while no ZenBench session helper is alive. Exactly one process can actuate at any time, enforced by kernel file locks.
2. **The AI's output is a standing triple (PL1, PL2, tau)** enforced by the CPU's own RAPL hardware, adjusted at most once per second under load and not at all when idle. zenbrain's 5 Hz servo with PL1 = PL2 is dropped.
3. **Predict, don't probe.** The helper keeps a "proven watts" ledger. Outside a learning session the AI can never command more than the machine has already run cleanly. Exploration happens only in sessions, in 5 W steps.
4. **Three modes** (`Manual`, `AI advises`, `AI controls`) plus per-actuator ownership ticks (power always; fans, EPP and ZenCool optional). Learning sessions are an activity, not a mode.
5. **Split by trust.** Control and safety are root-side (helper). Search, scoring, best-profile synthesis and A/B validation are user-side and read the session database.

**Earlier rules this amendment reverses**
- "Helper is one `-I` file": a second root-owned file `zb_brain.py` is loaded lazily, only when AI or advise mode is first enabled.
- "Not done: background mode after the window closes": the GUI still quits, but an optional root service continues AI control (open question 1).
- "Helper has 0 wakeups between requests": true in Manual. In AI mode the helper self-clocks only when the GUI is not already polling fast enough.
- A new write capability: EPP (names from a whitelist) (open question 4).
- Validity deductions "limits changed" and "fan mode changed" do not apply to runs made under AI control.

**Corrections to the brief's findings**
- Finding 3 is worse than stated. At idle zenbrain's trend rule gives `cap = min(ceiling, 88 + 1.5 × headroom)` = the ceiling, so it parks PL1 = PL2 = 115 W. Every heavy load starts uncapped until the 1 Hz planner reacts. That is above Amendment A's PL1 bound (95 W) and above the charger.
- The planned `fan2_byte_ok` tightening must be asymmetric. Strict `(v & ~0x40) == 0x8B` for setting full is right. The clear-to-auto path must stay permissive, otherwise a fan stuck at full with any other bit changed could never be released. That would be a safety-path regression.
- I found more zenbrain bugs (§A.1 rows 6–24). Several matter today while both tools are installed.

## Changelog vs base spec + Amendment A

| Area | Change |
|---|---|
| Principles | New P8–P11; AI budget rows and deterministic gates |
| Modes | Top-level control mode, ownership model, hand-over rules (§10) |
| Helper | Brain host, gate, ledger, hand-back, background mode, lock handover; commands `brain_get/set/pause/session/round/reset/export`, `epp_set`, `epp_restore`; `read_sample` gains `ai` and `zc` arguments; marker name `ai` |
| Controllers | New `epp`; all controllers gain an owner (`user` or `ai`) |
| New engines | `zb_brain.py` (root), `zb/core/ai/*` (user), `zb-load.py` |
| UI | New AI page, control chip in the strip, lock lines in the sidebar, EPP panel, Settings → AI |
| Data | Schema v2: 6 sample columns, table `ai_profiles`, session kinds, event kinds |
| Install | zenbrain retired and migrated; `zenbench-ai.service` + `.path`; `/etc/zenbench`, `/var/lib/zenbench/brain` |
| Phases | New 4D (AI core), 4E (background), 8 (learning and best profile) |
| Unchanged | User script/service/timer never modified; fan safety paths; MSRs read-only; no new EC registers; Amendment A bounds |

---

## A. Findings

### A.1 zenbrain bugs (line numbers in `f1338cdf-zenbrain`)

| # | Lines | Bug | Resolved by |
|---|---|---|---|
| 1 | 106–111, 394–395, 434, 480 | On battery, pause or exit it writes the AC constants 75/90/448. `learn` also keeps its all-core load running on battery at those limits. | Hand-back always runs the user's script (§10.4); no limit constants in the brain |
| 2 | 77, 138–141, 431–434 | `found` is captured at start. After its own crash while boosted, the restart records "full" as the found state and later restores full, with no watchdog. If the fan 2 read failed at start it is never restored. EPP is taken from cpu0 only and goes stale when the power profile changes. | AI only ever releases fans to auto; EPP restore value is tracked live (§5) |
| 3 | 98–104, 222, 324 | PL1 = PL2 = cap. PL2 is 75 for the first second, then 115/115 at idle. | Separate PL1/PL2/tau (§12.5), ledger (§14.3) |
| 4 | 120–130 | No lock around `/proc/acpi/call`; fan 2 write is not read back. | All EC access goes through the helper's lock |
| 5 | 65–66, 75, 90–92, 408–412 | `StopIteration` if the zone is missing; `int(None)` crash; wrap uses `emax` not `emax + 1`; status file not atomic. | MSR 0x1B1 with fallbacks; wrap `range + 1`; atomic status |
| 6 | 424–432 | `continue` on battery or pause skips the idle counter, so a boosted setup (fans full, EPP performance) is never released until AC returns plus 30 s idle. | Unplug hand-back releases everything within one tick |
| 7 | 281–287 | EC and VR-HOT learning store `max(P, cap)`, which is normally the cap, not the power drawn before the event. The first trips teach nothing; it converges by −8 W per real EC throttle. | Pre-event window (§12.7) |
| 8 | 246, 287 | Floor 75 W clamps the learned EC cap: a trip below 75 W repeats every 30 s forever. | Floor 20 W in the envelope, 35 W default |
| 9 | 198, 254, 498 | Net is trained with the slope feature fixed at 0 but run with a non-zero slope through untrained random weights, up to ±1.5 °C per step over 10 steps. | Net dropped (§12.9) |
| 10 | 226, 295 | `clean_since = 0` against a monotonic clock: +0.1 °C target on the first hot tick after every restart. | Margin from measured error (§12.4) |
| 11 | 385, 399 | The fan setup used as model key is never re-read, so the wrong model is trained when ZenBench or the user changes fans. | Actual fan state read each tick |
| 12 | 413 vs 445–480 | `learn` and `run` are not exclusive. The daemon's 60 s save overwrites `learn` results, and two controllers write limits. | One master lock |
| 13 | 271, 299, 393 | Fixed DT assumed; the real period is DT plus work time, so slope and the "1 s" model step are mis-scaled. | Measured dt everywhere |
| 14 | 27 | Hold point 98 °C is hard-coded; wrong after Amendment A's `tcc_set`. | Trip read live |
| 15 | 40 | VR-TDC (bit 7) and IccMax (bit 8) are never read, so it is blind to this laptop's real limiter. | Limiter stack (§12.5) |
| 16 | 227–234 | `max <W>` and `pause` are forgotten on restart. | Config in `/etc/zenbench/ai.json` |
| 17 | 336–337 | Best setup = highest mean with n ≥ 2, no noise test; rounds run back to back with heat carry-over. | Blocked design with significance (§13.4) |
| 18 | 132–134 | EPP write is not verified. Under the `performance` governor it fails, so two "different" setups are identical. | Read-back; setup marked unavailable |
| 19 | service 12–14 | A start-up crash restarts every 5 s forever and runs the user's script each time. A watchdog kill leaves fans as they were. | Start limit; hand-back also sets fans auto |
| 20 | 389, 405 | Log file opened once per start, never rotated or pruned. | No root logs; recorder + bounded journal |
| 21 | 278–282 | Shared debounce drops a VR-HOT that follows a thermal event within 1 s. | Separate event edges |
| 22 | 458 | `--cmd` runs a shell string as root. | Loads always run as the user |
| 23 | 75, 89–95 | Energy baseline goes stale across pause, battery and suspend, feeding a false power sample to the model. | Gap detection resets filters |
| 24 | 368–373 | Control file is read then removed (a command can be lost). | No control file |

### A.2 Contradictions and their resolution

| Contradiction | Resolution |
|---|---|
| Both write RAPL limits; zenbrain's `last` cache hides external writes | One owner per controller. The brain reads both zones every tick and re-asserts on mismatch. GUI `power_logic` does nothing while the marker is `ai`. |
| Both drive fans | Helper tracks `full_user[n]` and `full_ai[n]` separately. The existing watchdog, guardian, EOF and exit paths cover both. |
| Two root loops read the same sensors | One sampler in the helper feeds both the GUI reply and the brain (§11.3). |
| Script button vs zenbrain overwrite | In AI mode the Script button means "leave AI and restore script defaults". |
| `ExecStopPost` script run resets the TCC offset | Hand-back re-applies a user TCC override after the script, except on charger change (Amendment A rule). |
| `Conflicts=pl-tuner.service` | Background unit keeps `Conflicts=zenbrain.service pl-tuner.service`. Session mode refuses AI while either is running. Neither is ever modified. |
| zenbrain hard-codes 75/90/448 and 98 °C | Brain holds no script values. Seeds are read from the zones after the script runs; trip is read live. |
| P_MAX 115 as PL1 vs helper bound 95 | AI uses the Amendment A bounds: PL1 ≤ 95, PL2 ≤ 115. Defaults 90 / 100. |
| Root CSV logs vs session DB | Brain fields go into the recorder's samples and events. |
| `learn --cmd` vs ZenBench benchmarks | Learning sessions use ZenBench's benchmark, cooldown, validity and noise machinery. |
| Validity "limits changed" −25 | Not applied under AI; the noise group gains the AI profile key. |
| Sweep "best" allows THERMAL < 2 % | Sweep unchanged. The AI's own criterion is strict zero. |
| Package temperature only | CPU package, board and VRM plate models; VR-TDC and VR-HOT bits; charger and EC learning (§12). |

---

## 0. Principles and budgets (additions)

**P8. One master.** Every controller has exactly one owner at a time. Ownership changes go through one hand-over function. No engine writes a controller it does not own.

**P9. The brain proposes, the gate disposes.** `zb_brain.py` is pure computation: no file, process or network access. Everything it asks for passes the helper's gate (§14), which holds the fixed envelope.

**P10. Predict, don't probe.** No push-until-throttle. Margins come from measured prediction error. Power above the proven ledger is reachable only in a learning session.

**P11. Zero cost when off.** In Manual the brain module is not imported and the helper loop is unchanged.

**Budgets (added rows, % of one core)**

| State | Helper extra | GUI extra |
|---|---|---|
| Manual | 0 (module not loaded) | 0 |
| AI or advise, idle, hidden | ≤ 0.02 % (one step per 5 s) | ≤ 0.01 % (chip text only) |
| AI under load, hidden | ≤ 0.05 % (1 Hz step + ≤ 16 file ops) | ≤ 0.01 % |
| AI page visible | as above | ≤ 1.5 % (one graph, ≤ 30 labels) |
| Background host active | ≤ 0.08 % total; dormant ≤ 0.005 % (one lock probe per 2 s) | n/a |

- Brain step: target ≤ 0.2 ms in CPython (≈ 0.02 % of a core at 1 Hz). No numpy. Brain RAM ≤ 1.5 MB.
- Limit writes: ≤ 2 write-sets/s while a transient is in progress, 0 at steady state.
- Disk: `state.json` ≤ 1 write per 300 s and on exit; the journal is appended only on decision changes (≤ 1 per 10 s); `/run/zenbench/brain.json` (tmpfs) every 5 s.

**New deterministic gates**
- `zb_brain` absent from the helper's `sys.modules` in Manual.
- `energy_uj` reads per second in AI mode with the GUI polling at 1 s: exactly 1.
- Internal helper timer wakeups while the GUI polls at ≤ the brain period: 0.
- Limit write-sets in 60 s of steady load after convergence: 0.
- `brain_set` requests while no AI control is touched: 0.
- AI page hidden: 0 label updates and 0 draws for it.

---

## 10. Control modes and ownership

### 10.1 Modes

| Mode | Brain | Actuation | Learns |
|---|---|---|---|
| `Manual` (default) | not loaded | user, scenes, rules, policies (base spec + A) | nothing |
| `AI advises` | observes | none; shows what it would set, with `Apply suggestion` | models, limits, ledger (from normal use) |
| `AI controls` | controls owned actuators | brain through the gate | everything |

**Partial modes: yes, as ownership ticks, not extra modes.** In `AI controls`: Power is always owned. `Fans`, `ZenCool` and `EPP` are separate ticks (defaults: Fans on, ZenCool on, EPP off). This covers "AI owns power, I own fans".

**Learning session:** an activity started with `Learn now…` from any mode. It takes a temporary lease on the actuators it needs and restores the previous mode and state at the end.

AI actuation is charger-only, like zenbrain. On battery the AI is in standby and the user's script is in charge.

### 10.2 What is locked

| Control | Manual / advises | AI controls, owned | AI controls, not owned |
|---|---|---|---|
| Power presets, Custom PL, `More ▾` | active | insensitive, line "AI: 86 / 98 W, tau 28 s" | n/a |
| `Script (default)` button | as today | active: leaves AI (→ Manual), runs the script | n/a |
| Hold checkbox | active | insensitive for power (the brain re-asserts itself); TCC hold still follows it | n/a |
| Throttle point (TCC) | active | active: always user-owned; the brain reads the new trip within 5 s | |
| Fan buttons, fan Policy | active | insensitive, line "AI: Fan 1 full (load) · Fan 2 auto"; GUI fan-policy engine suspended | active |
| Benchmark "Fan full" | active | disabled with tooltip | active |
| ZenCool mode, fixed %, curves | active | insensitive; software-curve engine suspended; probe names, Reconnect, Rescan stay active | active |
| EPP panel | active | insensitive | active |
| Charge limit | active | active (never AI) | |
| Undo | active | entries for owned keys removed and not created | |
| `All defaults` | active | confirm dialog "Leave AI and restore defaults?" | |

### 10.3 Scenes, rules, automation, benchmarks, Mod Lab

- **Scenes** apply normally, but keys owned by the AI are skipped and named in the toast ("power, fan1: owned by AI, skipped"). The toast has a `Switch to Manual and apply all` action.
- **Rules** evaluate as before. Actions on AI-owned keys are suppressed; the rule row shows "power part ignored: AI".
- **Automation triggers** (startup, plug, unplug, benchmark, session scenes) use the same filter. The unplug fallback is done by the helper in AI mode (§10.5).
- **Benchmarks** run under AI control unchanged. `conditions.ai` is recorded.
- **Mod Lab and sweep** need static limits. Starting one in AI mode pauses the AI (`brain_pause`, reason `lab`), runs, then resumes. The step list shows "AI paused for this run".
- **Advise mode** locks nothing. `Apply suggestion` sends the suggested static values through the normal Manual path (`power_set` with Hold).

### 10.4 Hand-over (one function, no stale caches)

**Manual → AI controls**
1. GUI cancels pending live-edit debounces, suspends fan policy and software curve for owned keys, clears undo entries for owned keys.
2. GUI sends `brain_set {mode: "ai", …}`.
3. Helper checks preconditions and refuses with a reason if any fails:
   - charger online
   - `script_check()` passes
   - package temperature and TjMax readable
   - both zones readable
   - no foreign controller: `/run/zenbrain/status.json` newer than 5 s, or processes in `system.slice/pl-tuner.service` or `system.slice/zenbrain.service`
4. Helper loads the brain and its state, and replaces any manual override marker with `{"name": "ai", "since", "ac": true}`. It starts from the current zone values; no script run at take-over. User-forced fans of an owned fan move from `full_user` to `full_ai`.
5. First tick within 100 ms applies the standing triple (§12.5). The reply carries the full status; the GUI locks controls and logs `ai_mode`.

**AI controls → Manual or advises** (also Pause, failsafe and every exit path): `brain_handback(reason)`:
1. Fans the AI forced go to auto.
2. EPP goes back to the tracked external value (§5).
3. If the marker is `ai`: remember a user TCC override if one exists, run the user's script (same checked `run_script()`), then re-apply the user's TCC override. The TCC step is skipped when the reason is `unplug` (Amendment A: a charger change drops overrides).
4. If the script cannot run: on AC write the zone values captured at take-over; on battery write 25 / 35 W, tau 28 (Amendment A battery bounds). Raise alert `ai_handback_fallback`.
5. Save state, write a journal line, clear the marker.

After hand-back the GUI unlocks controls, resumes its policy engines on the next tick, and applies the `ai.on_leave` scene if one is set (default: none, plain defaults).

The brain never trusts a cached "last written" value. Each tick it compares both zones with its target and re-asserts on mismatch (≤ 1 per second). 20 re-asserts in 5 minutes means something else keeps writing: state `contested`, hand-back, alert.

### 10.5 Lifecycle

| Event | What happens |
|---|---|
| Charger unplugged | Helper sees it on its own tick (≤ 1 s): hand-back with reason `unplug` (fans auto, script runs, TCC override dropped), state `standby_battery`. The GUI's own unplug fallback is skipped when the marker is `ai`. |
| Charger plugged | Wait 5 s (PROCHOT blips within ±5 s of a charger change are ignored for learning), then resume control. |
| Window closed | GUI quits as today; helper sees EOF and hands back (script runs). If background AI is on, the background host resumes within 2 s. The stored mode is not changed. |
| GUI crash | Same as close (EOF). |
| Helper killed (SIGKILL) | Guardian child: fans auto, and if the marker is `ai` it runs the script and restores EPP from its marker. |
| Helper hung | GUI kills the helper after 15 s without a reply while AI is on; the guardian then acts. Alert `ai_helper_stall`. |
| Background host hung or crashed | systemd watchdog (20 s) kills it; `ExecStopPost` hands back; restart up to 5 times in 300 s. |
| Suspend / resume | Detected by `CLOCK_BOOTTIME − CLOCK_MONOTONIC` jumping more than 2 s. Filters re-seeded from current readings, no learning for 30 s, limits re-verified, PL2 held at PL1 for 5 s. |
| Reboot | Learned state persists in `/var/lib/zenbench/brain/`. With background AI on, control starts at boot after the user's script service. Otherwise nothing runs until ZenBench starts; ZenBench restores the last mode if `ai.resume_on_start` is on (default on). |
| Bad sensors, limits that do not stick, brain faults | `failsafe`: hand-back, alert, AI stays off until the user resumes. |

---

## 11. Architecture

### 11.1 Where the brain runs

| Option | Verdict |
|---|---|
| In the GUI sending `power_set` | No. The control loop would stall whenever GTK is busy, die with any GUI crash, and take decisions in an unprivileged process. `power_set` is rate-limited for human input. Nothing could run with the window closed. |
| Separate always-on daemon the GUI talks to | No. Two root processes while the GUI is open, so either duplicate reads or a sample-sharing protocol. A user-reachable socket would bypass the polkit prompt. |
| **Inside the root helper (chosen)** | One root loop. Status rides on the `read_sample` reply. Edits apply on the next tick. No socket. The polkit model is unchanged. |

**"AI keeps working when the window is closed": a setting, default off** (open question 1). The same helper binary runs as `zenbench-helper --background` under systemd. It takes no commands from anyone: it reads the root-owned config that only the polkit-authorised session helper can write. It keeps zenbrain's systemd watchdog.

### 11.2 One master, by locks

Two `flock` files in `/run/zenbench/` (released by the kernel on any death, so nothing can go stale):
- `session.lock`: held for its whole life by a session helper (the one the GUI starts through pkexec).
- `master.lock`: held by whichever process may actuate.

Session helper at start: take `session.lock`, then `master.lock` (retry every 50 ms for up to 3 s; after that send SIGTERM to the holder's PID stored in the file, then SIGKILL after 2 s).

Background host:
- While active, each tick it probes `session.lock` non-blocking. If the probe fails a session helper exists: save state, release `master.lock`, go dormant. It does **not** run the script here; the session helper takes over within a tick.
- While dormant it probes every 2 s and pings the systemd watchdog. When the probe succeeds it re-reads config and state and resumes.
- It exits 0 when the flag file `/etc/zenbench/ai.background` is gone.

Every master exit hands back to the script. A background resume therefore always starts from script values.

### 11.3 One sampling loop

- The helper has one `sample_core()`. Per tick it reads:
  - `energy_uj`
  - MSR 0x1B1 (package temperature)
  - MSR 0x64F
  - `cpu0/thermal_throttle/package_throttle_count`
  - AC online
  - battery status and `power_now`
  - both zones (6 files)
  - `pwm1_enable`

  Total ≤ 16 file operations. Slow items come from the existing 5 s cache: EC CPU and board temperature, fan RPMs, EC 0x37, battery %, TjMax and TCC offset, EPP. `/proc/stat` is read only above 20 W (busy-thread count, no per-CPU MSR reads at idle).
- The helper pins itself to the highest-numbered E-core and reads package-scope MSRs through that CPU's device, so no other core is woken.
- A GUI `read_sample` and the brain share this sample. If a brain sample younger than 0.3 s exists the GUI gets it (plus the extra `full`-level fields); otherwise the GUI's request performs the sample and the brain steps on it.
- Brain period: 1 s when package power ≥ 25 W, temperature ≥ 75 °C or any limit bit was set in the last 10 s. 0.5 s when within 3 °C of the target. 5 s otherwise.
- Helper `select` timeout: `last GUI sample + 1.5 × brain period`. While the GUI polls fast enough, the internal timer never fires.
- When the brain is on, the sample also carries `bat {status, w, pct}` and `ac`; the GUI uses these instead of its own reads.
- With no session helper (auth cancelled or background only) the GUI reads `/run/zenbench/brain.json` (world-readable, written every 5 s by whichever host is master) and shows the AI page read-only.

### 11.4 IPC

No new channel. Additions to the existing JSON-lines protocol are in §5. ZenCool readings travel GUI → helper as an optional `zc` field of `read_sample`. They are advisory: validated, age-limited, and only able to lower power.

### 11.5 Storage

| Path | Owner | Content |
|---|---|---|
| `/etc/zenbench/ai.json` | root 0644 | The only copy of the control config (mode, ownership, objective, limits, profile, setup, background). Written atomically by the session helper after validation; validated again on every load. |
| `/etc/zenbench/ai.background` | root | Empty flag; exists only while `background` is true and mode is `ai`. Triggers the path unit. |
| `/var/lib/zenbench/brain/state.json` | root 0644 | Learned state (§12.8). Atomic write with fsync; last 3 backups kept on reset. |
| `/var/lib/zenbench/brain/journal.jsonl` | root 0644 | Decision and event lines `{seq, t, kind, code, args}`; ≤ 256 KB, one rotation. The GUI imports new lines into its `events` table (key `ai_journal_seq` in `meta`). |
| `/var/lib/zenbench/brain/legacy/` | root | Copy of zenbrain's unit file and state. |
| `/run/zenbench/brain.json` | root 0644 | Current status for the CLI and the read-only GUI view. |
| `/run/zenbench/override` | root | Gains name `ai`. |
| `/run/zenbench/epp` | root | EPP restore marker. |

### 11.6 Retiring zenbrain

`install.sh`, only if `/etc/systemd/system/zenbrain.service` or `/var/lib/zenbrain` exists:
1. `systemctl disable --now zenbrain.service` (its own `ExecStopPost` runs the user's script). Not masked, not deleted.
2. Run `zenbench-fan-auto.sh` (zenbrain may leave a fan at full).
3. Run `zb-migrate-zenbrain` (root, `python3 -I`, idempotent, originals untouched):

   | Source | Destination |
   |---|---|
   | per-setup `th = [a, g, f, c]` | prior mean of the new model for that fan setup: `R_f = f`, `R_30 = g/(1−a) − f`, `T0 = c/(1−a)`, other terms at prior; covariance at prior |
   | `ec`, `trip` | EC table, with their timestamps |
   | `vr` | VR-HOT record, context `none` |
   | `sus` | ledger seed `clamp(sus − 5, script PL1, 90)` per fan setup |
   | `arms`, `best` | written to `legacy/arms.json`; the GUI shows them as a prior ("zenbrain preferred …"), not as evidence |
   | `target`, `net.json` | not used; listed in the migration report |
   | `log-*.csv` | replayed through the new estimator (newest 200,000 rows; pairs exactly 1 s apart, same fan setup, no flags), then copied to `~/zenbench-legacy/zenbrain/` owned by the installing user |

4. Print what was done and the line to remove the old binary by hand.

`uninstall.sh` additions:
- `systemctl disable --now zenbench-ai.path zenbench-ai.service`
- run `zenbench-helper --handback`
- remove the units and `/etc/zenbench`
- keep `/var/lib/zenbench/brain` and say so

zenbrain is not re-enabled.

Feature parity with zenbrain:

| zenbrain | Now |
|---|---|
| `run` (service) | background host |
| `learn [N]` | `Learn now…` |
| `learn --cmd` | custom workload in a session (as the user) |
| `train` | dropped (§12.9) |
| `status`, `why` | AI page; `zenbench-ai status` / `why` |
| `pause`, `resume`, `max` | AI page (persisted) |

### 11.7 Background units

```
# /etc/systemd/system/zenbench-ai.path
[Unit]
Description=Start the ZenBench AI controller when background AI is enabled
[Path]
PathExists=/etc/zenbench/ai.background
[Install]
WantedBy=paths.target

# /etc/systemd/system/zenbench-ai.service   (no [Install]: started only by the path unit)
[Unit]
Description=ZenBench AI power/cooling controller (background, charger only)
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

- The service is deliberately not enabled at boot on its own: an unconditional start would stop `pl-tuner.service` through `Conflicts=` even with background AI off.
- No sandboxing options: `ExecStopPost` runs the user's script and must not change how it behaves.
- The host sends `READY=1` before anything else and `WATCHDOG=1` on every tick or dormant probe.
- `--handback` = `fan_auto_quiet()` plus `brain_handback("stop")` driven only by the marker files.

---

## 12. The brain (root side, `zb_brain.py`)

Pure functions and one `Brain` class. `step(sample, cfg) → requests + status`. Imports: `math` only. Time, sensors and config are passed in.

### 12.1 Inputs per step

`dt` (measured, valid 0.4–10 s), package watts `P` (energy delta, wrap = range + 1), package temperature `T` (integer °C), trip = TjMax − TCC offset, 0x64F bits, throttle-count delta, AC, battery status / watts / %, actual fan states, both zones, board temperature and RPMs (5 s), busy-thread count, the optional `zc` block.

### 12.2 Thermal models (linear in parameters, physically readable)

Four input filters shared by all models: `E_τ ← a·E_τ + (1 − a)·P`, `a = exp(−dt/τ)`, τ ∈ {8, 30, 120, 480} s.

**CPU package, one parameter set per actual fan setup** (`auto|auto`, `full|auto`, `auto|full`, `full|full`):

`T̂ = T0 + R_f·P + R_8·E_8 + R_30·E_30 + R_120·E_120 + R_480·E_480`

| Parameter | Prior mean | Prior sd | Bounds |
|---|---|---|---|
| T0 (°C) | 35 | 10 | 10–70 |
| R_f (°C/W) | 0.12 | 0.06 | 0.02–0.40 |
| R_8 | 0.08 | 0.08 | 0–0.8 |
| R_30 | 0.35 | 0.20 | 0–0.8 |
| R_120 | 0.08 | 0.10 | 0–0.8 |
| R_480 | 0.04 | 0.08 | 0–0.8 |

- The prior sum is 0.67 °C/W, zenbrain's prior. zenbrain's model is the special case with only `R_f` and one pole.
- Constraint: `R_tot = R_f + ΣR_i` stays within 0.2–1.5 °C/W (zenbrain's validity band).
- A new fan setup starts from the nearest learned one with prior covariance.
- Why this form: no temperature term on the right-hand side, so the 1 °C sensor steps do not bias it. Slow heat soak is modelled, not left to a correction term. Every number has a meaning (°C per watt at a time scale).

**Board:** `T̂_b = b0 + b1·E_120 + b2·E_480`. Priors 35 / 0.10 / 0.10; updated every 5 s. `b0` is the ambient proxy shown as "ambient-equivalent".

**VRM plate** (only with a valid ZenCool probe): `T̂_v = v0 + (v1·(1 − s) + v2·s)·E_120`, where `s` = 30 s average of blower duty / 100. Priors `v0` 28, `v1` 0.18, `v2` 0.03 (from the user's 42 °C without and 30 °C with the blower at about 85 W).

### 12.3 Estimator

Recursive least squares in Kalman form, per model. With regressors `x` (watt terms divided by 100), covariance `C`, measurement noise `r = 0.12` (0.35² °C²):

`e = T − xᵀθ` · `K = C·x / (xᵀC·x + r)` · `θ ← θ + K·e` · `C ← C − K·xᵀC + Q`

Then symmetrise, clip each diagonal entry to 4 × its prior variance, and project θ onto the bounds.

- `Q`: T0 gets `0.0004·dt` (ambient drift); each R gets `4e-4` (scaled units) per update.
- Update only when all hold:
  - 0.4 ≤ dt ≤ 2.5 s
  - not within 5 s of a resume or charger change
  - EC-PROCHOT not active
  - |e| ≤ 8 °C (else count a glitch)
  - there is information: |P − E_8| > 2 W, or the temperature changed in the last 3 s, or it is the 10th skipped tick
- Residuals: `r_fast` (10 s low-pass of `e`) and `r_slow` (60 s), both clamped to ±6 °C. They make every forecast offset-free even with wrong parameters.
- Forecast check: each tick store the forecast for +5 s and +15 s assuming power stays as it is. When the time comes, score it only if power stayed within ±5 %. `σ_5` and `σ_15` are running RMS errors over about 60 checks (initial 2.0 and 3.0 °C).
- Confidence shown to the user: `conf = clamp(1 − σ_15/3, 0, 1) × min(1, n/300)`.

### 12.4 Temperature limit (uncertainty-aware, never learned upward by probing)

`m_T = clamp(1.0 + 2·σ_15 + m_evt, 2.0, 8.0)` · `T_lim = min(trip − m_T, 96.0, user target if fixed)`

- `m_evt`: +0.5 °C per thermal-throttle event (THERMAL bit or throttle counter advanced), capped at 3.0, halved every 12 h of loaded time.
- An unproven model (σ_15 = 3) gives a 7 °C margin (limit 91 °C). A proven one (σ_15 ≈ 0.4) gives 2 °C (limit 96 °C).
- zenbrain's 94–97.3 creep is gone. 96.0 was zenbrain's starting target and is now the fixed maximum.

### 12.5 Planner: a limiter stack in closed form

For constant power `P` the forecast at horizon `h` is affine: `T̂(h) = α_h + β_h·P`, with

`α_h = T0 + r_fast + Σ R_i·exp(−h/τ_i)·E_i` · `β_h = R_f + Σ R_i·(1 − exp(−h/τ_i))`

No bisection is needed (zenbrain ran 120 model evaluations per plan).

| Cap | Formula | Applies to |
|---|---|---|
| Thermal sustained | `(T_lim − T0 − r_slow) / R_tot` | PL1 |
| Thermal burst | `min over h ∈ {1,2,4,8,12,20} s of (T_lim − α_h)/β_h` | PL2 |
| VRM plate | same two forms on the plate model against `vrm_limit`; `s` = 1.0 if the AI owns ZenCool, else current | PL1, PL2 |
| VR-HOT memory | recorded pre-event watts − 3, for 14 days, per blower context (§12.7) | PL1, PL2 |
| EC trip | table by battery band (§12.7) | PL2 (and PL1 if lower) |
| Charger | `W_assist0 − 2` (§12.7) | PL1 always; PL2 when assist is not allowed or the budget is used |
| Battery floor | below 20 %: `W_assist0 − 2`, or the script PL1 if unknown | PL1, PL2 |
| Board | while board ≥ limit: −1 W per 5 s; released +1 W per 5 s below limit − 3 | PL1 |
| VR-TDC / IccMax knee | bit 7 or 8 active ≥ 50 % of the last 10 s and PL1 bit < 10 %: `E_8 + 3`; released 30 s after the bit clears | PL1, PL2 |
| Efficiency | `eff_cap_w` from the profile; PL2 gets +15 W outside sustained load | PL1, PL2 |
| User | `max_pl1`, `max_pl2`, `floor_pl1` | both |
| Proven (gate) | ledger + step (§14.3) | both |

`PL1* = max(floor, min of the PL1 caps)` · `PL2* = max(PL1*, min of the PL2 caps, capped at PL1* + pl2_over)`

The smallest cap is the **binding constraint** and becomes the explanation shown to the user.

**tau** (hardware deadman; if the software stalls the CPU itself falls back to PL1):
- `t_cold` = first `h` in 1…300 s at which the cold-start forecast at PL2 reaches `T_lim`.
- `t_hw(τ) = τ·ln((PL2 − 10)/(PL2 − PL1))`.
- Pick the largest τ ∈ {8, 16, 28, 56} with `t_hw ≤ 0.8·t_cold`; 28 if PL2 − PL1 < 1 W.
- Recompute only when the standing values move ≥ 3 W, or every 10 min.

Under sustained load PL2 glides down to PL1 as the filters fill, and both settle at the sustainable watts. At idle the triple is static and nothing is written.

Write hysteresis:
- Raise PL1 only for a change ≥ 1 W, PL2 ≥ 2 W.
- Any decrease ≥ 0.5 W goes at once.
- At idle the thresholds are 3 and 5 W.

### 12.6 Workload class and per-class policy

| Class | Rule (reuses the filters) | Policy |
|---|---|---|
| `idle` | E_120 < 15 W and E_8 < 20 W for 30 s | standing triple, fans auto, 5 s period |
| `sustained_multi` | E_30 ≥ 0.85 × PL1, or a PL1/PL2/THERMAL/TDC bit in ≥ 50 % of the last 30 s; busy threads ≥ 10; for 5 s | full stack, efficiency cap, fan rule, sustained EPP, blower boost |
| `sustained_few` | same with busy threads ≤ 9 | same, without the efficiency cap (limits rarely bind) |
| `bursty` | everything else, after 10 s | standing triple with burst, fan rule, bursty EPP |

**Fan values for the AI:** `auto` or `load`, never permanent full. `load` uses the same thresholds as Amendment A's shipped Fan 1 policy, with package temperature in place of EC temperature:
- full at ≥ 80 °C or ≥ 45 W for 5 s
- auto at ≤ 70 °C and ≤ 30 W for 30 s
- minimum on 30 s, minimum off 10 s

A user who wants a fan always at full unticks Fans and sets it by hand.

**ZenCool request** (carried out by the GUI, at most one mode change per 10 s):
- `MAX` while sustained, or ≥ 60 W, or plate ≥ 45 °C (minimum 60 s).
- Otherwise firmware `AUTO`.
- For Balanced, the software curve "VRM default".
- For Quiet and Efficiency, curve "AI quiet" (§13.5).

### 12.7 Learned limits

**EC trip, by battery band (10 bands)**
- An EC-PROCHOT edge counts when the package is ≥ 3 °C below trip and no charger change happened within ±5 s.
- Record the highest 3 s average power of the previous 5 s (not the cap), the assist watts, and the cause: `power` if the battery was discharging on AC beforehand, `thermal` if the board was ≥ limit, else `unknown`.
- `power` or `unknown`: cap = recorded − 8 W at once.
- Recovery: +1 W per minute of limited operation without an event, up to recorded − 3.
- Forgotten after 14 days.
- Monotone across bands: a lower battery level never gets a higher cap.
- Pre-emptive: assist ≥ 85 % of the recorded assist drops 5 W.

**VR-HOT**
- On bit 6: record pre-event watts, estimated amps, plate temperature, and blower context (`none`, `weak` < 60 % duty, `strong`).
- Cap = recorded − 3 W for 14 days in that context and all weaker ones.

**Charger limit** (zenbrain logged battery drain but never used it)
- A sample is "assist" when AC is online and the battery discharges ≥ 1.0 W for 3 samples.
- Fit `assist = k·(P − W_assist0)` by least squares, with `k` in 0.8–1.6.
- Bracket the result between the highest 10 s power seen without assist (−2) and the lowest power seen with assist (+2).
- The USB-C contract watts, where the kernel exposes them, are shown as "expected ≈ 0.88 × (0.95 × contract − 12) W" until observed.

Assist policy:

| Policy | Rule |
|---|---|
| `never` | Both limits stay below `W_assist0 − 2`. |
| `bursts` (default) | PL1 stays below. PL2 may exceed it while assist energy in the rolling 30 min is under the budget (default 3 Wh) and battery ≥ floor (default 40 %). |
| `allow` | PL1 may exceed it too, under the same budget and floor. |

**Drift**
- Fast: against a frozen baseline copy of the model, a jump of ≥ 3 °C within 60 s at steady power (E_30 change ≤ 5 W) raises `ai_drift` ("running hotter than this setup's baseline: pad off, vent blocked or fan problem?") and adds 1.5 °C margin while it lasts. Room temperature changes are too slow to trigger it.
- Slow (Phase 8): a daily fingerprint (`R_tot`, `T0`, samples). A 7-day median more than 8 % above baseline on 3 qualifying days raises "thermal resistance up N % since <date>". Informational only.

### 12.8 State file

```
{"version": 1, "saved": epoch,
 "setups": {"<id>": {"arms": {"full|auto": {"theta":[6], "cov":[21], "n":int, "sig5":f, "sig15":f}},
                     "board": {...}, "vrm": {...},
                     "ledger": {"full|auto": {"sus":W, "burst":W, "t_sus":epoch, "t_burst":epoch}},
                     "baseline": {...}|null, "daily": [[day, rtot, t0, n], … ≤ 60]}},
 "ec": {"0".."9": {"w","assist","cause","t","n"}},
 "vr": {"none|weak|strong": {"w","amps","plate","t","n"}},
 "charger": {"k","w0","no_assist_max","assist_min","contract_w","n","t"},
 "m_evt": f, "seeds": {"pl1","pl2","tau","t"},
 "stats": {"thermal_events","ec_events","vr_events","hours_ai"}}
```

- At most 8 setups (least recently used dropped).
- Models and ledger are per ZenBench Setup (the existing Setup dropdown), so "pad on" and "pad off" never share a model. EC, VR and charger tables are global.
- On load, every field is type- and range-checked. A bad part falls back to priors with a journal line. Files over 256 KB are rejected.

### 12.9 zenbrain's mechanisms, evaluated

| Mechanism | Verdict | Replaced by |
|---|---|---|
| One-pole model + RLS per fan setup | Right idea. Too few poles; biased by the stepped sensor on the right-hand side; accepted on 1-step error only. | Fixed-pole model, priors, residuals, multi-step error (§12.2–12.3) |
| 10 s bisection planner, PL1 = PL2 | Single constraint, removes burst headroom, expensive. | Closed-form limiter stack, PL1/PL2/tau (§12.5) |
| Sustainable-watts trend rule | An integral push toward the limit. | Dropped; residual feedback and the ledger cover it |
| Target creep 94–97.3 | Probes into throttling. | Margin from measured error (§12.4) |
| EC trip per battery decile | Good hypothesis, wrong data (bugs 7, 8), no cause. | §12.7 |
| VR-HOT watt memory | Static and context-free. | Context + plate model (§12.5, §12.7) |
| UCB over 8 setups | Confounded by heat carry-over; the EPP half is meaningless under full load; no noise test. | User-side blocked search (§13.4) |
| 8-16-1 net | Drop: train/serve bug, opaque, numpy in a root process. Its job is done by the slow poles and the residual. | — |
| Fast guard on raw slope | Fires on single 1 °C steps. | Level-based gate guard (§14.2) |

---

## 13. Goal, objectives and the profile search (user side)

### 13.1 Work signal

1. **Counted work** when the load can report it: `zb-load` (hashes per second, live), or a benchmark score at the end.
2. **Throughput index (TI)** otherwise, from the clocks ZenBench already reads: for each P-core `max(eff_a, eff_b) + 0.3·min(eff_a, eff_b)` over its two threads, plus `0.7 × Σ` E-core effective MHz, divided by 1000. Helper `clk` gains per-thread effective clocks grouped by core for this. Weights live in `ai.ti_weights`.

Power in the score is `P_total = package W + P_base`, with `P_base` = 10 W default (5–25) for the rest of the laptop.

### 13.2 The goal, precisely

For each Setup and workload class, find the profile that maximises

`J = ln(perf) − ε_min·ln(P_total) − λ·NoiseIndex`

subject to hard constraints over the measurement window:
- thermal-throttle seconds = 0 and throttle counter unchanged
- EC-PROCHOT = 0
- VR-HOT = 0
- battery assist within the chosen policy
- VRM plate and board under their limits
- for Quiet: perf ≥ floor × the Performance profile's perf

A round that violates any is scored as failed.

- `ε_min` reads as: "stop adding watts when 1 % more total power gives less than ε_min % more speed". Maximising `J` over power gives exactly that rule.
- `NoiseIndex = 0.5·(f1/f1max)² + 0.3·(f2/f2max)² + 0.2·(zc/zcmax)²` from the RPMs.

| Objective | ε_min | Temperature target | λ | Fans (start) | EPP sustained / bursty | Assist |
|---|---|---|---|---|---|---|
| Performance (default) | 0 | auto | 0 | load / auto | performance / performance | bursts |
| Balanced | 0.25 | min(auto, 92) | 0.1 | load / auto | performance / balance_performance | bursts |
| Efficiency | 0.50 | min(auto, 88) | 0.1 | auto / auto | balance_performance / balance_power | never |
| Quiet | 0.25 | min(auto, 85) | 0.5, floor 85 % | auto / auto | balance_performance / balance_power | never |
| Cool | 0 | user value, default 85 (70–95) | 0 | load / auto | performance / balance_performance | bursts |
| Custom | user | user | user | user | user | user |

EPP columns apply only when EPP is owned.

### 13.3 Performance curve and the efficiency cap

- Bins every 10 W from 25 to 95.
- Until learned, a clearly labelled default curve is used. Relative performance at 25/35/45/55/65/75/85/95 W: 0.62, 0.74, 0.83, 0.89, 0.935, 0.965, 0.985, 1.00.
- Between neighbouring bins: `ε = Δln(perf) / Δln(P + P_base)`.
- The cap is the upper edge of the last segment, counted from the bottom, with `ε ≥ ε_min`.
- With the default curve this gives no cap for Performance, 75 W for Balanced and 45 W for Efficiency.
- The result is sent as `profile.eff_cap_w`.

### 13.4 Search (state is recomputed from the session database, nothing separate to corrupt)

- **Blocked design.** A block runs each candidate once in random order under continuous load. Scores are compared as `ln(score)` minus the block mean. This removes heat soak and room drift.
- **Fan setups** (4: fan 1 and fan 2 each `auto` or `load`). After ≥ 2 blocks a candidate is eliminated when `z = (ȳ_best − ȳ_a)/sqrt(s²·(1/n_best + 1/n_a)) > 2.33`, with pooled variance `s²` floored at (0.3 %)². If nothing separates, the incumbent stays; ties go to fewer fans at full. The starting incumbent is `load / auto`.
- **Larger candidate sets** later: block size ≤ 4, members picked by Thompson sampling from N(ȳ_a, s²/n_a).
- **EPP** is tested only on a bursty pattern (fixed work quantum, 6 s gap, 15 cycles). Perf = 1 / mean burst time; power = cycle energy / cycle time + base.
- **ZenCool minimum** (if owned): at sustainable load, fixed duty 100, 70, 50, 35 % for 90 s each. Fit plate temperature against duty and take the lowest duty that keeps the plate 2 °C under the limit (`d_min`). Curve "AI quiet" = points (limit − 12, 0), (limit − 6, 0.6·d_min), (limit − 2, d_min), (limit + 2, 100); duties rounded to 5, `min_run` 30.

### 13.5 Learning sessions (`Learn now…`)

- Built on the Mod Lab / sweep state machine: same pre-flight strip, abort and restore rules.
- Each round is a recorded session (`kind = 'ai_round'`, parent `kind = 'ai_learn'`).

| Goal | Rounds | Time |
|---|---|---|
| Ladder (find sustainable watts, learn the model) | From the proven watts, +5 W per step, 120 s each, up to 6 steps (3 in Quick). Stops when another constraint binds or a guard fires. Then a 5 min soak (2 in Quick) and 120 s of cooldown recording with the load off. | 10–19 min |
| Performance curve | Caps 35…95 W, never above the proven watts; 45 s warm + 45 s measured each; 1 block (2 in Full) | 10.5 min per block |
| Fan setups | 4 setups, 60 s warm + 60 s measured; 2 blocks | 16 min |
| EPP (if owned) | 3 values on the bursty pattern | 9 min |
| ZenCool minimum (if owned) | 4 duties | 6 min |
| Validate (§13.7) | 4 benchmark runs | about 20 min |

- **Durations:** 10, 20, 30 (default), 45 or 60 min. The scheduler fills the time greedily in the order above. Unfinished goals stay pending and show as such.
- **Loads:** built-in `zb-load` (default), Cinebench 3 min, Stress, or a custom workload. Always run as the user.
- **Aborts:** Cancel, charger loss and helper loss abort and restore. EC-PROCHOT or VR-HOT ends the session after a 60 s cooldown. A temperature guard marks the round and shortens the ladder. Background load above 15 % marks a round invalid; it is repeated once.
- **Scheduling:** off by default. `ai.learn_prompt` only offers a notification with a `Start` button after 10 idle minutes on AC; a session never starts by itself.
- **Exploring during real work:** setting `explore_real`, default off. When on, the ledger step outside sessions is 2 W, only under sustained load.

### 13.6 The best profile (the output)

After the ladder (and whatever else has been learned) the optimiser builds a **static** profile usable without the AI:

- `T_static = trip − max(4.0, m_T + 2.0)` (more margin, since nothing is watching).
- `pl1 = floor to 0.5 of min(thermal sustained cap at T_static, proven sustained, charger/EC/VR caps, efficiency cap)`.
- `pl2 = floor to 0.5 of min(max_pl2, proven burst, pl1 + ((trip − 2.0) − T_static)/R_f, charger/EC caps)`.
- `tau` = the rule of §12.5 at `T_static`, over the full Amendment A list (1…448 s).
- `fan1`, `fan2`: `auto`, or `policy` when the winner is `load` (the thresholds are Amendment A's shipped policy).
- `epp` (if learned), `zc_mode` and `zc_sw_curve`, `hold: true`.
- `tcc` is left unchanged, with a tick box "also pin the throttle point at its current value".

Stored in `ai_profiles` with status `candidate`, the model fingerprint, and the evidence.

Buttons:
- `Validate (A/B)…`
- `Save as scene…` (a normal scene, editable, usable in Manual)
- `Apply in Manual` (switches mode and applies it)
- `Discard`

A profile becomes `stale` after a drift alert, a change of `R_tot` over 8 %, or 30 days.

### 13.7 Validation

1. Pause the AI (reason `validate`). From here everything goes through the normal Manual controllers, exactly as the saved scene would.
2. A = incumbent (the validated best for this objective, else script defaults). B = candidate.
3. Order A B B A. Benchmark: Cinebench 3 min if configured, else Stress 3 min. Cooldown gate between runs (base spec rule).
4. Each run needs validity ≥ 85 and no hard-constraint violation.
5. `d = mean(J_B) − mean(J_A)`. Noise is the ZenBench noise group value for this benchmark, converted to ln units.

| Verdict | Condition | Result |
|---|---|---|
| better | `d` > noise | status `validated` |
| equivalent | \|d\| ≤ noise | keep the incumbent, unless B uses less power or fewer fans at full |
| worse | otherwise | status `rejected`, reason stored |

6. Restore the previous state and resume the AI.

The card shows the four runs, the difference with its noise band, the lowest validity, max temperature and limit seconds.

---

## 14. Safety

### 14.1 Fixed envelope (constants in the helper; not learned, not settable)

| Constant | Value |
|---|---|
| AI actuation | charger online only, re-checked at every write |
| PL1 | 20.0–95.0 W |
| PL2 | PL1 to 115.0 W |
| Step | 0.5 W |
| tau | 8, 16, 28 or 56 s |
| Temperature target | ≤ min(trip − 2.0, 96.0 °C); user range 70–96 |
| Temperature guard | package ≥ trip − 1 on 2 consecutive ticks, or THERMAL bit, or throttle counter advanced |
| Guard action | PL1 = PL2 = min(current PL1, measured W) − 5 W; no raise for 10 s |
| EC-PROCHOT | −8 W from the pre-event power, hold 30 s |
| VR-HOT | −5 W, hold 60 s, blower request MAX |
| Upward slew | PL1 +3 W/s, PL2 +10 W/s (downward unlimited) |
| Write-set interval | ≥ 0.5 s |
| Ledger step | 5 W in a session's exploring round, 2 W with `explore_real`, else 0 |
| Battery | below 20 %: no assist; assist floor settable 30–80 % |
| Assist budget | ≤ 15 Wh per 30 min |
| VRM plate limit | 40–60 °C (default 50; firmware panic is 65) |
| Board limit | 55–75 °C (default 65) |
| AI fan full | only at ≥ 30 W or ≥ 75 °C; forced back to auto after 60 s below 20 W |
| EPP | whitelist; ≤ 1 change per 10 s |
| Failsafe | 3 bad ticks (temperature missing or outside 5–110 °C, energy missing); sample gap > 10 s; 3 limit writes that do not read back; 5 brain faults in 60 s |
| Contested | 20 re-asserts in 300 s |
| Session lease | ≤ 60 min |

### 14.2 The gate (`AiGate`, in the helper file, not in the brain module)

Order on every tick:
1. Preconditions (mode, not paused, charger, sensors); otherwise failsafe.
2. Guards from measurements alone. These can only lower.
3. Brain requests are type-checked. NaN, infinity, wrong type or an exception counts as a fault and keeps current values.
4. Clamp to envelope ∩ user limits ∩ ledger + step. Clamps are counted and shown; a non-zero rate means a brain bug.
5. Slew, interval and hysteresis.
6. Write through the same code as `power_set` (both zones, PL2 then PL1 then tau, read-back).
7. Fan and EPP gating.
8. Ledger update.

A unit test parses `zb_brain.py` and fails on any import other than `math` and on any use of `open`, `exec`, `eval`, `__import__`, `os` or `subprocess`.

### 14.3 Proven-watts ledger (kept by the gate, per Setup and fan setup)

- **Seeds:** the zone values read right after the user's script runs at first take-over (or the migrated zenbrain values).
- **Sustained:** after 90 s with no flag, no throttle count, temperature ≤ limit + 0.5 and assist within policy, `sus = max(sus, floor to 0.5 of min(60 s average, applied PL1))`.
- **Burst:** `burst = max(burst, highest 5 s average)` if the following 10 s are clean.
- **Violation at pre-event power W:** `sus = min(sus, W − 5)`, `burst = min(burst, W − 3)`.
- **Decay:** not re-confirmed for 30 days: −1 W per day down to the seed.
- **Enforcement:** PL1 ≤ `sus` + step, PL2 ≤ `burst` + step.

On a fresh install the AI therefore starts at the script's own 75 / 90 W, with prediction and guards on top, and says so ("highest power proven on this cooling so far; run a learning session to test more").

### 14.4 What the AI may and may not touch

**May:**
- PL1 / PL2 / tau of both zones
- Fan 1 `pwm1_enable` (0 / 2)
- Fan 2 bit 0x40 (existing read-modify-write)
- EPP from the whitelist
- running the user's script for hand-back

**Never:**
- TCC offset, charge limit, PL4, enable or lock bits, PSys limits
- any MSR write
- any new EC register
- platform profile or power-profiles-daemon; governor; turbo switch; CPU hotplug
- the ZenCool serial port from root
- `systemctl`
- any program other than the user's script

### 14.5 Watchdogs

- User-forced fans: unchanged (10 s request watchdog, guardian, EOF, exit, re-assert).
- AI-forced fans: gate release rule; hand-back on every exit; guardian on SIGKILL; GUI kills a silent helper after 15 s; systemd watchdog in background.
- ZenCool under AI: Amendment A's guardian still returns the blower to `AUTO` when the GUI dies. In background mode the blower is on its firmware curve.
- Hardware: tau ≤ 56 s bounds any burst if all software stops. The CPU's own throttle point, EC and VRM protections stay underneath.

---

## 1. UI map (amended)

### 1.1 Header
Nine pages: Live, Sessions, Benchmarks, History, Mod Lab, Sensors, Control, **AI [`ai`]**, Memory. `ZENBENCH_START_TAB=ai` is accepted.

### 1.2 Status strip
Item 9 becomes the **control chip**:

| Mode / state | Chip text |
|---|---|
| Manual | as before (`Script`, `90/75 HOLD`) |
| Advises | `AI advises 86 W` |
| Controls | `AI 86/98 W · thermal` |
| Other states | `AI paused` · `AI standby (battery)` · `AI learning 3/12` · `AI FAILSAFE` (red) · `AI contested` · `AI unavailable` |

Click opens a popover: mode buttons, objective dropdown, `Pause`, `Open AI page`.

### 1.3 Sidebar
- No new group, so the default layout height does not grow.
- In AI mode, each owned group (POWER LIMITS, FANS, ZENCOOL) keeps its widgets but insensitive, and shows one lock line with a `Take back` link (unticks that ownership; for power it leaves AI).
- `pw_active` reads "Active: AI 86 / 98 (tau 28 s)".

### 1.9b AI page (`ai`), 1080 × 775, no scrolling at 1440 × 900

**Row 1, 40 px**
- Mode buttons `Manual | AI advises | AI controls`.
- State chip.
- Objective dropdown (Performance, Balanced, Efficiency, Quiet, Cool, Custom).
- `Pause` toggle.
- `Learn now…`.
- Menu: `Reset learning…`, `Export…`, `Show zenbrain import`.

**Row 2, 92 px: decision band**
- Big line: `PL1 86.0 W · PL2 98.0 W · tau 28 s · Fan 1 full (load) · Fan 2 auto · EPP performance · ZenCool MAX`.
- One or two plain sentences from the explanation table below.
- **Limit ladder:** one chip per cap (Thermal, VRM, VR-HOT, EC, Charger, Battery, TDC, Efficiency, Your max, Proven) with its watts, sorted. The binding one is highlighted; unknown ones are grey.

**Row 3, 286 px**
- Left, 640 px: `AiGraph`.
  - Time axis −120 s … +30 s with a "now" line.
  - Temperature: actual (solid); "what was forecast 15 s earlier" (dotted, same time axis, so the gap is the visible error); forecast for the next 20 s with a ±2σ band (dashed); target and trip lines.
  - Right axis: package W, with PL1 and PL2 as step lines.
  - Toggle `CPU | VRM` (plate actual, forecast, limit, blower duty).
- Right, 412 px: **Model and confidence**:
  - confidence bar with label: learning < 40 %, fair, proven > 75 %
  - forecast error at 5 s and 15 s
  - samples
  - °C per watt, split fast / 8 / 30 / 120 / 480 s
  - ambient-equivalent
  - drift vs baseline
  - workload class with the numbers that decided it
  - `Set as baseline`
- Below that: **Learned limits**:
  - EC trip per battery band (10 cells, watts and age)
  - VR-HOT per blower context
  - charger limit (observed, or "expected ≈ N W, not yet observed")
  - assist used / budget
  - TDC knee
  - proven sustained / burst per fan setup

**Row 4, 286 px**
- Left: **Best profile** card (values, status, evidence, the four buttons of §13.6) and **Exploration**: one progress bar per goal, table of fan setups (mean ± interval, runs, eliminated), proven-watts history "75 → 86 W".
- Right: **Timeline**: last 200 decisions and events, newest first; filter chips Decisions / Events / Learning.
- Right, fold **Targets and limits**, each row a live value widget (400 ms debounce, state chip `applied` / `refused: reason`):

| Control | Default | Range |
|---|---|---|
| Ownership: Power (fixed), Fans, ZenCool, EPP | on, on, on, off | |
| Max sustained (PL1) | 90 W | 45–95, 0.5 |
| Max burst (PL2) | 100 W | PL1–115, 0.5 |
| Floor | 35 W | 20–75 |
| Temperature target | Auto (shows the computed value) | or 70–96, 0.5 |
| Minimum gain ε_min | per objective | 0–1, 0.05 |
| Performance floor (Quiet) | 85 % | 50–100 |
| VRM plate limit | 50 °C | 40–60 |
| Board limit | 65 °C | 55–75 |
| Battery assist | Bursts, 3.0 Wh / 30 min, floor 40 % | Never / Bursts / Allow; 0.5–15; 30–80 |
| Explore during real work | off | |
| Keep AI running when ZenBench is closed | off | |
| When leaving AI | Defaults | or a scene |

A warning line appears when the maxima exceed 90 / 100 W: "above the charger: the battery will assist".

**`Learn now…` dialog:** duration (default 30 min), load (default Built-in), "Explore above proven watts in 5 W steps" (on), goal list with times (pre-ticked by the scheduler), pre-flight strip, `Start`. While running, a step list like Mod Lab's replaces the Exploration panel.

**Redraw rules**
- The page is built on first show.
- While it is visible the GUI asks for `ai: "full"`; otherwise `ai: "min"`.
- The graph redraws once per sample, only when mapped, from `array('f')` rings of 180 points.
- Labels go through `setl`.

**Explanation table** (`zb/core/ai/explain.py`, one template per code; a test checks that every code has one):

| Code | Text |
|---|---|
| `idle_ready` | Idle. Ready limits {pl1}/{pl2} W: a load can start at {pl2} W for about {s} s. |
| `thermal_sustain` | Holding {pl1} W: at this power the CPU settles at {t} °C; the target is {tgt} °C. |
| `thermal_burst` | Burst up to {pl2} W: forecast {t} °C in 20 s, target {tgt} °C. |
| `model_unsure` | Forecast error is {s} °C, so I keep {m} °C of margin. |
| `guard_temp` | Backing off: the CPU is at {t} °C, 1 °C from its own throttle point. |
| `vrm_plate` | Holding {pl1} W: the VRM plate would reach {t} °C (limit {lim} °C). |
| `vr_hot_now` / `vr_hot_mem` | VR-HOT signalled, power cut for 60 s. / Capped at {w} W: VR-HOT happened at {wv} W on {date}. |
| `ec_now` / `ec_mem` | The EC throttled the CPU; holding {w} W for 30 s. / Capped at {w} W at {b} % battery: the EC throttled at {wt} W on {date}. |
| `charger` | Capped at {w} W: above this the charger cannot keep up and the battery drains. |
| `assist_budget` | The battery gave {e} Wh in the last 30 min (budget {bud}); bursts are limited to {w} W. |
| `battery_low` | Battery under 20 %: no power above the charger. |
| `board` | Board is {t} °C (limit {lim} °C): lowering power slowly. |
| `tdc` | The CPU is limited by VRM current at about {w} W; more watts would not be used. |
| `turbo` / `workload` | Limited by maximum frequency, not by power. / Limits are not binding: this workload needs {w} W. |
| `efficiency` | Capped at {w} W: beyond this, 1 % more power gives less than {g} % more speed. |
| `user_max` / `proven` | At your maximum ({w} W). / Capped at {w} W: the highest power proven on this cooling so far. Run a learning session to test more. |
| `session` | Learning: testing {w} W, fans {f1}/{f2}, round {i} of {n}. |
| `standby_battery` / `paused` / `failsafe` / `contested` | On battery: your power script is in charge. / Paused. / Stopped: {reason}. Script limits are back. / Another program keeps changing the power limits; AI stopped. |

### 1.10 Control page
New panel **CPU energy preference (EPP)**:
- buttons `Performance / Balance-performance / Balance-power / Power`
- `Default`
- state chip
- note "The power-profiles service may change this when the power profile changes."

### 1.12 Settings → AI
- `ai.resume_on_start`, `ai.on_leave`, `ai.learn_prompt`, default session load and duration
- `P_base`, TI weights
- the reset buttons

### 1.14 Shortcuts (AZERTY-safe)

| Keys | Action |
|---|---|
| Alt+I | AI page |
| F8 | pause / resume AI |
| Shift+F8 | leave AI now (Manual, script defaults) |

### Alerts added

| Alert | Severity |
|---|---|
| `ai_failsafe` | 2 |
| `ai_helper_stall` | 2 |
| `ai_contested` | 1 |
| `ai_drift` | 1 |
| `ai_handback_fallback` | 2 |
| `ai_background_failed` | 1 |
| `ai_limit_learned` | 0 |
| `ai_session_done` | 0 |

Rule and alert metrics added: `ai_active`, `ai_pl1`, `ai_pl2`, `ai_margin`, `ai_conf`.

---

## 2. Controllers (amended)

| Key | Allowed values | Applied by |
|---|---|---|
| `epp` | `performance`, `balance_performance`, `balance_power`, `power`, `default` | helper `epp_set` / `epp_restore` |

- Scene apply order: `power`, `tcc`, `epp`, `hold`, then as in Amendment A.
- `controllers.apply()` takes an `owner` map and skips keys owned by `ai`.
- Back to defaults (power) also restores EPP.

---

## 5. Helper (additions)

**Launch modes**
- no arguments: session helper, as today
- `--background`
- `--handback`

`zb_brain.py` is loaded with `importlib` from the helper's own directory after the same checks as `script_check()` (regular file, root-owned, not group/other-writable, directory likewise).

| Command | Arguments | Effect / returns |
|---|---|---|
| `read_sample` | + `ai`: `"min"` or `"full"`; + `zc`: `{t: [≤4 numbers or null, −20…125], rpm 0…20000, duty 0…100, mode, alarm 0…31, age 0…60}` (ignored whole if any part is invalid) | `data.ai` status block; `data.bat`, `data.ac` when the brain is on |
| `brain_get` | none | `{ok, config, ai (full), ledger, ec, vr, charger, model, seeds, legacy, bounds}` |
| `brain_set` | any subset of the keys below | validates the whole resulting config, rejects (never clamps), persists, applies on the next tick; `{ok, error, ai, power}` |
| `brain_pause` | `on` (bool), `reason`: `user`, `lab`, `validate` | hand-back or resume |
| `brain_session` | `action`: `start` / `stop`; `minutes` 1–60 | opens or closes the session lease |
| `brain_round` | `cap_w` (null or 20–95, 0.5), `fan1`, `fan2` (`auto` / `load` / null), `epp` (name / null), `explore` (bool), `label` (≤ 32 chars) | session only; temporary overrides inside all bounds |
| `brain_reset` | `what`: list from `model`, `limits`, `ledger`, `all` | backs up the state file, resets those parts for the current Setup (limits are global) |
| `brain_export` | none | the state file content |
| `epp_set` | `name` from the whitelist | writes every cpufreq policy, reads back; `{ok, value, error}`; kernel refusal reported as "locked: governor is performance" |
| `epp_restore` | none | writes the tracked external value, removes the marker |

**`brain_set` keys and bounds**

```
mode: "manual" | "advise" | "ai"
owns: subset of ["fans", "zencool", "epp"]
setup: integer 0–9999
objective: {name, gain_min 0–1 step 0.05, t_target "auto" | 70–96 step 0.5,
            noise_w 0–1 step 0.1, perf_floor 0.5–1 step 0.05, base_w 5–25}
limits: {max_pl1 45–95, max_pl2 max_pl1–115, floor_pl1 20–75 (≤ max_pl1), vrm_limit_c 40–60,
         board_limit_c 55–75, assist "never"|"bursts"|"allow", assist_wh 0.5–15,
         assist_floor_pct 30–80, explore_real bool}
profile: {fan1, fan2: "auto"|"load"; epp_sustained, epp_bursty: name|null (not "power");
          tau "auto"|8|16|28|56; eff_cap_w null|20–95; pl2_over 0–40}
background: bool
```

Types are checked exactly (no bool for numbers; watts must be multiples of 0.5). Rate limit: 5 per second.

**Status block `data.ai`**
- `min`: `{v, mode, state, bind, pl: [pl1, pl2, tau], why: [code]}`
- `full` adds:
  - forecasts: `req`, `t`, `trip`, `tgt`, `m`, `fc` (6 × [h, °C]), `fc_v`, `sig`, `conf`, `r`, `wsus`
  - all `caps`; `model {rtot, rf, t0, n}`; `drift`; `led`; `ec`; `vr`; `chg`
  - actuators: `fans`, `epp`, `zc_req`
  - `sess`
  - counters: `cnt {writes, reasserts, clamps, faults, guards}`, `seq`

States: `off, advising, controlling, standby_battery, standby_settle, paused, session, failsafe, contested, dormant, unavailable`.

**Other helper changes**
- `read_override()` accepts name `ai`.
- `power_state().override` for `ai` is `{name: "ai", label: "AI", target: live target, match}`.
- Named presets and `power_set` are refused with "owned by AI" while the brain controls power. `power_profile script` is accepted and means leave AI.
- Fan commands for an AI-owned fan are refused the same way.
- EPP tracking: marker `/run/zenbench/epp {prev, owner, since}`.
  - While an override is active the helper re-reads EPP every 5 s.
  - A value that is neither ours nor `prev` becomes the new `prev` (something else changed it) and ours is re-asserted.
  - `run_script()` restores `prev` afterwards if a marker existed.
- Guardian and `exit_safety()`: after `fan_auto_quiet()`, if the marker is `ai` or an EPP marker exists, run `brain_handback("exit")`.
- `info` gains `ai_available`, `ai_bounds` (the §14.1 table) and `epps`.
- `health` gains: `brain_file`, `ai_config`, `ai_state`, `pkg_temp_msr`, `foreign_controller` (zenbrain, pl-tuner, thermald active), `epp_writable`, `background_unit`, `master_lock`.
- Policy message adds: "let the built-in AI controller adjust power limits, fans and the CPU energy preference within fixed bounds". Same action id.
- The "Writes ONLY" list gains EPP, `/etc/zenbench`, `/var/lib/zenbench/brain`.

**CLI:** `/usr/local/bin/zenbench-ai status | why` (unprivileged, reads `/run/zenbench/brain.json`).

---

## 4. Data and settings (additions)

**Schema v2** (idempotent `ALTER TABLE … ADD COLUMN`)
- `samples`: `ai_pl1`, `ai_pl2`, `ai_tgt`, `ai_pred15` (the forecast for this moment made 15 s earlier), `ai_bind INTEGER`, `ai_state INTEGER`.
- New table `ai_profiles`: `id, created, objective, class, setup_id, set_json, status` (`candidate`, `validated`, `rejected`, `stale`), `evidence_json, fingerprint_json, scene_id`.

**Session kinds:** `ai_learn`, `ai_round`, `ai_ab`.
- `conditions.ai = {mode, objective, owns, profile_id, conf}`
- `conditions.ai_round = {goal, cap_w, fan1, fan2, epp, block, explore}`

**Event kinds:** `ai_mode, ai_decision` (binding constraint changed, or PL1 moved ≥ 3 W and stayed 3 s; at most 6 per minute), `ai_guard, ai_limit_learned, ai_drift, ai_session_start, ai_session_end, ai_round, ai_profile, ai_handback`.

**Validity**
- "Limits changed" and "fan mode changed" are not deducted when `conditions.ai.mode` is `ai`.
- The noise group gains `ai:<objective>:<profile id or dyn>`.

**`settings.json`** (UI and optimiser only; the control config is in `/etc/zenbench/ai.json`)

| Key | Default |
|---|---|
| `ai.resume_on_start` | `true` |
| `ai.on_leave` | `"defaults"` |
| `ai.learn_prompt` | `false` |
| `ai.session_minutes` | `30` |
| `ai.session_load` | `"builtin"` |
| `ai.base_w` | `10` |
| `ai.ti_weights` | `{"ht": 0.3, "e": 0.7}` |
| `ai.graph` | `"cpu"` |
| `ai.reset_marks` | `{}` (per-category timestamps; the optimiser ignores older rounds) |

---

## 6. Files (additions)

| File | Role |
|---|---|
| `/usr/local/lib/zenbench/zb_brain.py` | root, pure: models, estimator, planner, learners, classifier (§12) |
| `zenbench-helper` | brain host, `AiGate`, ledger, hand-back, lock handover, background mode, EPP, new commands |
| `/usr/local/lib/zenbench/zb-migrate-zenbrain` | one-shot migration, run by `install.sh` |
| `/usr/local/lib/zenbench/zb-load.py` | user-side load: `--secs N`, or `--quantum Q --gap G --cycles C`; one JSON line per second or per burst; test hook `ZENBENCH_LOAD_CMD` |
| `zb/core/ai/client.py` | mode switching, status mirror, ZenCool request executor, `zc` feed, stall kill, journal import |
| `zb/core/ai/optimizer.py` | scoring, curve and cap, blocked search, verdicts (no GTK) |
| `zb/core/ai/session.py` | learning-session state machine and scheduler |
| `zb/core/ai/profile.py` | static profile synthesis, scene conversion |
| `zb/core/ai/explain.py` | explanation templates |
| `zb/ui/pages/ai.py`, `zb/ui/widgets/ai_graph.py`, `limit_ladder.py`, `zb/ui/dialogs/learn.py` | AI page |
| `zenbench-ai.service`, `zenbench-ai.path`, `/usr/local/bin/zenbench-ai` | background host and CLI |
| `tests/plant.py`, `tests/sim.py` (plant mode) | §7 |

No new apt packages.

---

## 7. Phases (amended)

Order: 0, 1, 2, 3, 4, 4B, 4C, **4D**, **4E**, 5, 6, 7, **8**. Every phase ends with `run_all.sh` green.

### Test plant

**`tests/plant.py`** (pure Python, virtual time, shared by unit tests and `sim.py`): `Plant.step(dt, pl1, pl2, tau, fan1, fan2, zc_duty, demand) → sensors`.

- **Limits:** power = min(demand, PL2), clamped so the tau-weighted average stays ≤ PL1. Sets the PL1 and PL2 bits. Limits are the lower of the two zones.
- **Current:** if `P / V` exceeds `tdc_a`, power is held at `tdc_a·V` and bit 7 is set.
- **Thermal:** the brief's first-order form, extended to the same poles as the model: `T = Tamb + R_f·P + Σ R_i·E_i`. Fan 1 full multiplies the R's by 0.92. Fan 2 full by 1.03 (it hurts, as the user measured). `degrade` multiplies them all.
- **Throttle point:** at `T ≥ TjMax − offset`, power × 0.85 per step, bit 1 set, `package_throttle_count` and its time file advance.
- **Charger:** `P / 0.88 + 12` above `charger_w` puts the battery on "Discharging" with the deficit as `power_now`.
- **EC trip:** when assist exceeds `ec_assist_max(batt %)` or power exceeds `ec_trip_w`: bit 0, power forced to 12 W for 3 s.
- **VRM:** plate `Tv` follows a 120 s pole with gain `rv·(1 − 0.85·duty)`. At `vrhot_c`: bit 6 and power × 0.7.
- **Work:** `K·(P − 7)^0.35`, written into the APERF counters and `sim/work_total`.
- **Outputs:** package temperature rounded to whole degrees.

**`sim.py` plant mode** (`sim/plant` = 1; default 0 keeps today's behaviour for the existing tests). Parameters come from `sim/plant_json`, plus `sim/demand`, `sim/batt_pct`, `sim/plant_degrade`, `sim/timescale`. It also writes:
- MSR 0x1B1 and 0x1A2
- an `x86_pkg_temp` zone
- the throttle counter files
- `/proc/stat`
- `sim/zc_temps` (feeding the fake ZenCool)

### Phase 4D: AI core

**Scope**
- `zb_brain.py` (models, estimator, limit, planner, classes, EC / VR / charger / TDC learners, fast drift)
- gate and ledger; modes and ownership; hand-over and every lifecycle path
- single sampler
- `epp` controller and helper commands
- AI page (all panels; Best profile and Exploration show "needs Phase 8" placeholders); control chip, lock lines, shortcuts, alerts
- schema v2
- zenbrain retirement and migration
- plant

Objectives Performance and Cool are fully functional. The others use the default curve, labelled as such.

**Tests**
- `test_brain_model.py` (virtual time):
  - identification within ±10 % of the plant's `R_tot` after 600 s of stepped load with whole-degree readings
  - 15 s forecast RMS < 1.0 °C
  - bounds always respected
  - resume gap resets the filters
- `test_brain_planner.py`:
  - closed-form caps match brute-force simulation within 0.5 W on 500 random states
  - PL2 converges onto PL1
  - margin follows σ
  - target never above min(trip − 2, 96)
  - trip moved to 90 is followed within one step
  - tau rule
- `test_brain_limits.py`:
  - EC trip learned from pre-event power on the first event; no second event on the next approach
  - PROCHOT at a charger change ignored
  - bands monotone; forgetting after 14 virtual days
  - VR-HOT context
  - charger limit within ±3 W; assist budget accounting
  - TDC knee trims and releases
- `test_brain_no_throttle.py` (30 virtual minutes each):
  - nominal plant with load steps: throttle count 0 and EC events 0
  - pad off mid-run (R × 1.4): power reduced and `ai_drift` raised before the throttle point is reached
  - room +8 °C: throttle count 0
- `test_brain_pure.py`: import and call purity; 2,000 steps average < 1 ms (target 0.2 ms).
- `test_ai_gate.py` (helper + sim), with the brain replaced by a hostile stub (NaN, huge, negative, strings, PL2 < PL1, 100 changes per second, fan full at idle):
  - zones always inside envelope ∩ ledger
  - tau always in the list
  - ≤ 2 write-sets per second
  - nothing written on battery
  - failsafe after 5 faults
  - helper never dies
  - guard overrides a raise when the plant is at trip − 1
- `test_ai_helper.py`:
  - `brain_set` fuzz, ≥ 3,000 requests, config file always valid
  - Manual → AI writes marker `ai`
  - presets and `power_set` refused while owned; `power_profile script` leaves AI
  - AI → Manual: one script run, fans auto, EPP restored, user TCC override preserved
  - unplug: script within 1.5 s, standby, TCC override dropped; replug resumes after 5 s
  - EOF, SIGTERM and SIGKILL in AI mode: fans auto and script
  - external zone overwrite re-asserted within 1.5 s; contested after 20
  - bad temperature file: failsafe
  - script made unrunnable mid-session: fallback values and alert
- `test_ai_single_sampler.py`: the three sampler gates of §0; self-clocking at 1 Hz when the GUI stops polling under load, at 0.2 Hz when idle; ≤ 16 file operations per tick.
- `test_epp.py`: whitelist fuzz; read-back; refusal under a fake `performance` governor; tracking of an external change; restore after script.
- `test_migrate_zenbrain.py`: fixture state and logs converted; second run changes nothing; corrupt input tolerated; originals unchanged (hash).
- `test_ai_modes.py` (GUI):
  - every row of §10.2 by `get_sensitive()`
  - chip texts
  - scene skips owned keys (helper request log)
  - rule suppression
  - Script button leaves AI
  - Mod Lab pauses and resumes
  - `Take back`
  - helper stall kill after 15 s
- `test_ai_page.py`:
  - 1440 × 900 screenshot, no scroll
  - each explanation code renders
  - graph holds actual, earlier forecast and forecast
  - hidden page asks `ai: "min"` and produces 0 updates
  - one `brain_set` per settled edit
  - spins limited to `ai_bounds`
  - timeline fills
  - shortcuts
- `test_zenbrain_conflict.py`: fresh `/run/zenbrain/status.json` or a pl-tuner cgroup with processes makes `brain_set ai` fail with the reason, and Health goes red.
- All existing tests pass unmodified, except the documented `fan2_byte_ok` change (quick fix 1).

**Acceptance (real laptop)**
- Manual → AI → Manual leaves both zones exactly at the script's values, fans on auto, EPP as before.
- Unplugging under full load: script battery limits within 2 s.
- `kill -9` of the helper: fans auto and script limits within 2 s.
- On first use the AI holds the script's 75 / 90 W and explains why.
- Overhead chip in AI mode, idle and hidden: within the §0 row.
- zenbrain.service is disabled and its learned EC/VR data shows on the AI page.

### Phase 4E: background AI

**Scope:** `--background`, `--handback`, both locks, flag file, path and service units, `brain.json`, CLI, journal import, read-only AI page without a helper.

**Tests** (`test_ai_background.py`, sim root, fake `NOTIFY_SOCKET`):
- READY and WATCHDOG datagrams.
- Background controls the plant.
- Starting a session helper makes it dormant within 1.5 s, and a per-process write log shows only one writer at any time.
- SIGKILL of the session helper: script ran, background resumes within 3 s.
- Removing the flag: exit 0.
- Hung host (test hook): no watchdog pings.
- `--handback`: fans auto, script, EPP.
- Journal lines appear in the GUI timeline once only.

**Acceptance:** toggle the switch, close ZenBench, run a load: `zenbench-ai status` shows control and the reason. Open ZenBench: the page continues with no limit jump larger than one hand-back.

### Phase 8: learning and the best profile (after 6 and 7)

**Scope**
- sessions, scheduler, `zb-load`
- curve and efficiency cap
- fan-setup search; EPP test; ZenCool minimum
- profile synthesis, validation, `ai_profiles`
- slow drift and baseline
- Balanced / Efficiency / Quiet on learned curves

**Tests**
- `test_optimizer.py` (no GTK):
  - block normalisation removes a linear drift
  - the best of 4 synthetic setups is found within 6 blocks on ≥ 90 % of 200 seeds
  - no measurable difference keeps the incumbent
  - efficiency cap within ±5 W of the analytic optimum on a synthetic curve
  - the three A/B verdicts
  - synthesis formulas
- `test_ai_session.py` (shortened by test overrides):
  - Quick session runs the ladder; rounds stored with their parent
  - the proven watts rise by at most 5 W per clean step and stop at the plant's thermal limit
  - Cancel, charger loss and a guard event each restore the previous mode and state
  - background load invalidates and repeats a round
- `test_ai_profile.py`:
  - candidate built
  - A/B with the fake benchmark gives "better" and `validated`
  - `Save as scene` creates the expected keys
  - applying it in Manual sends exactly `power_set`, the fan commands, `epp_set` and the ZenCool lines
  - a drift alert marks it stale
- `test_ai_objectives.py`: on the plant, Efficiency settles at the cap, Quiet meets its floor, Cool holds its target.

**Acceptance:** after a 30-minute session, a 10-minute Cinebench under AI / Performance shows 0 thermal-throttle seconds, 0 EC-PROCHOT, and a score within noise of or above the user's manual best. The best-profile card shows a validated static profile that reproduces within noise when applied in Manual.

---

## 8. Risks and what is deliberately not done

- **More code runs as root.** Contained by: a pure brain module (tested), every write through the gate, strict state and config validation, no socket, no new program execution.
- **The software cannot see the cooling pad.** Per-Setup models and the fast drift detector cover it, with the temperature guard and the CPU's own throttle point underneath. A sudden total loss of cooling can still touch the throttle point once.
- **The ledger trusts what was proven under the conditions then.** It decays, drops on any violation, and is always combined with the live model.
- **1 °C sensor steps** limit how close to the target the AI can sit. Hence the 2 °C minimum margin, which costs a few watts versus zenbrain's 97.3 °C.
- **EPP belongs to the power-profiles service.** Tracking and restore handle changes, but a profile switch can briefly win. EPP ownership is off by default.
- **The user's script timer** will overwrite limits. The brain re-asserts within a second. If the timer runs very often the AI declares `contested` and stops.
- **thermald**, if active, can act through paths the brain cannot see. Health warns.
- **Path-unit behaviour** (`PathExists` re-trigger after a crash) relies on systemd; start limits bound it. Verify on the real machine in 4E.
- **Background mode has no ZenCool input or control.** VRM protection there rests on the VR-HOT memory and bit.
- **Battery assist** drains the battery by design within the budget; the default budget is about 5 % of capacity per 30 min.
- **The default performance curve** is an estimate until a session replaces it. The UI labels it.

**Not done**
- AI on battery
- AI writes to TCC, charge limit or platform profile
- permanent fan-full by the AI
- a root-reachable socket
- automatic session start
- the neural net
- numpy
- any change to `power-profile-auto`, its service or timer, or to `pl-tuner`

**Suggested later, not in this build**
- An instructions-retired work signal through the kernel's perf interface (better than clocks for mixed P/E loads).
- Platform total power (PSys) for `P_base`.
- Automatic Setup detection by running the stored models side by side and picking the best fit.
- Per-application profile memory from the recorder's app CPU data.
- A battery-efficiency AI.
- ZenCool firmware v1.2 heartbeat so the blower can be AI-controlled in background.

---

## 9. Open questions (defaults apply if unanswered)

1. **AI with the window closed.** zenbrain ran at all times. Default: build the background host, leave the switch off, and have `install.sh` turn it on only if `zenbrain.service` was enabled when it ran. zenbrain is disabled either way (not deleted).
2. **AI ceilings and temperature.** Defaults 90 W sustained / 100 W burst (hard 95 / 115), target never above 96.0 °C (zenbrain crept to 97.3), strict zero thermal throttling. Default: as written.
3. **Battery assist.** Default "Bursts": up to 3 Wh per 30 minutes while the battery is ≥ 40 %, never for sustained power. Alternatives: Never, or Allow.
4. **EPP.** Add the `epp_set` write to the helper and let the AI own EPP when ticked (off by default)? Default: yes. If no, EPP stays read-only and the EPP parts of §2, §5 and §13 are dropped.

---

## Builder's quick fixes

Independent of the merge.

**ZenBench**
1. `fan2_byte_ok`: make it asymmetric.
   - To set full, require the byte to be exactly 0x8B.
   - To clear, keep the current permissive check and clear only bit 0x40.
   - Read the byte twice and require both reads equal before any write.
   - Update `tests/test_fans_clocks.py` lines 94–100: 0x9B → full is now refused; 0xDB → auto still gives 0x9B.
   - `zenbench-fan-auto.sh` stays permissive (clear only).
2. ACPI lock: take it non-blocking with a 250 ms deadline and return `None` on timeout. Today a stuck lock holder or a hung `/proc/acpi/call` read blocks the single-threaded helper, and its fan watchdog cannot fire.
3. GUI: if a fan is forced full and the helper has not answered for 15 s, kill the helper so the guardian sets auto. Today it only prints "not answering".
4. While zenbrain is still installed: detect a fresh `/run/zenbrain/status.json`, show "zenbrain is controlling the power limits" in `pw_warn`, and pause Hold. Benchmarks under zenbrain will show "PL CHANGED"; that is correct.

**zenbrain** (only if it keeps running before 4D lands)
5. Battery, pause and exit: run `/usr/local/bin/power-profile-auto` instead of `restore_safe()`. Abort `learn` on charger loss.
6. Wrap `_ec` in `flock` on `/run/lock/zenbench-acpi_call.lock`, hold it across the fan 2 read and write, and read back.
7. Release the boosted setup on battery and pause (move the idle logic before the `continue`). Only ever restore fans to auto.
8. EC/VR learning: record the highest power of the previous 5 s, not `max(P, cap)`.
9. Delete `/var/lib/zenbrain/net.json` and do not run `train` (bug 9).
10. `clean_since = time.monotonic()` at start; `next(…, None)` with a clear error; `emax + 1`; guard `int(None)`; atomic `status.json`.
11. Stop the service before `zenbrain learn` (bug 12). Add `StartLimitBurst=5`, `StartLimitIntervalSec=300` and `ExecStopPost=/usr/local/lib/zenbench/zenbench-fan-auto.sh` to the unit.
12. Run `zenbrain max 95` after each start (the value is not persisted). The 115 W idle cap is otherwise in force.

---

**Used from memory (for the main session)**
- The laptop is VR-TDC limited: hence the TDC cap and the binding-constraint explanation.
- The user wants no throttling, prediction not push-until-throttle, and treats 98 °C as the limit: hence P10, the ledger and the strict criterion.
- Fan 1 is always run at full, and forcing Fan 2 hurt the score: hence the `load / auto` starting incumbent and the plant's Fan 2 penalty.
- ZenCool is a Nano with a DS18B20 on the VRM plate; plate is about 30 °C with the blower and 42 °C without: hence the plate model priors.
- The user is fine with about 90 W with battery assist for short jobs, and measured a 95 W run and 17,200 in Cinebench: hence the "Bursts" default and the acceptance target.
- No measuring tools: hence the ambient-equivalent estimate.
- Each teardown is costly: hence drift alerts are informational only.

**Worth remembering (learned from the attached files)**
- The user's self-learning tuner is called `zenbrain` (`/usr/local/bin/zenbrain`, `zenbrain.service`, data in `/var/lib/zenbrain`).
- Another unit named `pl-tuner.service` exists on the machine (from the `Conflicts=` line in `zenbrain.service`).