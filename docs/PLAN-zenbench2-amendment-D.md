# Amendment D — Adaptive calibration ("Explore")

Goal: the AI runs its own experiments to learn this laptop: how far burst and sustained power can go, how long each
holds, what it adds to the score, and where every wall is. Wrong settings are welcome as data. Damage is not.
Battery assist is allowed. EC PROCHOT is a wall to locate, approached slowly, never hit hard, never hit twice.

## D1. Architecture
- New class `Explorer` in `zb_brain.py` (math only, no I/O), owned by `BrainHost` in the helper. The helper decides
  and applies every setting; guards run in root and survive a GUI crash (existing heartbeat/guardian → script).
- The GUI only runs the load and shows status. It never sends watts.
- Helper commands (whitelist model kept):
  - `explore_start {depth: 'quick'|'full', ceiling: 100|115, fans: bool, blower: bool}`
  - `explore_stop {}` → restore script, fans auto, state saved for resume
  - `explore_resume {}` · `explore_skip {}` (skip current experiment)
  - `explore_report {score: float 0..1e7}` (work rate from the load; ranking only, never used by a guard)
  - status rides in `read_sample` → `ai.explore` (D6).
- Refused unless: AC online, AI gate ok, no user override active, battery ≥ 40 %. Explore owns power + fans while
  running; any user power/fan command ends it ("stopped: you took control").
- Helper bounds unchanged: PL1 ≤ 95, PL2 ≤ 115, tau whitelist. Default ceiling 100 W; 115 only if the user ticks it.
- State file `brain/explore.json` (experiments done, brackets, walls) written after every experiment.

## D2. Experiments
Each experiment = `{kind, pl1, pl2, tau, fan1, fan2, zc}` + result.
- `soak`: load off, fans full until CPU ≤ idle_T + 4 °C and slope < 0.5 °C/30 s (max 3 min), then fans as the next
  test needs, 20 s settle. idle_T = lowest 60 s mean seen in this run.
- `burst`: from soaked state. PL1 = script PL1, PL2 = target, tau 28 s. Load 75 s. Measures: seconds until first
  limit, which limit, mean W and score in 0–30 s and 30–75 s, peak T, battery W and % used.
- `ramp` (first approach to an unknown region only): start at the highest proven PL2, +5 W every 12 s up to the
  target. Used instead of `burst` whenever target > highest tested PL2 + 5.
- `sustain`: PL1 = PL2 = target (tau 448). Load until |dT| < 0.3 °C over 60 s (min 4 min, max 10 min) or a guard
  fires. Measures steady T, steady W actually delivered, score rate, limit seconds, battery W.
- `cinebench`: full cb10 on the current best profile and on the script, at the end only (2 runs each) = the proof.
- Load for burst/ramp/sustain = `zb_load.py` (work rate per second = score). GUI starts/stops it when
  `ai.explore.want_load` flips.

## D3. Choosing the next experiment
Three searches, interleaved by priority; all step sizes snap to 2.5 W.
1. **Burst climb + knee.** Climb PL2 from script PL2 in +5 W ramps to the ceiling. gain(w) = score(0–30 s) gain per
   watt vs the previous step. Knee = first w where gain < 0.25 %/W on two steps in a row, or where delivered W
   stops rising (< 1 W for +5 W asked). Stop climbing at knee + 5 or at a wall.
2. **Wall brackets (bisection).** For each wall keep `[ok_hi, bad_lo]`: thermal-sustained (THERMAL > 5 % of the last
   2 min), charger (battery W > 3 W steady), EC (see D4). Next test = midpoint; done when width ≤ 2.5 W.
   Sustained search starts at script PL1, steps +5 until bad, then bisects.
3. **Hold time.** For 3 PL2 values (knee, knee−10, ceiling-or-wall−5): burst from cold with tau 28/56/448 → seconds
   held and score over 75 s. Picks the tau with the best 75 s score.
4. **Fans / blower** (if ticked): repeat the best sustain and best burst with fan1+fan2 full, then with blower 100 %.
   Worth in watts = shift of the thermal-sustained wall (one extra bisection, starting from the known wall).
- Priority score per candidate = 2·(wall bracket width / 2.5) + 1·(untested gap in W / 5) + 3 if it would confirm a
  current best (each best must be measured twice, results within 2 %). Highest wins; ties → cheaper (shorter) first.
- Model use: before each test the brain forecasts steady T and time-to-limit; the result updates RLS, ledger and
  estimators as normal. Tests whose forecast error was > 3 °C get one repeat.
- **Stop when**: all brackets ≤ 2.5 W, knee found, bests confirmed twice, model conf ≥ 0.8. `quick` = searches 1+2
  only, 5 W brackets, cap 45 min. `full` cap 3 h. Then run `cinebench` proof (full only).

