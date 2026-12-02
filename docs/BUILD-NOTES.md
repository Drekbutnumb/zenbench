# Build notes (for continuing after context compaction)

User: "Go with everything ... build everything"; "You build, he (Fable) just instructs"; extreme UI/UX (launch-grade).
Plans: docs/PLAN-zenbench2.md (base), -amendment-A.md (live control), -amendment-B.md (AI), -amendment-C.md (UI/UX, Fable).
Open-question defaults in C: lime accent + mono chrome; limits shown sustained/burst "75 / 90"; grouped page order;
bundle Inter; French at launch (shell/dock/lane/alerts/onboarding); keep name ZenBench.

## Done (tested, committed)
- Phase 0 lightness; Phase 1 store/recorder/events/Sessions/History; Phase 2 partial shell (strip, folds, vitals rail v1,
  lane v1, alerts engine, settings/health/shortcuts dialogs v1).
- Phase 3 ZenCool: zb/core/zencool.py (+swcurve, guardian zb/zc_guardian.py, heavy rule zencool_rule.py), fake device tests/fake_zencool.py.
- Phase 4 helper: power_set, tcc_set/restore, 12 presets, charge 60, epp_set/restore. Engine zb/core/controllers.py
  (Controllers, Rules, FanPolicy, undo, temp restore). NO Control page UI yet.
- Phase 4D/8B core: zb_brain.py (root-side, math only), helper BrainHost (advise/ai, gate, handback, brain_* cmds),
  zb/core/ai/{profile,explain,optimizer}.py. tests/plant.py; sim plant mode (sim/plant=1).
- Phase 5 data: helper read_sensors; zb/core/sensors_user.py; zb/core/sensor_catalog.py. NO Sensors page UI yet.
- Phase 6/7 logic: zb/core/validity.py, zb/core/lab.py (Lab, Sweep, Cooldown). zb/zb_load.py.
- Tests in tests/run_all.sh (unit + GUI + helper). test_ai_helper.py is real-time (~8 min).

## Next (Amendment C §C9 build list order)
1 tokens/style/fmt/fonts · 2 icons · 3 shell (nav rail, OverlaySplitView dock, limits row, breakpoint) · 4 gauge v2 states ·
5 pills+automation chips · 6 lane/bell/toasts · 7 components (seg, live value+state chip, placeholders, confirm) · 8 dock ·
9 Live panes · 10 Sessions · 11 Benchmarks · 12 History · 13 Memory · 14 Control (Scenes/Automation/Rules/Laptop) ·
15 ZenCool panel + curve editor · 16 Sensors page · 17 Mod Lab page · 18 AI page + Learn/Evidence · 19 dialogs ·
20 palette + shortcuts · 21 onboarding · 22 light/hc/reduced motion · 23 copy + i18n · 24 release hardening · 25 audit.
Also wire engines into UI: controllers/rules/fanpolicy tick, AI read_sample ai level + zc duty, sensors tiers, lab/sweep.

## Amendment C build — session 3
Done: Control page; AI page (modes, forecast graph, model card, limit ladder, job profiles, timeline, Learn run);
Sensors page (sensor hub, only open categories + pins are read, search, pins to header, Copy as text);
Mod Lab page (ZB-Lab v1 runner, lab runs, before/after A4 PDF in Documents/ZenBench, sweep + chart + best row);
Live stacked panes (6 panes, crosshair tooltip, PL/throttle lines, per-pane values, stats/samples tabs);
command palette Ctrl+K, Ctrl+Z undo, first-run onboarding; icons moved to hicolor layout (recolour on GTK 4.14);
non-homogeneous page stack + tighter rail (fits 1440 x 868); helper ignores ZENBENCH_ROOT under pkexec/sudo.
Not done: French translation (strings are not gettext-wrapped yet), Evidence dialog, light/high-contrast screenshot audit.

## Amendment D — calibration (built)
zb_explore.py (Explorer), helper explore_* commands + guards + 'explore' override marker (handed back on any exit),
AI page Calibration card (calib.py) driving zb_load, lane warning + Stop, close dialog, nav dot.
Tests: test_explore_unit (virtual plant), test_explore_helper (real time), test_gui_explore.
Not built from D: onboarding step 5, PDF section for calibration results, NVMe/battery-temp guards (no cheap source).