## D4. Guards (root side, checked every sample, 1 s)
| Condition | Action |
|---|---|
| EC-PROCHOT bit, or effective clock < 1500 MHz at > 80 % load for 2 s | end test now, drop to script, record EC wall = last PL2 − 5; never test ≥ wall − 2.5 again |
| EC pre-signs: battery W > 30, or > 20 W for 20 s, or battery W rising > 2 W/s | step back 10 W, mark `bad_lo`, continue |
| 3 EC events in one run | no more upward exploration |
| THERMAL active 60 s in a row, or 5 min total per run | end test; thermal data kept |
| CPU ≥ trip for 10 s with clock still falling | end test |
| VR-HOT | end test, VRM wall recorded, 3 min soak |
| board > 70 °C, NVMe > 70 °C, battery temp > 45 °C | end test, soak until −8 °C |
| battery < 30 % | pause: script limits, no load, wait for ≥ 55 % (shown as "recharging") |
| battery < 40 % before a burst/ramp | recharge wait first |
| charger unplugged, sensor missing 3 s, helper/GUI heartbeat lost, suspend | stop run, script, fans auto, state saved |
- Every test starts and ends through the existing `power_set` path (rate limit respected). On any exit path
  (finish, stop, crash, guardian) → script + fans auto + blower previous. No voltage, MSR or BIOS writes, ever.

## D5. What it learns and saves
- Ledger: each clean sustain/burst = proven entry (existing `Ledger`), tagged `explore`.
- Walls: `{thermal_sus, thermal_sus_fans, thermal_sus_blower, charger, ec, vrm}` in W with bracket width → feed
  the brain's estimators directly (overrides slower passive estimates).
- Curves: score vs W (burst 30 s, burst 75 s, sustained), seconds-held vs PL2 per tau.
- Profiles: best per job class — sustained_multi = thermal wall − 2.5 with best tau; bursty = knee PL2 with best
  tau, PL1 = sustained best; sustained_few = script unless measured better. All pass `profile_ok`/`never_below`.
  Offered with "Allow in AI auto" switches off by default.
- Report (text + PDF via `report.py`): the numbers above + "fans full worth +N W, blower +M W".

## D6. Status block `ai.explore`
`{state: idle|soak|test|recharge|proof|done|stopped, exp: {kind,pl1,pl2,tau,fans,zc}, why, n_done, pct,
  eta_s, want_load, elapsed, walls{}, knee, best{}, events[last 8], stopped_why}`

## D7. UI (Amendment C tokens; AI page gets a "Calibration" card above Job profiles)
- Idle card: title "Calibrate this laptop". Text: "The AI runs its own tests to find how much power your cooling
  and charger can really hold. It will be loud and hot, and the battery will help at times. It stops before the
  laptop protects itself." Controls: seg `Quick (45 min)` / `Full (up to 3 h)`; checks `Test up to 115 W`,
  `Test fans on full`, `Test the blower` (only if ZenCool connected); button `Start calibration`.
  Shown also as onboarding step 5 ("Calibrate now" / "Later").
- Running: left = current test ("Burst 100 W from cold · 41 s of 75"), reason line ("Why: narrowing the charger
  limit (95–100 W)"), progress bar + "about 38 min left"; middle = live score-vs-watts chart (points appear as
  measured, walls as vertical dashed lines labelled Thermal / Charger / EC, knee marked ★); right = "Learned so
  far" list (walls, best burst, best sustained, fan worth) and last events. Buttons `Skip this test`, `Stop`.
- Lane warning while running: "Calibration running: limits and fans are controlled by the AI." action `Stop`.
- States copy: soak "Cooling down to start the next test (62 → 48 °C)"; recharge "Letting the battery recharge
  (34 % → 55 %)"; EC event toast "Found the charger's hard limit near 97 W. Staying below it."
- Done: "Calibration finished · 23 tests · 1 h 52 min" + result rows, per-profile `Allow in AI auto` switches,
  `Save report`, `Run again`. Stopped: "Stopped: {reason}. Your script is back." + `Resume`.
- Nav dot (accent) on AI while running; closing the window asks "Calibration is running. Stop it and quit?".

## D8. Tests
- `tests/plant.py`: charger cap (default 92 W wall, battery supplies the rest, % drains), EC rule (PROCHOT when
  assist > 22 W for 15 s, or battery < 25 %), battery temp, VRM heat model; knobs per test.
- `tests/sim.py`: expose battery W/%/temp and EC bit from the plant; `sim/explore_fast` time scale ×20.
- `test_explore_unit.py` (pure, fast): chooser picks ramp for unknown region; bisection converges to plant walls
  within 2.5 W; knee found on a synthetic saturating curve; every guard row in D4 fires and ends at script; EC wall
  never re-tested; ≤ 1 EC event per wall on the default plant; resume continues from saved state.
- `test_explore_helper.py` (accelerated end-to-end): refused on battery / with override; full quick run finishes;
  walls within 5 W of plant truth; script + fans auto after finish, stop, GUI kill (-9) and unplug.
- `test_gui_explore.py`: card states, load starts/stops on `want_load`, Stop restores, lane warning, close dialog.

## D9. Build list
1. plant + sim additions (D8). 2. `Explorer` + unit tests. 3. helper commands, guards, state file, exit paths.
4. helper e2e test. 5. GUI card, chart, load wiring, lane, close dialog, onboarding step. 6. report section.
7. full suite, package.
