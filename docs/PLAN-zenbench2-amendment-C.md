# ZenBench 2 spec — Amendment C: UI/UX design system and screen specs

Read-only planning: nothing was written or run, apart from a throwaway contrast calculation.

Not fully read:
- Amendment B: I read §§1, 2, 10–13 and 15 up to the start of §15.4. I did not read §§14, 15.4–15.6 or its helper/data/phases sections.
- `window.py`, `history.py`, `recorder.py`, `store.py`, `zencool.py`: I read the structure and the user-facing strings, not every line.
- I viewed `p2-live.png`, `p2-bench.png`, `p2-sess.png`, `p2-hist.png`.

Unverified:
- I could not import `gi` in this sandbox, so GTK/libadwaita/Pango versions and widget availability are unchecked. The spec uses only long-standing widgets plus four newer APIs, each with a stated fallback.
- The icon check ran against this sandbox's Adwaita, not a stock Ubuntu 26.04.
- The WCAG ratios in C2.1 are computed, except the eight rows marked †.

Sections below replace or extend the same-numbered parts of the base spec and Amendments A and B. Everything not mentioned stays as specified.

## Points needing attention before the detail

**Earlier rules this amendment reverses**

| # | Earlier rule | Now | Why |
|---|---|---|---|
| 1 | Header holds an `Adw.ViewSwitcher` with 8–9 pages | Pages move to a 64 px left navigation rail | Nine pages plus Record, chips, bell, rate and menu need more than 1,420 px. Vertical space is the scarce axis, width is not. |
| 2 | Body 775 px; AI page "1080 × 775" | Body is 682 px (860) / 722 px (900); every page is re-budgeted to 1003 × 658 / 1023 × 698 | The always-visible gauge rail costs 132 px; the old numbers predate it. |
| 3 | Sidebar is a `Gtk.Paned`, 340 px, with ten folds | Fixed 328 px "dock" in an `Adw.OverlaySplitView`; five control groups plus one Details fold | The current sidebar already overflows (see `p2-live.png`: "CSV logger" is cut off at 940 px). |
| 4 | Sidebar "Custom ▸" and "Throttle point ▸" are inline folds (Amendment A §1.3) | They are popover buttons | Inline folds push the dock past the no-scroll budget. |
| 5 | Preset labels read PL2 / PL1 ("90 / 75") | All visible limits read sustained / burst = PL1 / PL2 ("75 / 90 W") | The plans and the code disagree: presets say 90 / 75, the gauge and Amendment B say 75 / 90. Keys such as `90_75` do not change. |
| 6 | Accent is blue (`#3d7bd9` / `#5aa9ff`) | Chrome is monochrome; one accent, lime `#c8f55a`, for the primary action and focus ring only | Blue is the clocks hue. Today "Auto", the info lane and selection all look like clock data. |
| 7 | One multi-axis Live graph | Stacked panes, one unit per pane, shared time axis | MHz and V are drawn today with no axis at all. |
| 8 | Page order Live, Sessions, Benchmarks, History, Mod Lab, Sensors, Control, AI, Memory | Grouped: Live, Sensors, Memory · Sessions, Benchmarks, History, Mod Lab · Control, AI | Watch / measure / tune. `PAGE_ORDER` changes to match; stack names and Alt+letter keys do not. |
| 9 | Status strip items 2–8 | Removed: the gauge rail shows them. `Strip.items` stay as hidden labels for compatibility. | Duplicates. |

**Things the builder must check before starting**
- Grep `tests/` for label text containing `90 / 75`, `80 / 75`, `Script (default)`, `Full speed`, `Hold override`. Tests that assert old copy are updated in the same commit as the copy change (C6.5).
- Confirm on the build machine: `Adw.OverlaySplitView`, `Adw.Breakpoint`, `PangoCairo.FontMap.add_font_file`, `Adw.Spinner`. Fallbacks are given where each is used.

**Compatibility contract.** Every attribute in base §1 stays on `Win` with the same semantics. Widgets whose content is now shown elsewhere (for example `live`, `big`, `membig`, `badges`, `st`, `result`, `table`) keep their text and live in the dock's Details fold or stay unparented-but-updated only while their container is mapped.

---

## C1. Critique of the current direction

### Keep

| Item | Why |
|---|---|
| Graphite-blue base `#12161c`, surface `#1a2029`, ink `#e6edf5` | Ink on surface is 13.9:1. Calm, and coloured data stands out. |
| One hue per measurand | Lets the user read a graph without a legend. Extended below with rules for where a hue may appear. |
| Gauge rail on every page, ten cards | It is the product's signature and answers the user's first requirement directly. |
| Warning lane that cannot fold | Correct. Strengthened with actions and an overflow row. |
| All eight limiters always in the same position | Position becomes meaning. Kept, with readable inactive state. |
| Big tabular numbers, small coloured unit | Right hierarchy. |
| Draw only when mapped; `setl`-style skip of unchanged text | Kept and made stricter (C8). |

### Change

| # | Problem (where seen) | Change |
|---|---|---|
| 1 | Header cannot hold nine pages; today only five are shown | Left navigation rail (C3.1) |
| 2 | Sidebar overflows; monospace "Active: script default / MMIO PL1 15 W…" reads as debug output | Dock redesign, 662 px tall, sans with tabular numerals (C3.2) |
| 3 | Blue means clocks, selection, "Auto" and info | Neutral selection; lime accent; info is monochrome |
| 4 | Inactive limit pills use ink at 28 % (2.3:1) | Inactive pills use muted `#8a97a8` (5.5:1) with an outline |
| 5 | Pill names are raw register names (`OTHER/IccMax`, `EC-PROCHOT`) | Display names with the raw name in the tooltip (C4.2) |
| 6 | Sparkline shows as a stray slanted stroke for the first minutes | Hidden until 10 samples; area fill; spec in C4.1 |
| 7 | Gauge has no stale, loading or disconnected look; "—" covers all | Seven states (C4.1) |
| 8 | Live graph: four units on two labelled axes | Panes by unit (C4.5) |
| 9 | Emoji as icons (🔔, ●, 🟢🔴, ⚠, ☆) | Symbolic icons, bundled (C2.6) |
| 10 | History: date truncated to "2026-11-16 …", kind to "b…" | Short date "16 Nov 03:37", kind icon, column widths (C3.6) |
| 11 | Sessions "Now" and History detail are monospace text blocks | Stat tiles and key-value rows |
| 12 | Two filled blue buttons compete (Start session, Cinebench 3 min) | One primary per window region; the dock never has one |
| 13 | Benchmarks: empty black terminal dominates before any run | Empty state in the terminal frame (C4.9) |
| 14 | Rate dropdown shows a bare "1 s" | "Every 1 s" / "Auto" with tooltip |
| 15 | Mixed missing-value text (`n/a`, `–`, `?`) | "—" in all new UI; legacy labels keep `n/a` for tests |
| 16 | Health dialog is a text dump with emoji | Row list with status icons and fix buttons (C3.12) |
| 17 | Nothing shows what automation is doing | Automation chips on the limits row (C3.1, C5) |
| 18 | Light theme forces dark tokens | Full light token set (C2.1) |

---

## C2. Design system

Principle: **colour is data and state; chrome is monochrome.** A measurand hue appears only as a stroke, a track fill, a unit glyph or a series label. A filled container always means state (warn, crit, ok) or the single primary action.

### C2.1 Colour tokens

Defined with `@define-color` in `zb/ui/style.py`, one block per theme, and mirrored as RGB tuples in `zb/ui/tokens.py` (the only place cairo code reads colours). Contrast is against `surface` unless noted; † = estimated, not computed.

**Neutrals**

| Token | Dark | Light | Use | Contrast dark / light |
|---|---|---|---|---|
| `zb_base` | `#12161c` | `#f3f5f8` | window, input wells | — |
| `zb_surface` | `#1a2029` | `#ffffff` | cards, dock groups | — |
| `zb_raised` | `#232b36` | `#e9edf2` | popovers, hovered rows, selected segment | — |
| `zb_hover` | `#2c3644` | `#dde3ea` | hover on raised | — |
| `zb_line` | `#2e3946` | `#d5dbe3` | decorative dividers, card borders | decorative |
| `zb_ctl` | `#5d6b7c` | `#8a95a3` | control boundaries: inputs, sliders, segmented outline, inactive pill outline | 3.0 / 3.0 |
| `zb_ink` | `#e6edf5` | `#141a22` | primary text, values | 13.9 / 17.5 |
| `zb_ink2` | `#b7c2d0` | `#3a4553` | secondary text | 9.1 / 9.7 |
| `zb_muted` | `#8a97a8` | `#5a6676` | labels, captions, axis text | 5.5 / 5.8 |
| `zb_header` | `#161b22` | `#e9edf2` | header bar, nav rail | — |

**Measurands (identity; same key in graphs, gauges, tables)**

| Token | Series keys | Dark | Light | Dark / light contrast |
|---|---|---|---|---|
| `zb_power` | `w`, PL lines | `#f2b63d` | `#946000` | 9.0 / 5.3 |
| `zb_tc` | `tc` (CPU temp line) | `#ff6b6b` | `#d03535` | 5.9 / 5.0 |
| `zb_tb` | `tb` (board line) | `#ff9f45` | `#b4540a` | 8.0 / 5.0 |
| `zb_probe` | `zc_t0…3` | `#5ac8fa` | `#0a6f99` | 8.6 / 5.6 |
| `zb_volt` | `vcore` | `#6bd49b` | `#157347` | 9.0 / 5.9 |
| `zb_clock` | `p_mhz`, `peff` | `#5aa9ff` | `#1863c7` | 6.7 / 5.8 |
| `zb_clock2` | `e_mhz`, `eeff` | `#9ccbff` | `#4a86d8` | 9.7 / 3.7 (lines only) |
| `zb_fan` | `f1`, `zc_rpm` | `#b48cff` | `#6b3fd1` | 6.3 / 6.5 |
| `zb_fan2` | `f2`, `zc_duty` | `#d6c2ff` | `#8f6be0` | 10.2 / 3.9 (lines only) |
| `zb_mem` | `ram` | `#4fd1c5` | `#0b756e` | 8.8 / 5.6 |

**State**

| Token | Dark | Light | Text on the fill | Contrast of that text |
|---|---|---|---|---|
| `zb_crit` | `#ff5d5d` | `#c62828` | dark `#1a0d0d` / light `#ffffff` | 6.3 / 5.6 |
| `zb_warn` | `#f2b63d` | `#f2b63d` | `#241a05` / `#141a22` | 9.4 / 9.6 |
| `zb_ok` | `#57d08a` | `#157347` | `#06210f`† / `#ffffff` | ≥ 7† / 5.9 |
| `zb_crit_tint` | crit 20 % over base = `#412429` | crit 10 % over white = `#f9eaea` | `#ffd2d2` / `#7a1010` | 10.2 / 9.4 |
| `zb_warn_tint` | warn 16 % over base = `#363021` | warn 22 % over white = `#fcefd4` | `#ffe7b3` / `#5c3b00` | 10.8 / 8.9 |
| `zb_info_tint` | `#232b36` | `#e9edf2` | ink | 12.1 / 14.9 |
| `zb_accent` | `#c8f55a` | `#4d7c0f` | `#12161c` / `#ffffff` | 14.4 / 5.0 |
| `zb_accent_text` | `#c8f55a` | `#3f6212` | (as text on surface) | 13.0 / 7.1 |
| `zb_focus` | `#c8f55a` | `#3f6212` | ring | 13.0 / 7.1 |

libadwaita mappings (both themes): `window_bg_color`, `view_bg_color` = base; `card_bg_color`, `popover_bg_color`, `dialog_bg_color` = surface (popover: raised); `headerbar_bg_color`, `sidebar_bg_color` = header; `accent_bg_color` = accent; `accent_fg_color` = text-on-accent; `accent_color` = accent_text; `destructive_bg_color` = crit; `destructive_fg_color` = text-on-crit; `warning_color` = warn; `success_color` = ok; `error_color` = crit.

**Temperature bands (gauge track, unit glyph, sub-line only; the number stays ink)**

| Band | Colour | CPU | Board | ZenCool probe |
|---|---|---|---|---|
| cool | `zb_probe` | < 85 °C | < 60 °C | < 45 °C |
| warm (= warn state) | `zb_tb` | ≥ 85 °C | ≥ 60 °C | ≥ 45 °C |
| hot (= crit state) | `zb_crit` | ≥ throttle point − 3 °C | ≥ 72 °C | ≥ 60 °C |

Bands are discrete. The current continuous blend passes through grey-green and is removed.

**Data-viz rules**
1. A series colour is fixed by its key, never by its position in a legend.
2. One unit per pane. No dual axes, except the AI graph (C4.5), where watts are step lines on a labelled right axis.
3. Second series of the same measurand: lighter token and a 4-2 dash (`zb_clock2`, `zb_fan2`). Third and fourth probes: 1-3 dots, then 6-2-1-2.
4. Line widths: primary 2.0 px, secondary 1.5 px, reference lines (limits, targets) 1 px dashed 4-3 at 70 % alpha.
5. Area fill only under package power, at 10 % alpha, and under gauge sparklines.
6. Grid: 1 px `zb_line`; at most 5 horizontal lines per pane; no vertical grid, ticks only.
7. Never encode state by colour alone: every warn/crit also has an icon or a word.
8. Bands (±2σ): the series colour at 16 % alpha, no outline.
9. Axis and tick text: 11 px `zb_muted`. Units appear once, on the top tick ("90 W"), not on every tick.
10. Exported PNGs use the current theme's tokens and a `zb_base` background.

### C2.2 Type

**Font.** Bundle four static Inter files (Regular 400, Medium 500, SemiBold 600, Bold 700; SIL OFL 1.1) in `zb/ui/fonts/` with `OFL.txt`. They are present on the build machine in `/usr/share/fonts/opentype/inter/`. Register at start with `PangoCairo.FontMap.get_default().add_font_file(path)` when that method exists; otherwise rely on the stack.

| Role | Stack |
|---|---|
| UI | `"Inter", "Adwaita Sans", "Ubuntu Sans", "Cantarell", sans-serif` |
| Mono (terminal, device replies, paths only) | `"Ubuntu Sans Mono", "Adwaita Mono", "DejaVu Sans Mono", monospace` |

Every numeric label has `font-feature-settings: "tnum" 1`. Because a fallback font may lack tabular figures, widths never depend on it: drawn numbers are laid out against a template string (`000.0`, `0000`, `0.000`), and table value columns have a fixed `width-chars`.

**Scale (CSS px)**

| Class | Size / line | Weight | Use |
|---|---|---|---|
| `.zb-display` | 28 / 32 | 700 | gauge value (drawn), result score |
| `.zb-display-s` | 22 / 26 | 700 | gauge value with more than 5 characters; compact gauge |
| `.zb-title` | 20 / 28 | 600 | empty-state heading, dialog heading |
| `.zb-heading` | 15 / 20 | 600 | card and panel titles |
| `.zb-body` | 14 / 20 | 400 | default text |
| `.zb-strong` | 14 / 20 | 600 | lane text, key values |
| `.zb-label` | 13 / 18 | 500 | form labels, buttons, table cells |
| `.zb-num` | 13 / 18 | 500, tnum | numeric table cells |
| `.zb-num-l` | 20 / 24 | 600, tnum | stat tiles |
| `.zb-caption` | 12 / 16 | 400 | captions, gauge label and sub-line, group titles (600) |
| `.zb-tick` | 11 / 14 | 500 | axis ticks, nav labels, badges |
| `.zb-mono` | 13 / 18 | 400 | terminal, raw replies |

No text below 11 px. No all-caps except acronyms and unit-like tokens (PL1, VRM, AI, EC).

### C2.3 Spacing, radii, elevation

| Scale | Values |
|---|---|
| Spacing (`--s`) | 2, 4, 6, 8, 12, 16, 24, 32 px. Card padding 12 (dock groups 8 × 10). Gap between cards 8. Page padding 12. Form row gap 6. |
| Control heights | 30 px in the dock and toolbars, 34 px in pages and dialogs. Minimum pointer target 28 × 28. |
| Radii | 4 (badges, tiles inside cards), 6 (buttons, inputs, segments), 10 (cards, dock groups, gauges), 14 (popovers, dialogs), 999 (pills, chips) |
| Elevation, dark | Level 0 base. Level 1 surface + 1 px `zb_line`. Level 2 (popover, dialog) raised + 1 px `zb_ctl` at 60 % + shadow `0 8px 24px rgba(0,0,0,.45)`. No shadows on cards. |
| Elevation, light | Level 1 adds `0 1px 2px rgba(20,26,34,.06)`. Level 2 shadow `0 8px 24px rgba(20,26,34,.18)`. |

### C2.4 Motion

| Use | Duration | Curve |
|---|---|---|
| Hover, pressed, selection colour | 120 ms | ease-out |
| Popover, fold reveal (`Gtk.Revealer` slide-down), lane row enter/leave | 180 ms | ease-out |
| Gauge entering crit: border alpha 1 → 0.4 → 1, twice | 600 ms total, once | linear |
| Page switch | none (instant) | — |
| Number changes | none (no tweening: it costs redraws and shows values that were never measured) | — |

- No infinite animation anywhere. The recording dot is static red; the elapsed time beside it already changes each second.
- `Adw.Spinner` (fallback `Gtk.Spinner`) only for waits expected under 5 s and only while mapped. Longer waits show static text updated on the sampler tick.
- **Reduced motion:** on start and on `notify::gtk-enable-animations`, set or clear the class `no-motion` on the window. Under `.no-motion` every transition is 0 ms, revealers use `NONE`, and the crit pulse is replaced by the static 2 px border.

### C2.5 Focus, contrast, accessibility

- **Targets (WCAG 2.1 AA):** text ≥ 4.5:1; text ≥ 18.7 px bold or ≥ 24 px ≥ 3:1; control boundaries, icons and graph lines ≥ 3:1; focus ring ≥ 3:1 against both sides. All token pairs above meet this.
- **Focus ring:** 2 px solid `zb_focus`, offset 1 px, radius follows the widget. Drawn widgets (gauges, curve editor, graphs) paint the same ring themselves, inset 1 px.
- **Keyboard:** every control reachable by Tab; F6 / Shift+F6 cycles regions (header → gauge rail → navigation → dock → page). Arrow keys move inside segmented controls, the gauge rail, the nav rail and the curve editor.
- **Gauges** are focusable, role `METER`. Accessible label = name; value text = "57 °C, normal, throttles at 98 °C". Updated only when the text changes and the widget is mapped.
- **High contrast** (`Adw.StyleManager:high-contrast`): class `hc` on the window; `zb_line` becomes `zb_ctl`, `zb_muted` becomes `zb_ink2`, inactive pills gain a 1.5 px outline.
- Tooltips never carry information that is not also reachable by click or focus (gauge popover, C4.1).

### C2.6 Iconography

- Symbolic, 16 px in controls and lane, 20 px in the nav rail. Fill only: use `<path>`, `<rect>`, `<circle>` with no strokes and no `transform` attribute, so GTK's symbolic recolouring works.
- All icons ship in `zb/ui/icons/hicolor/scalable/actions/` under `zb-` names and are registered with `Gtk.IconTheme.add_search_path`, so the Yaru theme cannot substitute different shapes. Adwaita-derived files are copies (CC-BY-SA 3.0 / LGPL-3; credited in About → Legal).

| `zb-` name | Source (Adwaita `-symbolic`) | Used for |
|---|---|---|
| `record` | `media-record` | Sessions, Record |
| `run` | `media-playback-start` | Benchmarks, run |
| `pause`, `stop` | `media-playback-pause`, `-stop` | AI pause, cancel |
| `history` | `view-list` | History |
| `lab` | `applications-science` | Mod Lab |
| `control` | `applications-engineering` | Control |
| `bell`, `bell-off` | `preferences-system-notifications`, `notifications-disabled` | alerts |
| `warn`, `crit`, `info` | `dialog-warning`, `dialog-error`, `dialog-information` | states |
| `ok`, `sync` | `object-select`, `emblem-synchronizing` | applied, sending |
| `lock`, `unlock` | `changes-prevent`, `changes-allow` | AI-owned controls |
| `undo`, `reset` | `edit-undo`, `view-refresh` | |
| `charger`, `battery` | `ac-adapter`, `battery-full-charging` | power source chip |
| `star`, `star-off`, `pin` | `starred`, `non-starred`, `view-pin` | History, Sensors |
| `find`, `add`, `remove`, `trash`, `edit`, `copy`, `save`, `folder`, `more`, `menu` | `edit-find`, `list-add`, `list-remove`, `user-trash`, `document-edit`, `edit-copy`, `document-save`, `folder`, `view-more`, `open-menu` | |
| `dock`, `keyboard`, `about`, `firmware`, `image`, `settings` | `sidebar-show`, `input-keyboard`, `help-about`, `application-x-firmware`, `camera-photo`, `preferences-system` | |

Custom icons (`viewBox="0 0 16 16"`, fill `#2e3436`):

| Name | Content |
|---|---|
| `zb-live` | `<rect x="2" y="9" width="3" height="5" rx="1"/><rect x="6.5" y="3" width="3" height="11" rx="1"/><rect x="11" y="6" width="3" height="8" rx="1"/>` |
| `zb-sensors` | `<path fill-rule="evenodd" d="M5 3.5h6A1.5 1.5 0 0 1 12.5 5v6a1.5 1.5 0 0 1-1.5 1.5H5A1.5 1.5 0 0 1 3.5 11V5A1.5 1.5 0 0 1 5 3.5zM6 6v4h4V6z"/>` plus eight pins: rects 2 × 1 at (1.5, 5.5), (1.5, 9.5), (12.5, 5.5), (12.5, 9.5) and 1 × 2 at (5.5, 1.5), (9.5, 1.5), (5.5, 12.5), (9.5, 12.5) |
| `zb-memory` | `<path fill-rule="evenodd" d="M2 4h12a1 1 0 0 1 1 1v5a1 1 0 0 1-1 1H2a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1zM3.5 6v3h2V6zM7 6v3h2V6zM10.5 6v3h2V6z"/>` plus four rects 2 × 2 at y 12, x 2.5, 5.5, 8.5, 11.5 |
| `zb-ai` | `<path d="M8 1l1.6 5.4L15 8l-5.4 1.6L8 15l-1.6-5.4L1 8l5.4-1.6z"/>` |
| `zb-bolt` | `<path d="M9.5 1 3.5 9h4l-1 6 6-8h-4z"/>` |
| `zb-thermo` | `<path d="M8 1.5a1.75 1.75 0 0 1 1.75 1.75V8.9a3.25 3.25 0 1 1-3.5 0V3.25A1.75 1.75 0 0 1 8 1.5z"/>` |
| `zb-fan` | `<circle cx="8" cy="8" r="1.4"/>` plus three blades: `M8 7C6.2 5.6 5.6 3.2 7 1.6C9 1 10.6 2.6 10.1 4.6C9.8 5.8 9.1 6.6 8 7Z`, `M8.87 8.5C10.98 7.64 13.36 8.32 14.04 10.33C13.56 12.37 11.38 12.95 9.89 11.52C9.01 10.66 8.66 9.65 8.87 8.5Z`, `M7.13 8.5C6.82 10.76 5.04 12.48 2.96 12.07C1.44 10.63 2.02 8.45 4.01 7.88C5.19 7.54 6.24 7.75 7.13 8.5Z` |

### C2.7 Shortcuts (AZERTY-safe)

Rule: letters, comma, function keys, navigation keys, Escape, Enter, Space, Delete only. No digits (they need Shift on AZERTY), no `. / [ ] + - =`, no AltGr. Matching is by keyval. The window controller runs in the bubble phase, so a focused entry keeps Ctrl+Z, Ctrl+A and typing.

| Keys | Action | Status |
|---|---|---|
| Ctrl+PgUp / PgDn | previous / next page (visual order) | existing |
| Alt+L, N, M, S, B, H, A, C, I | Live, Sensors, Memory, Sessions, Benchmarks, History, Mod Lab, Control, AI | existing |
| Ctrl+R / Ctrl+M / Ctrl+L / Ctrl+B / Ctrl+F / Ctrl+E | session / marker / CSV log / re-run / filter / export | existing |
| Ctrl+, · F1 · F9 · Ctrl+Q | Settings · shortcuts · dock · quit | existing |
| F8 / Shift+F8 | pause AI auto / back to my script | existing |
| Ctrl+Shift+C / A | terminal copy / select all | existing |
| **Ctrl+K** | command palette (C4.10) | new |
| **Ctrl+Z** | undo last control change (outside text fields) | new |
| **F6 / Shift+F6** | next / previous region | new |
| **Ctrl+Shift+A** outside the terminal | open alerts popover | new |
| **F5** | re-run Health check (in the Health dialog) | new |
| **F11** | fullscreen | new |
| **Escape** | close popover or dialog; in the curve editor, cancel the drag | new |

The shortcuts dialog becomes a two-column list grouped Navigation / Recording / Control / AI / General. Use `Adw.ShortcutsDialog` if present, else a `Gtk.Grid` in an `Adw.Dialog`.

### C2.8 CSS classes and selectors

`style.py` is split into `TOKENS_DARK`, `TOKENS_LIGHT` and `RULES`. One provider is loaded with tokens + rules and reloaded on `Adw.StyleManager::notify::dark`.

| Selector | Purpose |
|---|---|
| `window.zb` (+ `.no-motion`, `.hc`, `.narrow`) | root; `.narrow` set by the ≤ 1100 breakpoint |
| `headerbar.zb-header` | header |
| `.zb-nav`, `.zb-nav button.zb-navitem` (+ `:checked`, `.dot-warn`, `.dot-crit`, `.dot-rec`, `.dot-info`) | navigation rail |
| `.zb-rail` | gauge rail container (gauges are drawn) |
| `.zb-limits`, `label.zb-pill` (+ `.on`, `.sev-crit`, `.sev-warn`, `.sev-info`) | limits row |
| `.zb-auto`, `button.zb-chip` (+ `.lock`, `.dot`) | automation chips, header chips |
| `.zb-lane`, `.zb-lane-row` (+ `.crit`, `.warn`, `.info`) | warning lane |
| `.zb-dock`, `.zb-group`, `.zb-group-title`, `.zb-group-summary`, `.zb-sevdot` | dock |
| `.zb-seg`, `.zb-seg > button` (+ `:checked` or `.on`) | segmented control |
| `.zb-statechip` (+ `.pending`, `.sending`, `.applied`, `.refused`, `.mismatch`, `.locked`, `.na`) | live-value state chip |
| `.zb-card`, `.zb-tile`, `.zb-tile-k`, `.zb-tile-v` | cards and stat tiles |
| `.zb-table`, `columnview.zb-table`, `.zb-th`, `.zb-td-num` | tables |
| `.zb-empty`, `.zb-error`, `.zb-wait` | state placeholders |
| `button.zb-primary` | the single primary action (adds to `suggested-action`) |
| `.zb-better`, `.zb-worse`, `.zb-noise`, `.zb-invalid` | comparison cells (replace `.better` etc.; old names stay as aliases) |
| `.s-w`, `.s-tc`, `.s-tb`, `.s-probe`, `.s-vcore`, `.s-p`, `.s-e`, `.s-f1`, `.s-f2`, `.s-ram` | series colour on legend swatches and row labels |

Key rules the builder copies verbatim:

```css
window.zb, window.zb label, window.zb button, window.zb entry { font-family: "Inter","Adwaita Sans","Ubuntu Sans","Cantarell",sans-serif; font-size: 14px; }
window.zb *:focus-visible { outline: 2px solid @zb_focus; outline-offset: 1px; }
.zb-seg { background: @zb_base; border: 1px solid @zb_ctl; border-radius: 6px; padding: 1px; }
.zb-seg > button { min-height: 26px; padding: 0 10px; border-radius: 5px; background: none; color: @zb_ink2; font-size: 13px; font-weight: 500; box-shadow: none; }
.zb-seg > button:hover { background: alpha(@zb_ink, .06); }
.zb-seg > button:checked, .zb-seg > button.on { background: @zb_raised; color: @zb_ink; font-weight: 600; box-shadow: inset 0 0 0 1px @zb_ctl; }
label.zb-pill { font-size: 12px; font-weight: 600; padding: 2px 9px; border-radius: 999px; color: @zb_muted; border: 1px solid @zb_ctl; }
label.zb-pill.on.sev-crit { background: @zb_crit; border-color: @zb_crit; color: @zb_on_crit; }
label.zb-pill.on.sev-warn { background: @zb_warn; border-color: @zb_warn; color: @zb_on_warn; }
label.zb-pill.on.sev-info { background: @zb_raised; border-color: @zb_ink2; color: @zb_ink; }
.zb-lane-row { min-height: 30px; padding: 0 10px; border-radius: 8px; font-weight: 600; }
.zb-lane-row.crit { background: @zb_crit_tint; color: @zb_crit_tint_fg; border: 1px solid alpha(@zb_crit,.65); }
.zb-lane-row.warn { background: @zb_warn_tint; color: @zb_warn_tint_fg; border: 1px solid alpha(@zb_warn,.55); }
.zb-lane-row.info { background: @zb_info_tint; color: @zb_ink; border: 1px solid @zb_line; }
button.zb-primary { background: @zb_accent; color: @zb_on_accent; font-weight: 600; }
switch:checked { background: @zb_ink2; } switch:checked > slider { background: @zb_base; }
window.zb.no-motion * { transition: none; animation: none; }
```

Limit severity: EC throttle, Thermal, VRM hot = `sev-crit`; VRM current, Current max, PL1, PL2 = `sev-warn`; Turbo max = `sev-info` (it is normal operation, so it is not coloured as a warning).

---

## C3. Shell, pages and dialogs

Wireframes are drawn at 1420 × 860. For 1440 × 900, each page states what grows. Rule for all pages: fixed-size regions keep their size; the region marked ↕ takes extra height and ↔ takes extra width.

### C3.1 Shell

```
 0      64             393                                                                     1420
┌───────────────────────────────────────────────────────────────────────────────────────────────┐ 0
│ ● Record │ Script · 75 / 90 W │ ⏻ 77 % │  [pin] [pin]            🔔 2 │ ZB 0.3 % · 98 MB │ Auto ▾ │ ≡ │ – □ × │ 46
├───────────────────────────────────────────────────────────────────────────────────────────────┤ 46
│  8 px                                                                                         │
│ ┌Package─┐┌CPU temp┐┌Board──┐┌Core V─┐┌P clock┐┌E clock┐┌Fan 1──┐┌Fan 2──┐┌Memory─┐┌ZenCool┐ │ 84
│ └────────┘└────────┘└───────┘└───────┘└───────┘└───────┘└───────┘└───────┘└───────┘└───────┘ │
│ Limited by (EC throttle)(Thermal)(VRM hot)(VRM current)(Current max)(PL1·0:42)(PL2)(Turbo max)│ 28
│                                             Automation  [Rule: VRM hot → max · 2:10] [+2]     │
│ ▲ The charger can't keep up: the battery is supplying 6.2 W.           since 03:37  [Details] │ lane, 0–4 rows × 34
├────┬──────────────────┬───────────────────────────────────────────────────────────────────────┤ 178
│Live│ Controls   ↶  ⟲  │                                                                       │
│Sens│ Session          │   page 1027 × 682   (content 1003 × 658 inside 12 px padding)         │
│Mem │ Scenes           │                                                                       │
│────│ Power limits     │                                                                       │
│Sess│ Fans             │                                                                       │
│Bnch│ ZenCool          │                                                                       │
│Hist│ Details ▸        │                                                                       │
│Lab │                  │                                                                       │
│────│                  │                                                                       │
│Ctrl│                  │                                                                       │
│ AI │                  │                                                                       │
│    │                  │                                                                       │
│ ♥  │                  │                                                                       │
│ ⚙  │                  │                                                                       │
└────┴──────────────────┴───────────────────────────────────────────────────────────────────────┘ 860
```

At 1440 × 900 the same drawing holds with these numbers:

| Region | 1420 × 860 | 1440 × 900 |
|---|---|---|
| Header | 46 | 46 |
| Rail block (8 + 84 + 6 + 28 + 6) | 132 | 132 |
| Body | 682 | 722 |
| Gauge card width (10 cards, 8 px gaps, 10 px margins) | 132.8 | 134.8 |
| Nav / dock / page | 64 / 328 / 1027 | 64 / 328 / 1047 |
| Page content | 1003 × 658 | 1023 × 698 |

A real maximised window on the 1440 × 900 panel is about 1440 × 868 with the top bar, less if the Ubuntu dock is shown. Because every layout is fluid between the two specified sizes and the ≤ 1100 breakpoint, no separate layout is needed.

**Header (46 px), left to right**

| # | Item | Spec |
|---|---|---|
| 1 | Record toggle | `zb-record` icon + "Record". Recording: red dot, "0:42 · build + emulator" (name ellipsised at 18 chars). `Strip.rec`. |
| 2 | Control chip | `button.zb-chip`; text per Amendment B §1.2 with the new order: `Script · 75 / 90 W`, `75 / 90 W · hold`, `AI · steady all-core · your script`… Click opens the control popover (B §1.2). |
| 3 | Power-source chip | `zb-charger` or `zb-battery` icon + "77 %". Tooltip: charger watts contract, charge limit. Warn tint while the battery is assisting. |
| 4 | Pinned sensors | 0–4 chips "name value unit", centre area. Hidden first when space runs out. |
| 5 | Bell | `zb-bell` + count badge (C4.4) |
| 6 | Overhead chip | `ZB 0.3 % · 98 MB`, muted; `oh_lbl` |
| 7 | Rate | `int_dd`: "Every 1 s", "Every 2 s", "Every 5 s", "Auto" (indexes unchanged) |
| 8 | Menu | Settings, Health check, Keyboard shortcuts, Command palette, Open data folder, About ZenBench |

**Navigation rail (64 px)**: `Gtk.Box.zb-nav` of `Gtk.ToggleButton.zb-navitem` (one group), each 56 × 50: 20 px icon over an 11 px label. Two 1 px separators between the groups. Bottom, pinned: Health (icon shows the worst check: ok / warn / crit) and Settings. A 6 px dot at the icon's top right shows page state:

| Page | Dot |
|---|---|
| Sessions | red while recording |
| Benchmarks | ink while a run is in progress |
| Mod Lab | ink while a protocol or sweep runs |
| Sensors | warn/crit when a pinned sensor crosses its threshold |
| Memory | warn/crit with the memory warning |
| Control | warn when a change was refused in the last 60 s, Hold is paused, or a rule is active (info) |
| AI | accent when a recommendation is ready; crit when `AI stopped` |

**Limits row (28 px).** Left: "Limited by" + eight pills (C4.2); when none is active, a ninth muted label "Not limited". Right-aligned: "Automation" + up to two chips + an overflow chip "+n" (C5.2).

**≤ 1100 px wide** (`Adw.Breakpoint`, condition `max-width: 1100sp`; adds class `narrow`):
- Nav rail: 48 px, icons only, labels become tooltips.
- Dock: `OverlaySplitView.collapsed = true`. Hidden by default; F9 or the header's new dock button slides it over the page.
- Gauge rail: two rows of five compact cards, 56 px each (label + value + unit + track; no sparkline, no sub-line). Rail block becomes 8 + 56 + 6 + 56 + 6 + 28 + 6 = 166.
- Limits row: automation chips collapse to one chip "n active".
- Header: pins hidden, overhead chip hidden (still in Health), power-source chip icon + number only.
- Minimum window size 960 × 600. Below 682 px of body height, pages scroll vertically; nothing is removed.

### C3.2 Dock (328 px, 8 px padding, 6 px gaps)

```
┌ Controls                         [↶ Undo] [⟲ Defaults ▾]┐ 28
├ Session                                        ● 0:42  ┤
│ [Session name......................] [ Start ]         │ 100
│ [Marker note.......................] [ Add  ]          │
├ Scenes                                        Edit…    ┤
│ [Max cooling] [Quiet dev ] [Benchmark ]                │ 96
│ [Stock      ]                                          │
├ Power limits                              Hold (●━)    ┤
│ [ Script | 75 / 90 | 75 / 80 | More ▾ ]                │ 136
│ Now: your script · 75 / 90 W · 448 s                   │
│ Applied 14:02:11                                       │
│ [ Custom… ]            [ Throttle at 98 °C… ]          │
├ Fans                          Both: [Auto] [Full]      ┤
│ Fan 1  [ Auto | Full | Policy ]            2695 rpm    │ 118
│ Fan 2  [ Auto | Full | Policy ]               0 rpm    │
│ Both auto · 2695 / 0 rpm                               │
├ ZenCool                          connected · v1.1      ┤
│ [ Auto | Quiet | Max | Fixed | Curve ]                 │ 102
│ VRM plate 34.5 °C                                      │
│ Blower 3100 rpm · 40 %                                 │
├ Details ▸                         19 W · 57 °C · 7.8 GB┤ 30
└────────────────────────────────────────────────────────┘ total 662 ≤ 682
```

| Group | Rules |
|---|---|
| Toolbar | Undo is insensitive when the stack is empty; tooltip names the change. Defaults menu: Power, Fans, ZenCool, All. "All" uses the confirmation pattern. |
| Session | Summary on the title row while recording. The last-events list moves to the Sessions page and the bell. `side_sess_name`, `side_sess_btn`, `side_mark` unchanged. |
| Scenes | Up to 6 quick scenes, 3 columns. Active scene has `.on`. |
| Power limits | `pw_btns` in a `.zb-seg`. `pw_active` is the "Now" line; `pw_info` the state line (space always reserved). `pw_warn` shows inside the group and in the lane. "Custom…" opens a popover (300 px) with the Amendment A custom row; "Throttle at N °C…" opens the throttle-point popover. In AI auto: lock line replaces the state line. |
| Fans | `fan_btns[tag] = (full, auto)` kept; `fan_policy_btns[tag]` added. "Both" buttons are `fan_btns['fan']`, small, on the title row. `fan_lbl` is the last line. |
| ZenCool | Fixed: a slider row (34 px) appears under the modes. Heavy rule: the title-row summary becomes "heavy work · 100 %". Alarm: line 3 becomes a warn/crit row (and the lane). Hidden when `zencool.enabled` is false. |
| Details | One fold. Open: a `.zb-seg` "Readings / Memory / Limits / System / CSV log" over a `Gtk.Stack` holding the legacy widgets (`big`, `live`, `assist`; `membig`, `mem_bar`, `memv`, `mem_warn`; `badges`; `st`, `chg_btns`, `chg_lbl`; `log_start`, `log_stop`, `log_lbl`). Only the visible stack child is updated. The dock may scroll while Details is open. |
| Helper bar | `hbar` appears above the toolbar only when the helper is not running (the same message is in the lane with a Start helper button). |

Fold state keys in `ui.folds`: `session, scenes, power, fans, zencool, details` (all but `details` default open). Old keys are ignored. A folded group shows its severity dot and its summary text (C5.3).

### C3.3 Live (`log`)

```
┌ [ 5 min | 15 min | 60 min ]  Show [Temperature][Power][Clocks][Voltage][Fans][Memory]   [Reset] [Save image] ┐ 32
├───────────────────────────────────────────────────────────────────────────────────────────────┤
│ 100 °C ─────────────────────────────────────────────── throttle 98 ╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌ │
│  Temperature     CPU ──  Board ──  VRM plate ╌╌                              57 · 41 · 34.5 °C │ ↕ 134
│  30                                                                                           │
│  90 W ───────────────────────────────────────────────── PL2 90 ╌╌   PL1 75 ╌╌                 │
│  Power           Package ▁▂▃▅                                                        18.7 W   │   100
│  5000 MHz                                                                                     │
│  Clocks          P ──  E ╌╌                                                     708 · 450 MHz │    90
│  1.5 V   Voltage  Core ──                                                            0.827 V  │    62
│  −5 min        −4           −3           −2          −1      ▏▏   ▏ events             now    │    16
├───────────────────────────────────────────────────────────────────────────────────────────────┤
│ [ Statistics | Samples ]   since 03:31                                                        │    26
│              now    min    avg    max  │              now    min    avg    max                │
│ Package W   18.7   17.1   31.3   45.6  │ Memory GB    7.8    7.8    8.0    8.2                │ 182
│ CPU °C        57     57     74     90  │ VRM plate °C  —      —      —      —                 │
│ Board °C      41     41     46     51  │ Blower rpm    —      —      —      —                 │
│ P clock MHz  708    708   2032   3772  │ …                                                    │
└───────────────────────────────────────────────────────────────────────────────────────────────┘
```

- Pane toggles map to `ui.graph_series`: Temperature = `tc`, `tb`, `zc_t*`; Power = `w`; Clocks = `p_mhz`, `e_mhz`; Voltage = `vcore`; Fans = `f1`, `f2`, `zc_rpm`; Memory = `ram`. Default on: the first four.
- Pane heights share the ↕ space in weights 3 : 2 : 2 : 1 : 1 : 1, minimum 56 px. With all six on at 860, panes are 96 / 64 / 64 / 56 / 56 / 56.
- Each pane: name and legend at left, current values at right (ink, tnum), limits as reference lines with a label at the right end.
- Hover: one crosshair across all panes; a single tooltip lists time and every visible series value. Event ticks (2 × 9 px, severity colour) sit on the time axis; hover shows the event text.
- Statistics: two blocks of up to six rows. Samples tab: the existing `table` label (last 14 rows), with the empty text from C6.5. `mm_lbl` stays as the plain-text copy.
- "Save image" writes the PNG and shows a toast with Show in Files; `png_lbl` keeps the path.
- 1440 × 900: panes gain 40 px, width 20 px.

### C3.4 Sessions (`sess`)

```
┌ Record a session ────────────────────────┐ ┌ Now ─────────────────────────────────────────────┐
│ Name    [Android build + emulator......] │ │ ● Recording · build + emulator                   │
│ Setup   [pad + copper v2 ▾] [New…]       │ │ ┌Elapsed─┐┌Samples┐┌Avg power┐┌Max power┐┌Max CPU┐│
│ Tags    [........................]       │ │ │ 0:12:40││  760  ││ 31.3 W  ││ 45.6 W  ││ 90 °C ││ 236
│ Notes   [........................]       │ │ └────────┘└───────┘└─────────┘└─────────┘└───────┘│
│ Ambient [  ] °C     Scene [None ▾] ☑ Restore after │ Limited for   PL1 2:10 · Thermal 0:04    │
│ ☐ Also write a CSV file                  │ │ ZenCool       hottest probe 41.5 °C              │
│ [ Start recording ]  [ Stop ]            │ │ Top apps      clang 310 s · qemu 120 s · …       │
└──────────────────────── 440 ─────────────┘ └──────────────────────────────────────── ↔ 555 ───┘
┌ [Marker note (Ctrl+M)...........................................................] [Add marker] ┐ 34
┌ Events                                             [ All | Warnings | Markers ]               ┐
│ 03:37:52  ·  PL2 limit ended                                                                  │ ↕ 372
│ 03:37:49  ·  Limited by Turbo max                                                             │
└───────────────────────────────────────────────────────────────────────────────────────────────┘
```

- "Start recording" is the page's primary button. Not recording: the Now card shows the empty state "Not recording" (C4.9).
- Events is a `Gtk.ListView` (time, severity icon, text), newest first, 200 rows. `now_lbl` and `timeline` labels stay as hidden text mirrors, updated only while this page is mapped.
- 1440 × 900: Events +40 px.

### C3.5 Benchmarks (`bench`)

```
┌ [Cinebench 3 min] [Cinebench 10 min] [7-Zip] [Geekbench] [Blender] │ [Stress test] [3 min ▾]  [Custom ▾] [Queue…] ┐ 34
│ Label [pad-v2....]  Notes [......................................]  Setup [pad + copper ▾] [+] [Paths]      │ 34
│ Scene [None ▾] ☑ Restore   ☐ Wait for ≤ [50] °C   Repeat [1]   ☐ Fans at full during the run     [Cancel] │ 34
│ ● Charger   ● Start 46 °C   ● Background 3 %   ● Performance profile   ● Limits agree   ○ ZenCool        │ 26 pre-flight
├───────────────────────────────────────────────────────────────────────────────────────────────┤
│ Cinebench R23 · 3 min · pad-v2                                              Validity 92 clean │
│ 14 820 pts      +3.1 % vs baseline      +0.4 % vs last (within noise)                         │ 104 result card
│ Limited by PL1 2:10 · Thermal 0:04      avg 74.8 W · max 90 °C · kernel log clean   [Copy] [Open in History] │
├───────────────────────────────────────────────────────────────────────────────────────────────┤
│ terminal (VTE)                                                                                │ ↕ 386
└───────────────────────────────────────────────────────────────────────────────────────────────┘
```

- Benchmark buttons run on click, as today. Cinebench 3 min is the primary. While running: all run buttons insensitive, Cancel becomes destructive, the result card shows the waiting state "Cinebench R23 · running 1:12" with a determinate bar when the duration is known.
- Pre-flight dots: ok / warn / muted (unknown), each with a tooltip sentence. Informational only.
- Before the first run the terminal frame shows the empty state.
- The `result` label keeps its legacy text and is not shown; `copy_btn` copies it.
- 1440 × 900: terminal +40 px.

### C3.6 History (`cmp`)

```
┌ [ Runs | Compare ]  [🔍 Filter (Ctrl+F)......]  [All kinds ▾] [Any setup ▾] [Any date ▾] ☐ Hide invalid ☐ Starred   18 runs  [Import CSV…] ┐ 34
├──────────────────────────────────────────────────────────┬────────────────────────────────────┤
│ ★  Date          Name                Label    Score    Δ    Validity │ Cinebench R23 3 min · h-base    │
│ ☆  16 Nov 03:37  ▶ Cinebench R23     h-two    14 820  +3.1 %   92    │ [☆] [Baseline] [Edit] [Export] [🗑]│ 34
│ ★  16 Nov 03:31  ▶ Cinebench R23     h-base   14 370  base     95    │ Score 14 370 pts · validity 95   │
│ ☆  16 Nov 03:24  ● build + emulator                            —     │ Setup pad + copper v2            │
│ …                                                                    │ Avg 74.8 W · max 90 °C           │
│                                                         ↕ 612        │ Limited by PL1 71 % · Thermal 2 %│
│                                                                      │ ┌ replay graph 380 × 200 ───────┐│
│                                                                      │ └───────────────────────────────┘│
│                                                                      │ Conditions ▸  Events ▸  Top apps ▸│
└────────────────────────────── ↔ 591 ─────────────────────────────────┴────────────── 400 ───────────────┘
```

- Column widths: star 28, Date 104, Name 170 (kind icon inside), Label 90, Score 76 (right), Δ 64 (right, `.zb-better` / `.zb-worse` / `.zb-noise`), Validity 59. Further columns (Setup, Avg W, Max °C, Limited by, Notes) follow and scroll horizontally; with the dock hidden (F9) all fit.
- Nothing selected: the detail pane shows the empty state "Select a run".
- Delete uses a toast with Undo (soft delete), not a dialog.
- Compare view: the existing controls and `cmp_grid` on the left ↔, trend chart (C4.5) on the right 400 px.
- 1440 × 900: list +20 px wide, +40 px tall.

### C3.7 Mod Lab (`lab`)

```
┌ Protocol ──────────────── 300 ┐ ┌ Steps ───────────── 300 ┐ ┌ Lab runs ─────────────── ↔ 379 ┐
│ Setup   [pad + copper v2 ▾]   │ │ ✓ Pre-check       0:02  │ │ Date    Setup     Steady  °C/W  │
│ Scene   [None ▾]              │ │ ✓ Cooldown        2:10  │ │ 16 Nov  pad v2    81 °C   0.61  │
│ Ambient [  ] °C               │ │ ● Idle baseline   0:31  │ │ 12 Nov  stock     93 °C   0.78  │ 296
│ Load    [10] min              │ │ ○ Load           10:00  │ │ …                               │
│ ☐ Add Cinebench 10 min        │ │ ○ Recovery        3:00  │ │                                 │
│ [ Run protocol ]  [Cancel]    │ │ ○ Report                │ │ [Before / after report]         │
└───────────────────────────────┘ └─────────────────────────┘ └─────────────────────────────────┘
┌ Sweep ───────────────────────────────────────────────────────────────────────────────────────┐
│ ( Presets | Range )  ☑ 45/90 ☑ 55/90 ☑ 65/90 ☑ 75/90    [3] min per step       [ Run sweep ] │ ↕ 354
│ ┌ result table 420 ───────────────┐ ┌ chart: score and steady °C against sustained watts ───┐│
│ │ Limits   Score  Steady  Thermal │ │                                              ★ best   ││
│ └─────────────────────────────────┘ └────────────────────────────────────────────────────────┘│
└───────────────────────────────────────────────────────────────────────────────────────────────┘
```

Step states: ○ pending (muted), ● running (ink, elapsed counts up), ✓ done, ⚑ done with a flag (warn), ✕ aborted (crit, reason beside it). Range mode shows "From [45] to [75] W, step [5], burst [90] W". Only one of Run protocol / Run sweep is primary: the one last used (`lab.last_action`, default protocol).

### C3.8 Sensors (`sens`)

```
┌ [🔍 Search sensors (Ctrl+F)........]  [Expand all] [Collapse all]  ☐ Pinned only   Min/max since 03:31 [Reset]  [Copy as text] ┐ 34
├───────────────────────────────────────────────────────────────────────────────────────────────┤
│ 📌  Name                         Value      ▕ range bar ▏        Min      Max      Avg   Unit │ 28
│ ▾ Pinned (2)                                                                                  │
│ ▾ Temperatures (24)                                                                           │ ↕ 596
│ 📌   CPU package                    57      ▕████░░░░░░▏│          46       90       71   °C  │
│      Hottest core                   59      ▕████░░░░░░▏│          47       92       73   °C  │
│ ▾ Throttling (31)                                                                             │
│ ▸ Power (9)   ▸ Power limits (18)   ▸ Clocks (30)   …                                         │
│ ▸ Not available on this laptop (8)                                                            │
└───────────────────────────────────────────────────────────────────────────────────────────────┘
```

- Column widths: pin 32, Name ↔ (min 300), Value 90 right, bar 180, Min / Max / Avg 80 each right, Unit 51. Row height 26.
- Bar: 4 px track in the category's measurand colour, min and max ticks, warn/crit ticks from the catalogue. Value text turns warn/crit colour with an icon in the pin column's neighbour cell.
- A collapsed category header shows a severity dot and count when any child is in warn or crit ("Temperatures (24) ▲ 1").
- Empty search: "No sensor matches “xyz”" with a Clear search button.

### C3.9 Control (`ctl`)

Top bar (34 px): `.zb-seg` **Scenes | Automation | Rules | Laptop | ZenCool**, then right-aligned `Save current as scene…`, `Undo`, `All defaults`. Under it, one line (18 px, muted): the last change, e.g. "14:02:11 · Power limits: your script → 75 / 90 W · applied". The selected section is saved in `ui.control_section`. Section area: 1003 × 598 (↕ +40 at 900).

**Scenes**

```
┌ Scenes ──────────────────────────────────────────────────────────────── [New scene] ┐
│ Max cooling    Fan 1 full · Fan 2 auto · ZenCool max · 75 / 90 W     ● quick  [Apply] [Edit] [⋯] │ 44 per row
│ Quiet dev      Fans auto · ZenCool quiet · your script                ● quick  [Apply] [Edit] [⋯] │
│ Benchmark  ✓ active since 14:02 …                                                                 │
└───────────────────────────────────────────────────────────────────────────────────────────────────┘
```
`⋯` = Duplicate, Delete (toast with Undo). Applying shows per-key results in a toast; any refusal also appears as a 60 s line under the row.

**Automation**: one card, five rows (`Adw.ComboRow` style): At startup · When the charger is plugged in · When the charger is unplugged · At benchmark start · At session start. Each: scene dropdown (default None) and, for the last two, "Restore after". Caption under the unplug row: "Your script always runs first when the charger is unplugged. Scenes here can't set limits above it."

**Rules**

```
┌ Rules ────────────────────────────────────────────────────────────────── [New rule] ┐
│ (●━) VRM plate hot → ZenCool max     when hottest probe ≥ [55] °C for [5] s · release [60] s    idle        [Edit] │
│ (━○) Heavy load → Fan 1 full         when package ≥ [45] W for [10] s · release [60] s          off         [Edit] │
│                                      keeps full sampling on                                                       │
└───────────────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```
State cell: off (muted) · idle · "active 2:10" (ink, with dot). Inline spins apply on the next tick. Drag handle at the far left reorders priority (keyboard: Alt+Up / Alt+Down).

**Laptop** (two columns; scrolls only while a policy editor is open)

```
┌ Power limits ──────────────────────────── 560 ┐ ┌ Throttle point ───────────────────── 431 ┐
│ Presets                                       │ │ Throttle at  ━━━━━━━━━●━━  [98] °C       │
│ ● Your script     75 / 90 W   448 s  [Apply]  │ │ Script default 98 °C (offset 2)  [Default]│ 104
│ ○ 75 / 90         448 s              [Apply]  │ │ ✓ Applied 14:02:11 · 41 °C below it now  │
│ ○ 75 / 80         448 s              [Apply]  │ └──────────────────────────────────────────┘
│ ○ 65 / 90 …  (list, 5 rows visible, scrolls)  │ ┌ Laptop fans ─────────────────────────────┐
│ Custom                                        │ │ Fan 1 [ Auto | Full | Policy ]  2695 rpm │
│ Sustained  ━━━━━━━━━━━━●━━▒▒  [75.0] W        │ │   Policy: auto · full when CPU ≥ 80 °C   │
│ Burst      ━━━━━━━━━━━━━━●▒▒  [90.0] W        │ │   or package ≥ 45 W          [Edit policy]│ 190
│ Window     [448 s ▾]   (●━) Live  [Apply]     │ │ Fan 2 [ Auto | Full | Policy ]     0 rpm │
│ ✓ Applied 14:02:11            [Save as preset…]│ │   …                                      │
│              Requested   MMIO    MSR          │ │ Only full and auto exist on this laptop. │
│ Sustained      75.0      75.0    75.0   ✓     │ └──────────────────────────────────────────┘
│ Burst          90.0      90.0    90.0   ✓     │ ┌ Charge limit ────────────────────────────┐
│ Window         448       448     448    ✓     │ │ [ 60 % | 80 % | 100 % ]   ✓ 80 % set     │  70
│ (●━) Hold limits while ZenBench is open       │ └──────────────────────────────────────────┘
│ Range 5–75 / 90 W. Extended range is off.     │ ┌ CPU energy preference ───────────────────┐
│                          [Back to your script]│ │ [Performance|Balanced perf.|Balanced|Power]│ 96
└───────────────────────────────────────────────┘ │ [Default]  ✓ …  The power-profiles service│
                                                  │ may change this.                          │
                                                  └──────────────────────────────────────────┘
```
- Sliders use the live-value component (C4.8). The hatched end (▒) is the guarded zone when extended range is on.
- "Edit policy" expands in place: "Full when" rows (metric, operator, value; up to 3; any), "for [5] s"; "Back to auto when" rows (all), "for [30] s"; minimum on / off seconds; a one-line state readout "Now: auto. Goes full when CPU ≥ 80 °C for 5 s (now 57 °C)."

**ZenCool**

```
┌ Controller ─────────────────────── 440 ┐ ┌ Software curve ───────────────────────────── 551 ┐
│ ● Connected · ZenCool v1.1 · ttyUSB0   │ │ [VRM default ▾] [New][Duplicate][Rename][Delete]  │
│ 2 probes · [Rescan] [Reconnect]        │ │ Input [Hottest probe ▾]                           │
│ Mode [Auto|Quiet|Max|Fixed|Curve]      │ │ ┌ curve editor 420 × 220 ───────┐  Point  °C   %  │
│ Fixed  ━━━━━●━━━━━━  [40] %  ✓ Applied │ │ │100 %              ●───────    │   1    35    0  │
│   ▲ Below 30 % a stopped blower isn't  │ │ │            ●                  │   2    40   30  │ 300
│     detected.                          │ │ │      ●          ┊ 65 °C panic │   3    50   60  │
│ Firmware curve  start [45] full [60] °C│ │ │ ●      ▏now 41.5 °C → 35 %    │   4    58  100  │
│ (●━) Send CPU watts                    │ │ └───────────────────────────────┘  [Add point]    │
│ (●━) Blower at 100 % in heavy work     │ │ Hysteresis [2.0] °C  Smoothing [3] s  Step [5] %  │
│      from [40] W (30 s average)        │ │ Minimum running speed [30] %                      │
│ (●━) Keep that rule when ZenBench is   │ │ Boosts  package ≥ [75] W → [100] %  [−]           │
│      closed                            │ │         VRM current limit   → [100] %  [−] [Add]  │
│ Probe names [VRM plate] [Probe 2] …    │ └───────────────────────────────────────────────────┘
│ On exit [Back to auto ▾]               │ ┌ Device replies ▸ (last 10)                        ┐
│                    [Back to defaults]  │ └───────────────────────────────────────────────────┘
└────────────────────────────────────────┘
```
- Not connected: the Controller card shows the error state for the exact ZenCool state (C4.9) and everything else in the section is insensitive with one caption.
- While Fixed or Curve is active on firmware v1.1, an info line sits under Mode: "If the laptop freezes, the blower keeps its last speed until a probe reaches 65 °C."
- Heavy work active: info row "Heavy work: blower at 100 %. Your setting returns when the load ends (1:40 after it stops)."

### C3.10 AI (`ai`), re-budgeted from Amendment B §1.9b

```
┌ [ Manual | AI recommends | AI auto ]   ● Observing     [Pause] [Learn now…]  [Settings…] [⋯]  ┐ 34
├ Now ──────────────────────────────────────────────────────────────────────────────────────────┤
│ You're doing   Steady, all cores · 96 % sure · 4 min                                          │
│ Running        your script (75 / 90 W, normal fans)                     [Back to my script]   │ 104
│ Best known     78 / 100 W for about 95 s, then 78 W · Fan 1 full · +4.1 % ± 0.9 %  [Apply] [Save as scene…] [Evidence…] │
│ Next           Switching when this job has been steady for 2 min (1:10 to go)                 │
├──────────────────────────────────────────────────┬─────────────────────┬──────────────────────┤
│ Forecast   [ CPU | VRM ]                         │ Model               │ What limits you      │
│ 100 ─ throttle 98 ╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌   │ Confidence ████░ 71%│ Charger      86 W    │
│      target 94 ╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌░░░░░   │ Error 5 s   0.8 °C  │ Thermal      84 W ◀  │ 248
│      ───────actual──────────────────▏····±2σ     │ Error 15 s  1.4 °C  │ Proven       80 W    │
│ 90 W  PL2 ───┐                      ▏            │ Fan 1 full −2.1 °C  │ VRM plate    91 W    │
│       PL1    └──────────────────────▏            │   helps  ± 0.4      │ Work knee    88 W    │
│ −120 s                             now    +30 s  │ Fan 2 full +1.6 hurts│ ── your script 75 ── │
│                                                  │ Ambient-equiv. 31 °C│ At 84 W the CPU would│
│                                                  │ [Set as baseline]   │ settle at 94 °C.     │
├────────────────────── 523 ───────────────────────┴──────── 232 ────────┴──────── 232 ─────────┤
│ Job profiles                                     │ Work per watt       │ Timeline             │
│ Class            Status     Limits    Gain       │ (curve, knee marked)│ [Decisions|Events|   │
│ Steady, all      validated  78 / 100  +4.1 %  [Apply][⋯] │             │  Learning]           │ 248
│ Steady, few      proven     75 / 95   no gain    │                     │ 14:02 Applied by you…│
│ Bursts           —          your script is best  │                     │ 13:40 Learned: …     │
│ Learning: 2 goals pending · about 25 min   [Learn now…] │              │                      │
└──────────────────────────────────────────────────┴─────────────────────┴──────────────────────┘
```

- Heights: 34 + 104 + 248 + 248 + 3 × 8 = 658. At 900, each lower row gains 20 px.
- `Settings…` opens an `Adw.Dialog` (520 × 640) holding the Amendment B settings table as live-value rows plus the fixed switching rules as read-only text. Changed from an in-page fold, which does not fit.
- `⋯` menu: Reset learning…, Export…, Learn from my history, Show zenbrain import.
- Manual mode: rows 2–4 are replaced by one empty state "AI is off" with the button "Turn on AI recommends" and three lines on what it does and does not change.
- Read-only view (no session helper): a top info row "Showing the background observer. Start the helper to make changes."
- Ladder rows are sorted ascending; the smallest has `◀` and ink text, others `zb_ink2`; the script floor is a labelled divider. One explanation sentence (from `explain.py`) sits under the ladder.

### C3.11 Memory (`mem`)

```
┌Used────┐┌Available┐┌Cache───┐┌Swap─────────┐┌Pressure───┐┌Killed apps┐   16 GB DDR5 4800 · 2 × 8 GB  │ 64 tiles
│ 7.8 GB ││ 7.6 GB  ││ 3.1 GB ││ 0.0 / 4.0 GB││ 0.4 / 0.0 %││ 0          │                               │
├───────────────────────────────────────────────────────────────────────────────────────────────┤
│ memory graph: used (area), cache (stacked, muted), available, swap, pressure % (own pane, 56) │ 220
├───────────────────────────────────────────────────────────────────────────────────────────────┤
│ Top apps by memory                Counts each app's fair share of shared memory. Updates every 5 s. │
│ App                    Memory     Share    Swap                                               │ ↕ 280
│ firefox                2.31 GB    ██████    0 MB                                              │
├ iGPU memory: 412 MB, shared with system memory ───────────────────────────────────────────────┤ 22
│ Out-of-memory events ▸ (0)                                                                    │ 30
└───────────────────────────────────────────────────────────────────────────────────────────────┘
```
The memory graph follows C4.5 rules: pressure moves to its own 56 px pane instead of a right axis; the legend sentence under the graph is replaced by inline labels.

### C3.12 Dialogs

All dialogs are `Adw.Dialog` (or `Adw.AlertDialog` for confirmations), 14 px radius, focus on the first field, Escape cancels, the default response is the safe one.

| Dialog | Size | Layout |
|---|---|---|
| **Settings** | `Adw.PreferencesDialog` | Pages: General, Recording, Benchmarks, Alerts, ZenCool, AI, Data, Advanced. AI moves out of Advanced. Each row: title + one-line subtitle; unit as a suffix. No key names in tooltips in release builds. Changes apply at once. |
| **Health check** | 720 × 600 | Summary line ("All good" / "2 things need attention"). Three groups (ZenBench, Helper, Budget now) of rows: status icon, sentence, and for failures a one-line fix and a button (Start helper, Copy command, Open folder). Budget group is a table: metric, now, budget, ok/over. Footer: Run again (F5), Copy report. `health_lines` kept. |
| **Learn now…** | 560 × 620 | Duration `.zb-seg` 10 / 20 / 30 / 45 / 60 min; Load dropdown; switch "Test above proven watts in 5 W steps"; goal list (name, time, will run / pending); pre-flight strip; caption "The laptop will be loud and hot. You can cancel at any time."; `Start` (primary), `Cancel`. Running: the same dialog shows the step list (Mod Lab style), current round, a compact forecast graph, `Cancel`. |
| **Evidence…** | 760 × 600 | Header: profile summary and status. Tabs: Rounds (table with links "Open in History"), A/B runs (A, B, B, A scores, difference, noise, verdict sentence), Fans (four setups × work, °C, verdict), Forecast vs actual (graph). |
| **Scene editor** | 560 × auto, max 640 | Name; switch "Show as quick button"; one row per controller in apply order: checkbox "Change this" + its control (same components as Control). Unchecked rows are dimmed and read "Left as it is". Footer: summary sentence (the `describe()` text), `Cancel`, `Save`. Keys the unplug trigger cannot use are greyed with a caption. |
| **Rule editor** | 560 × auto | Name; "When" up to 3 condition rows (metric, operator, value with unit) joined by "and"; "for [N] s"; "Then" `.zb-seg` Scene / Set… with a scene dropdown or inline controller rows; "Release when false for [N] s"; "Stay on at least [30] s"; switches Restore previous state, Notify. A caption appears when a metric needs full sampling. Live preview line: "Now: package 18.7 W. Condition is false." |
| **New setup**, **Edit run**, **Benchmark paths** | 440 × auto | Form rows, `Cancel` / `Create` or `Save`. |
| **About** | `Adw.AboutDialog` | C7.3 |

### C3.13 First run

`Adw.Dialog`, 640 × 520, not dismissable by clicking outside; `Skip` always available. Progress is saved as `ui.onboarding_step` after each step and `ui.onboarded = true` only at the end, so a crash resumes at the same step.

```
┌───────────────────────────────────────────────────────────┐
│  ● ● ○ ○                                          [Skip]  │
│                                                           │
│   (step illustration: icon 64 px)                         │
│   Step title (20 px)                                      │
│   Two or three sentences.                                 │
│                                                           │
│   [ step content ]                                        │
│                                                           │
│                              [Back]  [ Primary action ]   │
└───────────────────────────────────────────────────────────┘
```

| Step | Title and text | Content and outcome |
|---|---|---|
| 1 | "Welcome to ZenBench" · "ZenBench shows what your laptop is doing, measures it, and lets you tune cooling and power. It changes nothing until you ask." | `Continue` |
| 2 | "Let ZenBench read the hardware" · "Temperatures, fan speeds and power limits need administrator access. ZenBench starts a small helper for this. It only accepts a fixed list of commands, and your fans return to automatic if it ever stops." | `Authorise…` runs `helper.start()` (pkexec). States: waiting ("Waiting for your password…"), ok ("Helper running" ✓, auto-advance after 1 s), cancelled or failed ("Not authorised. ZenBench will show memory and battery only." with `Try again` and `Continue without`). |
| 3 | "Where things are" | Nine rows (icon, name, one line): Live "everything, as it happens" · Sensors "every reading the hardware offers" · Memory "what is using your RAM" · Sessions "record a stretch of real work" · Benchmarks "run a repeatable test" · History "compare runs" · Mod Lab "test a cooling change, before and after" · Control "fans, power limits, scenes and rules" · AI "learns what your cooling can hold and recommends limits". Then: "The gauges and warnings at the top stay visible on every page." |
| 4 | "Do you have a ZenCool controller?" · "If you built the external blower controller, plug it in now." | `Look for it` runs discovery once: found ("Found ZenCool v1.1 with 2 probes"), not found ("Nothing found. You can plug it in later; ZenBench will notice."), no permission (the udev fix with `Copy command`). `I don't have one` sets `zencool.enabled = false`. |
| End | — | Closes to the Live page. A one-time toast: "Press Ctrl+K to do anything from the keyboard." |

If the helper is already running at first start (upgrade), step 2 is skipped. Tests and `ZENBENCH_ROOT` runs set `ui.onboarded` implicitly: onboarding never shows when a test root is set.

---

## C4. Components

### C4.1 Gauge card (drawn, 84 px tall; compact 56 px)

Geometry (x padding 10): label row y 7–23 (12 px, muted); value box y 24–54 (28 px bold ink, laid out against its template; unit 14 px medium in the measurand or band colour, 4 px after the value, baseline-aligned); sub-line y 56–72 (12 px muted, ellipsised); track y 75–79 (4 px, rounded, `zb_line`; fill in the measurand or band colour; limit marks 2 × 10 px). Sparkline: last 120 samples, across the full inner width between y 26 and y 72, behind the text; line 1.5 px at 35 % alpha, area at 10 %; hidden until 10 samples exist.

| State | Trigger | Appearance |
|---|---|---|
| normal | value within thresholds | 1 px `zb_line` border |
| warn | per-gauge rule below | 1.5 px `zb_warn` border; `zb-warn` icon (12 px) after the label; sub-line replaced by the reason in `zb_warn_tint_fg` |
| crit | per-gauge rule below | `zb_crit` at 14 % over surface as fill; 2 px `zb_crit` border; `zb-crit` icon; reason in the sub-line (muted text here is 4.6:1, ink 11.6:1); one-shot pulse |
| n/a | the sensor does not exist on this machine | value "—" muted; no unit, track or sparkline; sub-line "not available" |
| disconnected | source absent: helper not running, ZenCool not plugged in or disabled | content at 60 % alpha; dashed 1 px `zb_ctl` border (4-3); value "—"; sub-line names the cause ("helper not running", "not plugged in", "off in Settings") |
| stale | last good value older than max(3 × sample period, 3 s) | value kept but muted; small clock glyph after the label; sub-line "12 s ago"; track fill hatched; sparkline shows a gap |
| loading | before the first sample | value replaced by a static 56 × 22 rounded block of `zb_raised`; sub-line "reading…" |

Per-gauge content and thresholds:

| Gauge | Value / unit | Sub-line | Marks | Warn | Crit |
|---|---|---|---|---|---|
| Package | `0.0` W | "limits 75 / 90 W" | PL1, PL2 | battery assisting | EC throttle active |
| CPU temp | `0` °C | "throttles at 98 °C" | throttle point | ≥ 85 °C | ≥ throttle − 3 |
| Board temp | `0` °C | — | 72 | ≥ 60 | ≥ 72 |
| Core voltage | `0.000` V | "≈ 23 A" | — | — | VRM hot active |
| P-core clock | `0` MHz | "active 2162" | — | — | — |
| E-core clock | `0` MHz | "active 1841" | — | — | — |
| Fan 1 | `0` rpm | "auto" / "full" / "policy: full" | — | — | 0 rpm with CPU ≥ 70 °C |
| Fan 2 | `0` rpm | same | — | — | — |
| Memory | `0.0` GB | "7.6 GB available" | — | pressure ≥ 10 % or available < 15 % | available < 1 GB |
| ZenCool | `0.0` °C | "blower 3100 rpm · auto" | 45, 60 | ≥ 45 °C, or alarm "no rpm signal" | ≥ 60 °C, blower stopped, no probe |

Interaction: click, Enter or Space opens a popover (built on first open): name, source sentence, now / min / avg / max since reset, thresholds, and a link "Open in Sensors". Left/Right move between gauges. A forced fan shows a small filled tag "Full" (fan hue fill, dark text) at the label row's right.

### C4.2 Limit pills

| Key (unchanged) | Display | Severity | Tooltip |
|---|---|---|---|
| `EC-PROCHOT` | EC throttle | crit | "The embedded controller is forcing the CPU down (PROCHOT)." |
| `THERMAL` | Thermal | crit | "The CPU reached its throttle point." |
| `VR-HOT` | VRM hot | crit | "The CPU's voltage regulator is too hot (VR-HOT)." |
| `VR-TDC` | VRM current | warn | "The voltage regulator's sustained current limit (VR-TDC)." |
| `OTHER/IccMax` | Current max | warn | "Peak current or another electrical limit (IccMax)." |
| `PL1` | PL1 | warn | "Sustained power limit, now 75 W." |
| `PL2` | PL2 | warn | "Burst power limit, now 90 W." |
| `MAX-TURBO` | Turbo max | info | "Running at the highest clock the CPU allows. This is normal at light load." |

States: inactive (outline, muted) · active (filled; text gains the continuous duration " · 0:42" after 5 s) · unknown (helper down: all pills at 50 % alpha, trailing label "unknown: helper not running"). When nothing is active the trailing label reads "Not limited". Pills keep fixed positions; widths are set from the longest state so the row never shifts.

### C4.3 Warning lane

- A row: severity icon, sentence (14 px semibold, one line, ellipsised with the full text in a tooltip), "since 03:37" (muted, right), then up to two flat buttons.
- Sorted crit, warn, info, then newest first. At most three rows; a fourth row reads "2 more warnings" and opens the bell popover.
- A row appears when its condition holds and leaves when it clears. It has no close button. `Mute for 10 min` silences notifications only; the row stays.
- Sources: every active alert, `assist`, `mem_warn`, `pw_warn`, helper state, ZenCool alarms, AI stopped/contested, database fallback, refused scene keys (60 s).

| Warning | Buttons |
|---|---|
| Helper not running | Start helper |
| Hold paused | Try again · Open Control |
| Battery assisting | Open Control |
| Memory low / killed app | Open Memory |
| ZenCool alarm or lost | Open Control |
| AI stopped / contested | Open AI |
| Database fallback | Health check |
| Thermal, EC throttle, VRM hot | Open Live |

### C4.4 Alert bell, popover, toasts

- **Bell:** icon + count badge (11 px, crit fill if any unread crit, else warn fill). No badge at 0. While muted: `zb-bell-off` and tooltip "Muted until 14:12".
- **Popover (380 × up to 460):** header "Alerts", `Mute for 10 min` / `Unmute`, `Clear`. List of the last 20: severity icon, sentence, time; active ones marked "now"; each row has `⋯` → Edit threshold, Turn off this alert. Empty: "No alerts. Nothing has needed your attention." Opening marks all read.
- **Toasts (`Adw.ToastOverlay`):** for results of the user's own actions only. 3 s plain; 6 s with one action button (Undo, Show in Files, Open). One at a time. Never the only place an error is shown: refusals also appear inline in the state chip, and persistent problems go to the lane. The Copy button label trick is kept.

### C4.5 Graphs

Common: drawn widgets; left gutter 46 px, right 12 px (56 where a right axis exists); 11 px ticks; crosshair on hover with one tooltip; keyboard: Left/Right move the crosshair one sample, Home/End jump.

| Graph | Spec |
|---|---|
| **Live panes** | C3.3. Rings of `array('f')`, 3,600 points per series. Decimated to one min/max pair per pixel column. Y ranges: Temperature 30–105 °C; Power 0–(next multiple of 30 ≥ max(PL2, seen)); Clocks 0–5000 MHz; Voltage 0.5–1.5 V; Fans 0–8000 rpm; Memory 0–total. |
| **Replay** (History detail, 380 × 200) | Two panes: Temperature (CPU, board, probes) and Power (package, PL lines). X = session time, 0 to duration, labelled m:ss. Event ticks. Static: drawn once per selection. No samples: empty state "No samples stored for this run". |
| **Trend** (History compare, Mod Lab) | X = date (categorical by run, labelled "16 Nov"), two panes: Score (points joined by a 1.5 px line; baseline as a dashed reference; invalid runs hollow) and Avg W. Hover shows the run label. |
| **AI forecast** | X −120 s … +30 s with a 1 px "now" line. Top pane, temperature: actual 2 px `zb_tc`; "forecast made 15 s earlier" 1.5 px dotted, same colour at 70 %; forecast for the next 20 s 2 px dashed; ±2σ band at 16 % alpha, widening from 0 at now to 2σ₅ at +5 s and 2σ₁₅ at +15 s, linear between and flat after; target and throttle point as labelled reference lines. Bottom pane (72 px), power: package area + PL1 and PL2 step lines. `CPU / VRM` switches the model shown. 180-point rings. |
| **Limit ladder** | Rows 24 px: name, a horizontal bar on a shared watt scale (script PL1 to max PL2), value right-aligned. Smallest row: ink text, bar in `zb_power`, marker `◀`. Others: `zb_ink2`, bar in `zb_ctl`. Script floor: dashed vertical line through all rows, labelled once. Unknown estimates: "—" and no bar. |
| **Work per watt** | X = watts (35 to max PL1), Y = relative work (script level = 100). Points per 5 W bin with ±1 se whiskers; line through bin means; knee as a vertical dashed line labelled "knee 88 W"; region beyond it shaded 6 %. Fewer than 3 bins: empty state "Not enough data yet. This fills in while you work under a power limit." |
| **Curve editor** (420 × 220) | X = input (20–80 °C for probes, 30–105 for CPU/board, 0–115 W for watts), Y = duty 0–100 %. Curve 2 px `zb_fan`; points 10 px circles (hit radius 14), selected point ringed with `zb_focus`; area under the curve 8 %. Vertical "now" marker with a label "41.5 °C → 35 %". Dashed line at 65 °C "panic 65 °C" for probe inputs. Band below `min_run` hatched with the caption "below 30 %: stall detection off". Mouse: drag (clamped between neighbours, duty non-decreasing), double-click adds, right-click or Delete removes. Keyboard: Tab selects the next point, arrows move 1 °C / 5 %, Shift+arrows 5 °C / 10 %, Insert adds after the selection, Delete removes. Edits apply immediately; state chip beside the curve name. |

### C4.6 Tables

- `Gtk.ColumnView.zb-table` for anything over 20 rows or sortable; `Gtk.Grid` for small fixed tables.
- Header: 13 px medium muted, 28 px tall, 1 px bottom line. Rows 30 px (26 in Sensors). No zebra; hover = `zb_raised`; selection = `zb_raised` + 2 px ink bar at the left edge.
- Text left, numbers right with tnum, units in the header ("Avg W"), not in cells. Missing = "—". Dates "16 Nov 03:37" (this year) or "16 Nov 2025".
- Sort by clicking a header (History: Date descending by default). Delta cells: `.zb-better` (ok colour, "+3.1 %"), `.zb-worse` (crit colour, "−2.0 %"), `.zb-noise` (muted, "±" prefix), always with the sign so colour is not the only cue.

### C4.7 Segmented selector

`.zb-seg` box of `Gtk.ToggleButton`s in one group (or `Gtk.Button`s with `.on` where compatibility needs plain buttons: `pw_btns`, `fan_btns`, `zc_btns`). 2–5 options; labels of one or two words. Arrow keys move, Space selects. States: default, hover, selected, insensitive (40 % alpha), **pending** (the clicked segment shows a 12 px `zb-sync` icon until the helper confirms; the previously confirmed segment keeps the selected look), **refused** (selection returns to the confirmed segment; the group's state chip shows why). Selection is neutral; it never uses a measurand colour.

### C4.8 Live value (slider or spin + debounce + state chip)

`zb/ui/widgets/live_value.py`. Layout: label (90 px) · slider (flex, min 140) · spin (72 px, unit suffix outside the field) · state chip on the next line or at the right when width ≥ 520.

Behaviour: a change starts a one-shot timer (power and throttle point 400 ms, ZenCool fixed 150 ms). With `Live` off, the chip shows "Not sent" and `Apply` sends. Slider ticks at preset values and at the script's value (labelled "script").

| Chip state | Text | Look |
|---|---|---|
| idle | (empty; space reserved) | — |
| pending | "Sending in a moment…" | muted, hollow dot |
| sending | "Sending…" | muted, `zb-sync` |
| applied | "Applied 14:02:11" | `zb-ok` icon in ok colour, ink text; fades to muted after 10 s |
| refused | "Not applied: the charger is unplugged." | `zb-crit` icon, crit-tint background; the control returns to the last applied value at once; text stays until the next change |
| mismatch | "Sent, but the laptop reports 70 / 85 W." | `zb-warn` icon, warn tint |
| locked | "Managed by AI auto" + `Take back` link | `zb-lock` icon, muted; control insensitive |
| unavailable | "Not available: locked by the BIOS." | muted; control shown read-only |
| not sent | "Not sent" + `Apply` | muted |

**Guarded zones** (extended power range above 75 / 90 W; ZenCool fixed below 30 %; throttle point above the script's value): hatched on the trough. Entering one shows an inline caution under the control and pauses Live: the chip reads "Not sent" and `Apply` must be clicked once per visit to the zone.

### C4.9 Empty, error and waiting states

`.zb-empty` / `.zb-error` / `.zb-wait`: centred column, max width 360: icon 32 px (muted; crit colour for errors), heading 15 px semibold, one or two sentences 14 px `zb_ink2`, at most one primary and one secondary button.

| Where | State | Heading · text · action |
|---|---|---|
| Sessions → Now | empty | "Not recording" · "Start a session to keep every sample, event and marker." · Start recording |
| Benchmarks terminal | empty | "No run yet" · "Choose a benchmark above. Its output appears here." |
| Benchmarks | error | "Can't find Cinebench" · "It isn't at /path. Set its folder." · Benchmark paths |
| History list | empty | "No runs yet" · "Finished benchmarks and sessions appear here." · Go to Benchmarks |
| History list | empty filter | "No run matches" · Clear filters |
| History detail | empty | "Select a run" · "Its conditions, graph and events show here." |
| Sensors | waiting | "Reading sensors…" (spinner; after 5 s becomes the error "The helper isn't answering" · Health check) |
| Any helper-backed view | error | "The helper isn't running" · "Temperatures, fans and limits need it." · Start helper |
| ZenCool panel | error by state | no device: "ZenCool isn't plugged in" · "Plug it in; ZenBench will notice." — no permission: "No permission to open the controller" · Copy fix command — searching/connecting: waiting "Looking for ZenCool…" — lost: "ZenCool disconnected" · Reconnect — disabled: "ZenCool is off" · Turn on |
| AI page | empty | "AI is off" · Turn on AI recommends |
| Mod Lab runs | empty | "No lab runs yet" · "Run the protocol once before and once after a cooling change." |
| Long operations (cooldown, benchmark, learning) | waiting | static text with a counter updated on the tick, e.g. "Cooling down: 58 °C, waiting for 50 °C (1:20)" and a determinate bar where the end is known; always with Cancel |

### C4.10 Confirmation pattern and command palette

**Risky actions.** Prefer undo over asking: deleting a run, scene, rule or preset, and applying a scene, act at once with a 6 s Undo toast. Ask first only when the action cannot be undone or leaves the tested envelope:

| Action | Heading | Body | Confirm button |
|---|---|---|---|
| Turn on extended range | "Allow up to 95 / 115 W?" | "This is above what your presets use. The charger may not keep up and the VRM runs hotter. The CPU's own protections stay on." | Allow (destructive style) |
| Enter AI auto | "Let the AI switch profiles?" | "It applies only validated profiles, never below your script, and returns to your script when unsure. You can take back control at any time (F8)." | Turn on AI auto |
| All defaults | "Restore all defaults?" | "Power returns to your script, fans to auto, ZenCool to auto." (plus "This also leaves AI auto." when relevant) | Restore |
| Reset learning | "Forget what the AI learned?" | "Models, proven watts and profiles are cleared. Three backups are kept." | Reset learning |
| Delete setup with runs | "Archive “pad v2”?" | "Its 14 runs stay in History." | Archive |
| Quit while a benchmark or session runs | "Stop the running benchmark?" | "The run is saved as cancelled." | Stop and quit |

`Adw.AlertDialog`; Cancel is the default and close response; the confirm verb repeats the heading's verb. No "Are you sure?".

**Command palette (Ctrl+K).** `Adw.Dialog` 560 × 420: search entry + `Gtk.ListView`. Entries are built on open from the action registry: go to each page and Control section; apply each scene; each power preset; fan modes; ZenCool modes; start/stop session; add marker; run each benchmark; Health check; Settings; toggle dock. Each row: icon, label, shortcut if any, and a muted reason when unavailable ("needs the charger"). Substring match, case- and accent-insensitive; Enter runs and closes. Nothing is built until first use.

---

## C5. Information hierarchy

### C5.1 Always visible (every page, every window width, dock open or closed)

| Information | Where |
|---|---|
| CPU, board and external probe temperatures | gauge rail |
| Core voltage and estimated current | gauge rail |
| Effective P and E clocks (active clock in the sub-line) | gauge rail |
| Fan 1, Fan 2 and blower rpm, with mode | gauge rail |
| Package power and the limits in force | gauge rail (value, sub-line, marks) |
| Memory in use and available | gauge rail |
| What limits performance now | limits row |
| Warnings | lane; bell count; gauge state; nav dots |
| What the AI is doing | header control chip |
| What automation is doing | limits row, right side |
| Recording state | header Record button; Sessions nav dot |
| Charger / battery | header power-source chip |
| ZenBench's own cost | header overhead chip (≥ 1100 px), Health |

Rule: no setting, fold, page or breakpoint may remove a row of this table. The narrow layout shortens items; it never drops them (the overhead chip is the one exception, as noted).

### C5.2 Automation chips (limits row)

One chip per active automation, most recent first, at most two shown, then "+n". Clicking a chip opens the relevant Control or AI section; "+n" opens a popover listing all.

| Source | Chip text |
|---|---|
| Rule on | "Rule: VRM plate hot → ZenCool max · 2:10" |
| Temporary scene | "Scene: Benchmark (until the run ends)" |
| Fan policy holding full | "Fan 1 policy: full (CPU 84 °C)" |
| ZenCool heavy rule | "ZenCool: heavy work, 100 %" |
| Software curve | "ZenCool curve: 41.5 °C → 35 %" |
| Hold re-applied in the last 60 s | "Hold: re-applied 14:02" |
| AI auto pending or acting | "AI: switching in 1:10" (the header chip has the steady state) |

None active: muted text "Automation: none active". Chips change only on state edges, except the timers, which tick while visible.

### C5.3 What may fold, and how a folded group still warns

| May fold or hide | Still surfaces through |
|---|---|
| Dock (F9, or collapsed at ≤ 1100 px) | lane, gauges, limits row, header chips are outside the dock |
| Any dock group | title row keeps: severity dot (6 px, warn or crit), warning count, live summary text; every warning inside a group is also a lane row |
| Details fold | its summary "19 W · 57 °C · 7.8 GB"; its warnings (`assist`, `mem_warn`) are lane rows |
| Sensors categories | category header shows the worst child severity and a count |
| A page not currently shown | nav dot |
| Device replies, Conditions, Events, Top apps (page-level folds) | none needed: reference material, never warnings |

Never foldable: header, gauge rail, limits row, lane.

---

## C6. Copy and voice

### C6.1 Voice
- Plain, specific, calm. Say what happened and what the user can do. No exclamation marks, no blame, no "please", no "successfully".
- Sentence case everywhere: buttons, titles, menu items, table headers.
- Buttons are verbs or verb + object ("Start recording", "Save as preset…"). An ellipsis only when another step follows.
- Second person for the user's things: "your script", "your setting", "applied by you".
- Present tense for state ("Fan 1 is at full"), past for events ("Your script ran").
- Technical tokens stay when they are what an expert searches for (PL1, PL2, VR-HOT, PROCHOT), introduced by plain words the first time in each surface.

### C6.2 Numbers and units

| Quantity | Format | Example |
|---|---|---|
| Power | 1 decimal below 100 W in gauges and stats; whole watts in limits and prose | 18.7 W · 75 / 90 W |
| Limits pair | sustained / burst, one unit | 75 / 90 W |
| Temperature | whole °C (probes 1 decimal) | 57 °C · 34.5 °C |
| Voltage / current | 3 decimals / whole | 0.827 V · 23 A |
| Clock | whole MHz | 3890 MHz |
| Fan | whole rpm, lower case | 2695 rpm |
| Memory | 1 decimal GB; MB below 1 GB | 7.8 GB · 412 MB |
| Percent | whole; 1 decimal for deltas and overhead | 77 % · +3.1 % |
| Duration | m:ss under 1 h, h:mm:ss above; prose uses "s", "min", "h" | 0:42 · 1:12:40 · 448 s |
| Clock time | 24 h, seconds only for events and applied times | 14:02 · 14:02:11 |
| Date | day month [year] | 16 Nov · 16 Nov 2025 |
| Score | grouped with a narrow space | 14 820 pts |

- A space between number and unit, including % and °C. Minus is "−" (U+2212). Ranges use an en dash without spaces ("5–75 W").
- Missing: "—" in new UI. Never "0" for unknown.
- Decimal point is "." in English. Number formatting goes through `zb/ui/fmt.py` only (C7.4).

### C6.3 Message templates

| Kind | Template | Example |
|---|---|---|
| Refusal | "Not applied: {reason}." | "Not applied: the charger is unplugged." |
| Failure | "Couldn't {verb} {object}: {reason}." | "Couldn't save the image: disk is full." |
| Missing prerequisite | "{Thing} needs {requirement}." | "Fan control needs the helper." |
| Warning | "{What is happening}. {Consequence or what to do}." | "The charger can't keep up: the battery is supplying 6.2 W. The EC may throttle the CPU." |
| Automatic action | "{Actor}: {what it did} ({why})." | "Fan 1 policy: full (CPU 84 °C)." |
| Success toast | "{Object} {past participle}" | "Marker added" |
| Confirmation | Heading "{Verb} {object}?" · body = consequence + how to undo | C4.10 |

Helper error strings are mapped in `zb/ui/errors.py` to reasons; an unmapped string is shown verbatim after "Not applied:" and logged.

| Helper text contains | Reason shown |
|---|---|
| `charger is offline` | "the charger is unplugged (up to 25 / 35 W on battery)" |
| `busy` | (retried once silently; then) "the helper is busy; try again" |
| `zone reads back different values` | mismatch chip, not a refusal |
| `TCC offset is locked` / `not present` | "locked by the BIOS" / "this kernel doesn't offer it" |
| `value not allowed`, `unknown profile`, `command not allowed`, `bad request` | "ZenBench sent something the helper doesn't accept. This is a bug." + Copy details |
| `EC 0x37…` | "the fan controller gave an unexpected answer; nothing was changed" |
| `script timed out` / `script exited with code N` / `cannot run script` | "your script didn't finish in 60 s" / "your script failed (code N)" / "your script couldn't be started" |
| no reply | "the helper isn't running" |

### C6.4 Vocabulary

| Use | Not | Meaning |
|---|---|---|
| the helper | root helper, daemon | the administrator process |
| your script | script default, the script | `/usr/local/bin/power-profile-auto` and its limits |
| power limits; sustained / burst (PL1 / PL2) | override, PL, zones | RAPL limits |
| preset · custom limits | profile (for power) | named / free limits |
| profile | — | AI output for a job class only |
| Hold | hold override | re-apply the user's limits when something changes them |
| throttle point | TCC offset, trip | temperature where the CPU throttles |
| limited by | limit reasons | what caps performance |
| charger · on battery | AC adapter, AC online/offline | |
| fan · blower | — | laptop fans · the ZenCool fan |
| probe | sensor (for ZenCool) | ZenCool temperature probe |
| setup | config | a cooling configuration |
| scene · rule · fan policy | — | as in the plans |
| session · run · marker · baseline · validity | log (for sessions) | |
| CSV log | logger, vrlog | the legacy CSV file |
| kernel log | dmesg | |
| effective clock · active clock | eff / act | |
| full · auto · policy | full speed, forced | fan modes |
| not available · not connected · unknown | n/a, ? | cannot exist · source absent · source failing |

### C6.5 Rewrites (old → new)

Shell and dock:

| Old | New |
|---|---|
| `● Record` | Record |
| `🔔 0` | bell icon + badge |
| `1 s` / `2 s` / `5 s` | Every 1 s / Every 2 s / Every 5 s |
| `Settings   (Ctrl+,)` · `Health` · `Keyboard shortcuts   (F1)` | Settings · Health check · Keyboard shortcuts (accelerators shown by the menu) |
| `Limited by … nothing: running free` | Limited by … Not limited |
| `EC-PROCHOT, THERMAL, VR-HOT, VR-TDC, OTHER/IccMax, MAX-TURBO` | EC throttle, Thermal, VRM hot, VRM current, Current max, Turbo max |
| `Root helper: {state} - root sensors and fan show n/a` | The helper isn't running. Temperatures, fans and limits are unavailable. |
| `Root helper: busy - last read not answered for N s` | The helper is slow to answer (N s). |
| `Root helper: not answering for 15 s - sending a new read` | The helper hasn't answered for 15 s. Trying again. |
| `Script (default)` · `90 / 75` · `80 / 75` | Script · 75 / 90 · 75 / 80 |
| `Hold override while ZenBench is open` | Hold (switch); in Control: Hold limits while ZenBench is open |
| `Active: script default` | Now: your script · 75 / 90 W · 448 s |
| `Active: OVERRIDE 90 / 75  (since 14:02)` | Now: 75 / 90 W · since 14:02 |
| `…  - NOT matching` | Now: 75 / 90 W asked, 70 / 85 W in force |
| `Active: n/a (helper not running)` | Now: unknown (helper not running) |
| `Applying 90 / 75...` | Sending… |
| `14:02:11 90 / 75 applied to both zones` | Applied 14:02:11 |
| `14:02:11 script ran (charger unplugged)` | Your script ran 14:02:11 (charger unplugged) |
| `Override refused: charger is offline.` | Not applied: the charger is unplugged. |
| `Zones differ - the lower one applies: PL1 15 W` | The two limit registers disagree. The lower one applies: sustained 15 W. |
| `Charger offline - overrides disabled.` | On battery: limits above 25 / 35 W aren't available. |
| `Hold paused: the values did not stick after 3 tries (see message below).` | Hold is paused: the limits were changed back 3 times. Something else is setting them. |
| `zenbrain is controlling the power limits - Hold is paused while it runs.` | zenbrain is setting the power limits. Hold is paused while it runs. |
| `Hold re-applied 3x, last at 14:02:11` | Hold re-applied 3 times, last 14:02:11 |
| `Full speed` | Full |
| `Fans: Auto - F1 2695 / F2 0 rpm` | Both auto · 2695 / 0 rpm |
| `Fans: fan1_full failed (…)` | Couldn't set Fan 1 to full: {reason}. |
| `Session name` · `marker` · `Mark` · `Start session` | Session name · Marker note · Add · Start |
| `Charger online but battery is DISCHARGING: battery assisting 6.2 W - the charger cannot keep up (EC-PROCHOT may follow)` | The charger can't keep up: the battery is supplying 6.2 W. The EC may throttle the CPU. |
| `Low memory: only 0.9 GB available` | Low memory: 0.9 GB available. |
| `Swapping IN 3.2 MB/s - apps are waiting on disk` | Swapping in 3.2 MB/s: apps are waiting on the disk. |
| `Memory pressure 12% - tasks stalled waiting for RAM` | Memory pressure 12 %: tasks are stalling. |
| `An app was killed for memory (see Memory tab)` | An app was killed to free memory. See Memory. |
| `ZenCool alarm: STALL, no rpm signal, no probe, HOT ≥ 75 °C` | Blower stopped · No rpm signal from the blower · No temperature probe · A probe is at 75 °C or more |
| `Not logging` · `Logging → {path}` · `Saved N rows → {path}` | CSV log off · Writing {file} · Saved {n} rows to {file} |
| `Cannot open log: {e}` | Couldn't create the CSV file: {reason}. |

Pages:

| Old | New |
|---|---|
| `Save graph as PNG` · `Reset min/max` · `W`, `CPU °C`, `board °C`, `VID`, `P MHz` | Save image · Reset · pane toggles Temperature, Power, Clocks, Voltage, Fans, Memory |
| `needs python3-gi-cairo` · `Could not save: {e}` | Saving images needs the python3-gi-cairo package. · Couldn't save the image: {reason}. |
| `Start logging to fill the table.` | Start the CSV log to see samples here. |
| `RECORD A WORK SESSION` · `NOW` · `EVENTS (newest first)` | Record a session · Now · Events |
| `Start` · `Stop` (Sessions) · `Also write CSV` | Start recording · Stop · Also write a CSV file |
| `(no setup)` · `Throttle s` · `(after 30 s)` · `(no events yet)` | No setup · Limited for · available after 30 s · No events yet. |
| `CB 10 min` · `Stress` · `Fan full` | Cinebench 10 min · Stress test · Fans at full during the run |
| placeholders `ll120-80w`, `pad on separate charger` | Short label, e.g. pad-v2 · Anything worth remembering about this run |
| `Pick a benchmark.` | (result card empty state) No run yet |
| result card: `running...` · `cancelling...` · `checking kernel log for hardware errors...` | {name} · running 0:42 · Stopping {name}… · Checking the kernel log for hardware errors… |
| `finished (exit N) - no score found in output` | {name} finished, but no score was found (exit code N). |
| `INVALID (hardware error in kernel log)` | Invalid: hardware error in the kernel log |
| `(PL CHANGED during run)` · `fan was FULL` · `MEMORY-LIMITED (pressure/swap during run)` · `dmesg clean` / `dmesg not checked` | limits changed during the run · fans at full · limited by memory · kernel log clean / kernel log not checked |
| `not found / not executable: {miss}` + folder hint | Can't find {name} at {path}. Set its folder in Benchmark paths. |
| `Select a run.` · `Run deleted (hidden; the data stays in the database).` | Select a run · Run deleted (with Undo) |
| `Export failed: {e}` · `Exported N samples → {path}` | Couldn't export: {reason}. · Exported {n} samples to {file} |
| `Nothing to import (empty file or already imported).` | Nothing new in that file. |
| `No results yet. Every finished benchmark is added here.` | No runs yet. Finished benchmarks appear here. |
| `☆ Star` · `Set baseline` · `Export CSV` | Star · Set as baseline · Export CSV |
| `TOP APPS BY REAL MEMORY (PSS = fair share…, refreshed every 5 s)` | Top apps by memory + caption "Counts each app's fair share of shared memory. Updates every 5 s." |
| `n/a (root helper not running)` | Needs the helper. |
| `Mute 10 min` · `Alerts muted for 10 minutes` | Mute for 10 min · Alerts muted until 14:12 |
| Shortcuts body `AZERTY-safe: letters, comma…` | removed |
| Settings: `Write to disk every (s)`, `Renderer (restart)`, `Port ("auto" or /dev/tty…)` | Save samples every [30] s · Renderer (subtitle "Takes effect after a restart") · Port (subtitle "auto, or a /dev/tty path") |

Engine texts (alerts, events, scene summaries):

| Old | New |
|---|---|
| `Thermal throttling for 10 s` | The CPU has been at its throttle point for 10 s. |
| `EC-PROCHOT: the embedded controller is throttling the CPU` | The EC is throttling the CPU (PROCHOT). |
| `VR-HOT: the CPU voltage regulator is too hot` | The CPU's voltage regulator is too hot (VR-HOT). |
| `VR-TDC current limit active for 30 s` | Limited by VRM current for 30 s (VR-TDC). |
| `Battery assisting the charger (6.2 W)` | The battery is helping the charger (6.2 W). |
| `Fan 1 reads 0 rpm while the CPU is at 70 °C or more` | Fan 1 shows 0 rpm with the CPU at 70 °C or more. |
| `Root helper stopped: no sensor data, fans back to auto` | The helper stopped. No sensor data; fans are back on auto. |
| `ZenCool: blower STALLED` · `probe HOT` · `controller disconnected` | ZenCool: the blower has stopped. · ZenCool: a probe is at 75 °C or more. · ZenCool disconnected. |
| `{n} limit active` / `ended` | Limited by {display name} / {display name} limit ended |
| `Kernel OOM killer ran (2 kill(s))` | The kernel killed {n} app(s) to free memory (plural-aware) |
| `Power limits: script default` | Power limits: your script |
| `F1 full · ZC MAX · 90/75` | Fan 1 full · ZenCool max · 75 / 90 W |
| `changes nothing` · `owned by AI` · `(refused: {err})` | Changes nothing · managed by AI auto · (not applied: {reason}) |
| rule `VRM hot → ZenCool MAX` | VRM plate hot → ZenCool max |

The stored `kind`, keys, CSV headers, `results.jsonl` fields and the hidden `result` label text do not change.

---

## C7. Product readiness

### C7.1 Name and wordmark
- Working name stays **ZenBench**. Before any public launch, get a trademark check: "Zen" is used by ASUS (ZenBook) and AMD (Zen). I have not checked any register. To keep a rename cheap, the name lives in one constant (`zb.APP_NAME`) and the app id, paths and D-Bus names derive from `APP_ID`; nothing else hard-codes it.
- App id: move from `io.github.zenbench` to a reverse-DNS the owner controls before launch (config directory migration: copy once, keep the old directory).
- Wordmark: "ZenBench" in Inter SemiBold, tracking −1 %, the "Z" and "B" capitals only; ink on dark, never in a measurand colour. The accent appears only in the icon.
- Descriptor line: "See, measure and tune your laptop."

### C7.2 App icon
- Concept: a rounded-square graphite tile (`#12161c` to `#1a2029` vertical gradient) with a three-quarter gauge arc in ink, its last sixth in lime, and a short needle. It reads at 16 px as "arc + dot".
- Deliver: `hicolor/scalable/apps/{APP_ID}.svg` (full colour, GNOME icon grid, 128 px canvas) and `hicolor/symbolic/apps/{APP_ID}-symbolic.svg` (arc + needle, fill only).
- Geometry for the builder: canvas 128; tile 104 × 104 at (12, 12), radius 24; arc centre (64, 70), radius 34, stroke 9, from 150° to 30° clockwise (240° sweep), round caps, drawn as a filled path; lime segment = the final 40°; needle from the centre to radius 26 at 315°, width 6, round; hub circle radius 6.

### C7.3 About
`Adw.AboutDialog`: name, icon, version (`zb.__version__`), the descriptor, developer name (owner to supply), website and issue URL (owner to supply; fields omitted while empty), licence (owner to choose; until then "All rights reserved"). Legal section: Inter (SIL OFL 1.1), Adwaita icons (CC-BY-SA 3.0 / LGPL-3). Troubleshooting: `Copy system report` (versions, helper version, health lines, budget counters; no file paths under the home directory, no session names).

### C7.4 Light theme, i18n, versioning
- **Light theme:** `ui.theme` = `dark` (default), `light`, `system`. Tokens in C2.1; drawn widgets read tokens through `tokens.current()` and invalidate their caches on `notify::dark`. The terminal uses base / ink of the theme.
- **i18n:** `gettext` domain `zenbench`; every visible string wrapped in `_()`, plurals with `ngettext`, no sentence built by concatenation (templates with named fields, as in `explain.py`). Stored event text keeps a `code` + `args` beside the rendered English so History can re-render in another language. Ship `po/zenbench.pot` and `po/fr.po` (French, complete for the shell, dock, lane, alerts and onboarding at launch). French formatting through `fmt.py`: decimal comma, narrow no-break space before `%`, `°C` and units, "16 nov.". Layout allowance: every label field accepts text 35 % longer than English (the nav rail is the tightest: "Historique" fits 56 px at 11 px). Tests run with `LC_ALL=C` and `LANGUAGE=en`.
- **Versioning:** semantic `MAJOR.MINOR.PATCH` in `zb/__init__.py`, starting 2.0.0. Separate integers, shown in About → Troubleshooting: helper protocol, database schema, settings version. The GUI refuses nothing on a version mismatch; it degrades and Health says which side to update.

### C7.5 Crash-safe first run
1. Config directory created with `0700`; every write is temp file + `fsync` + rename (already the rule for settings).
2. Unreadable `settings.json`: rename to `settings.json.bad-<epoch>`, start with defaults, lane info row "Your settings file was damaged and has been reset. The old file was kept." with `Open folder`.
3. Database failure: existing in-memory fallback; lane row instead of a lone toast.
4. Helper not authorised: limited mode (memory, battery, user-side sensors), lane row with `Start helper`.
5. An exception while building a page: that page shows the error state "This page couldn't load" with `Copy details`; other pages keep working. Wrap each lazy page constructor.
6. An uncaught exception in a tick handler is logged once per distinct traceback to `~/.cache/zenbench/errors.log` (rotated at 256 KB) and never stops the tick.
7. `cleanup()` paths unchanged: fans to auto, ZenCool per `on_exit`.

### C7.6 Release builds
- A build flag `zb.RELEASE` (true unless `ZENBENCH_DEV=1`).

| Item | Release behaviour |
|---|---|
| `ZENBENCH_ROOT` in the helper | Forced to empty when `os.geteuid() == 0`, so it is inert under pkexec and systemd whatever the environment says. Tests run the helper unprivileged and are unaffected. One-line helper change; no other helper change in this amendment. |
| `ZENBENCH_ROOT`, `ZENBENCH_START_TAB`, `ZENBENCH_STRESS_SECS`, `ZENBENCH_ZENCOOL_PORT`, `ZENBENCH_HELPER_CMD`, `ZENBENCH_TEST_*` in the GUI | Read through one module, `zb/core/devflags.py`. All but `ZENBENCH_ROOT` return nothing unless `ZENBENCH_ROOT` is set. Never mentioned in UI or `--help`. |
| Settings-key tooltips, `shortcut_log`, `health_lines`, PERF counter dump in Health | Key tooltips off; counters shown only under "Budget now" in plain words. Attributes remain for tests. |
| Placeholder examples that are the owner's own (`ll120-80w`, `pad on separate charger`) | replaced (C6.5) |
| zenbrain / zbmon / pl-tuner notices | shown only when those are detected |
| Debug prints, tracebacks in dialogs | to the error log only |

- **Packaging notes:** a `.deb` built from the existing install layout; no new dependencies (it lists what is already required: `python3-gi`, `python3-gi-cairo`, GTK 4, libadwaita, VTE GIR packages). Contents: `/usr/local/lib/zenbench/` (app, fonts, icons, locale), helper and polkit policy, udev rule, systemd units, desktop file with `Keywords` and `StartupWMClass`, AppStream metainfo XML with four screenshots (Live, Control, AI, History), hicolor icons, licence files. `install.sh` stays as the developer path. The polkit message is translated. Postinst never enables the AI background unit.

---

## C8. Drawing performance rules

1. **Nothing when hidden.** Every `set_text`, `queue_draw`, accessible update, popover build and timer is gated by `win.ui_visible()` and, for page content, by the page being the visible stack child. Counters stay at 0 hidden (existing gates in `tests/test_budget.py`).
2. **Dirty checks before drawing.** A gauge calls `queue_draw` only if its formatted value string, state, sub-line, marks or sparkline changed by ≥ 1 px. Pills, lane rows, chips and nav dots change only on state edges.
3. **Two layers per drawn widget.** A static layer (card, label, track, grid, axis text, reference lines) is cached in a surface created with `create_similar` at the device scale, and rebuilt only on size, theme, scale or state change. The dynamic layer (value, sparkline, fill, series) is drawn over it.
4. **Pango caching.** One `FontDescription` per type-scale role, created once. Layouts for static text are cached by `(text, role, width)`; dynamic numbers reuse one layout per widget with `set_text`. No `PangoCairo.create_layout` inside per-sample loops. Cache cap 256 entries per widget class, cleared on theme or scale change.
5. **Data structures.** `array('f')` rings, preallocated; NaN for gaps. No per-draw list building: decimate by pixel column with min/max while iterating the ring.
6. **Graph cost bound.** Path points per series per draw ≤ 2 × pixel width. Scrolling panes redraw at most once per sample; hover redraws only the crosshair overlay (a separate `Gtk.DrawingArea` stacked in a `Gtk.Overlay`), not the series.
7. **No animation timers.** The crit pulse uses a CSS-free tick callback that removes itself after 600 ms; nothing else animates in drawn widgets.
8. **Lazy everything.** Pages, dialogs, popovers, the command palette, gauge popovers, tooltips (`query-tooltip`) and Control sections are built on first use. `cairo` surfaces for hidden panes are not allocated.
9. **Tables.** `ColumnView` rows bind text only when it changed; Sensors updates only visible rows of expanded categories (existing rule).
10. **Fonts and icons** load once at start: four font files, icon search path added (no eager icon loading).

**Per-page budgets** (visible, per sampler tick at 1 s, sim; asserted through `PERF`):

| Visible page | `queue_draws` ≤ | `label_updates` ≤ |
|---|---|---|
| Any page, shell only (rail, limits row, header, dock default folds) | 10 | 24 |
| Live | +6 (panes) | +30 |
| Sessions (recording) | +0 | +12 |
| Benchmarks (running) | +0 (VTE excluded) | +4 |
| History (idle) | +0 | +0 |
| Mod Lab (running) | +1 | +8 |
| Sensors (default folds) | +0 | +2 × visible rows |
| Control (ZenCool, curve mode) | +1 | +10 |
| AI | +2 | +24 |
| Memory | +2 | +16 |
| Hidden or minimised, any page | 0 | 0 |

CPU targets of base §0 and Amendment B stand. If the shell alone exceeds its row, the first lever is merging the ten gauges into one drawn widget with per-card clip rectangles.

---

## C9. Ordered build list

Every item ends with `tests/run_all.sh` green. New test helpers in `tests/harness.py`: `shot(win, w, h, path)` (resize, settle two frames, snapshot to PNG), `pixel(path, x, y)`, `no_scroll(scrolled)` (`adj.get_upper() <= adj.get_page_size()`), `contrast(fg, bg)`. Three sizes are used throughout: A = 1420 × 860, B = 1440 × 900, N = 1000 × 700.

| # | Item | Acceptance test |
|---|---|---|
| 1 | Tokens and style split: `tokens.py`, `style.py` (dark + light + rules), bundled fonts, `fmt.py` | `test_contrast.py`: every text token pair in C2.1 ≥ 4.5, control/graph tokens ≥ 3.0, in both themes. `test_fmt.py`: each row of C6.2. Font registered or stack fallback reported in Health. |
| 2 | Icons: bundled set, search path, custom SVGs | Every `zb-*` name resolves from the app's own path with a foreign icon theme forced; no SVG contains `stroke`, `transform` or `ellipse`. |
| 3 | Shell: header, nav rail, `OverlaySplitView`, limits row container, breakpoint, F6, `PAGE_ORDER` | Shots at A, B, N. Geometry asserts: header 46, rail block 132 (166 at N), nav 64 (48 at N), dock 328, page width 1027 / 1047. All nine pages reachable by nav click, Alt+letter and Ctrl+PgUp/PgDn in visual order. Compatibility attributes all present. Budget test unchanged and green. |
| 4 | Gauge v2: seven states, thresholds, popover, focus, accessibility, dirty check | `test_gauge.py`: drive the sim through each state and probe pixels: border colour and width per state, dashed border when disconnected, "—" text. Constant input for 10 ticks → 0 gauge draws after the sparkline settles. Value width identical for `8.5` and `118.7`. |
| 5 | Limit pills and automation chips | Each sim limit lights the right pill with the right severity class; row width constant across all on/off combinations; duration appears after 5 s. Rule on, fan policy full and heavy rule each produce their chip; with four active, two chips + "+2". |
| 6 | Lane, bell, popover, toasts | `sim/load 0.95` → a warn row within 11 s with "Open Live"; helper killed → crit row with "Start helper" that restarts it. Five simultaneous warnings → three rows + "2 more warnings". Rows have no close control. Bell badge counts unread; opening clears. With the dock hidden and every dock group folded, all warnings are still in the lane. |
| 7 | Component library: `.zb-seg`, live value + state chip, empty/error/wait placeholders, confirmation helper, tables | `test_live_value.py`: one request per settled value; refused → control returns and chip text matches C6.3; mismatch chip; locked chip with Take back; guarded zone pauses Live. Segmented pending and refused states. |
| 8 | Dock redesign | `no_scroll(dock)` at A and B in default folds with ZenCool connected and with it absent. Custom and Throttle popovers open and apply. Folding each group keeps a severity dot when its warning is active. Details stack updates only the visible child (label-update count). |
| 9 | Pane graph engine and Live page | Shot: four default panes, each with its own unit on the top tick, no right axis. Toggling a pane persists in `ui.graph_series`. Hover gives one tooltip with all series. `no_scroll(page)` at A and B. Budget row "Live". PNG export matches the theme. |
| 10 | Sessions page | Tiles show live stats; event filter works; `no_scroll` at A and B; empty state when not recording; `test_sessions.py` still green. |
| 11 | Benchmarks page | Pre-flight strip, result card (empty, running, finished, invalid), terminal empty state; `result` label text unchanged (existing tests green); `no_scroll` at A and B. |
| 12 | History page | Date and kind fully visible at A with the dock open (no ellipsis in those cells); detail pane states; delete + Undo; replay and trend graphs; Compare unchanged for `cmp_grid` tests. |
| 13 | Memory page | Tiles, graph with a separate pressure pane, table; `mem_top` requests while the page is hidden = 0 (existing gate). |
| 14 | Control: Scenes, Automation, Rules, Laptop | Each section `no_scroll` at A and B (Laptop with policy editors closed). Sustained slider moves burst with it as Amendment A specifies. Requested / MMIO / MSR table marks a mismatch. All Phase 4 and 4B tests green against the new copy. |
| 15 | Control: ZenCool and curve editor | Every ZenCool state shows its placeholder. Curve editor: mouse and keyboard edits produce the same `FIX` lines as Amendment A's tests expect; marker redraw ≤ 1 per second and 0 when hidden; hatched band below `min_run`. |
| 16 | Sensors page restyle | Column widths as specified; folded category shows child severity; Phase 5 gates (0 `read_sensors` when hidden and unpinned) green. |
| 17 | Mod Lab page | Step states render for a shortened protocol; sweep chart marks the best row; cancel restores state (existing tests). |
| 18 | AI page, AI settings dialog, Learn and Evidence dialogs | Page `no_scroll` at A and B (658 / 698 budget). Forecast band present with sim data; ladder highlights the smallest estimate; Manual shows the empty state. Every `explain.py` code renders. AI page hidden → 0 updates (Amendment B gate). |
| 19 | Settings, Health check, Shortcuts, About, scene and rule editors | Health rows have a fix action for every failing check in the sim; `health_lines` still populated. Each settings key in base §4.4 and Amendments A and B is reachable. Editors validate with the C6.3 templates. |
| 20 | Command palette and new shortcuts | Ctrl+K lists every scene, preset and page; Enter runs the action; unavailable entries show a reason. Ctrl+Z undoes a control change and does not fire while an entry has focus. `test_ui_shell.py` shortcut table extended; no shortcut uses a digit or punctuation other than comma. |
| 21 | First run | Fresh config: dialog appears; cancelling pkexec gives limited mode and a lane row; killing the app at step 3 resumes at step 3; with `ZENBENCH_ROOT` set it never appears. |
| 22 | Light theme, high contrast, reduced motion | Shots of Live, Control and AI in light at A; pixel probes confirm surface and ink tokens; contrast test covers light. `gtk-enable-animations` off → window has `no-motion` and revealers do not animate. |
| 23 | Copy pass and i18n | `test_copy.py`: none of the "old" strings of C6.5 remain in visible widgets (walk the widget tree per page); no visible label is all-caps except the allow-list; no visible `n/a` outside the Details fold. `xgettext` extracts with no unwrapped literal in `zb/ui`; app starts with `LANGUAGE=fr` and the nav rail fits (no ellipsis). |
| 24 | Release hardening and packaging | Helper started as root in the sim harness with `ZENBENCH_ROOT` set ignores it (test runs the root branch through a mocked `geteuid`). With `zb.RELEASE`, no settings-key tooltip exists. Package builds; desktop file and metainfo validate with the stock validators if present. |
| 25 | Final audit | For every page at A, B and N: shot saved; `no_scroll` where C3 promises it; keyboard-only walkthrough reaches every control (scripted focus traversal counts focusable widgets = reachable widgets); full budget suite, including the per-page table in C8; a 30-minute hidden soak shows 0 label updates, 0 draws, 0 spawns. |

Order rationale: 1–7 are the foundation every page uses; 8–13 restyle what exists; 14–18 land with or after their engines (Phases 4, 4B, 4C, 5, 7, 4D); 19–25 are product finish. Items 14–18 may be built as soon as their phase exists; nothing in 1–13 depends on them.

---

## Open questions (defaults apply if unanswered)

1. **Lime accent and monochrome chrome.** This is the most visible change. Default: adopt. It is one token (`zb_accent`) to revert to blue, but selection stays neutral either way.
2. **Limits shown as sustained / burst (75 / 90) everywhere,** reversing the "90 / 75" preset labels. Default: yes.
3. **Grouped page order** (Live, Sensors, Memory · Sessions, Benchmarks, History, Mod Lab · Control, AI). Default: yes.
4. **Bundling Inter** (about 1.2 MB for four files†). Default: yes. If no, the fallback stack applies and nothing else changes.
5. **French at launch.** Default: shell, dock, lane, alerts and onboarding translated; pages follow.
6. **Name.** Default: keep ZenBench for now; trademark check before any public release.

---

**For the main session**

Used from memory:
- The owner is in Tunisia and uses an AZERTY keyboard; this is why French is the first translation and why the shortcut rule is strict.
- ZenBench is the owner's own GTK app for the ZenBook 14X, and the laptop-cooling business idea is why product readiness is treated as real.
- The owner prefers direct, concise chat; the report you relay can be short, since this document is for the builder.

Worth remembering (learned from the repository):
- The plans disagree on limit order: presets are named PL2 / PL1 ("90 / 75") while the gauge and Amendment B use PL1 / PL2. This amendment standardises on sustained / burst.
- `docs/PLAN-zenbench2-amendment-B.md` is stored as one line with literal `\n` sequences, so line-based tools cannot page it. Reflowing it would help every later reader.
- The gauge rail made the base spec's 775 px body and Amendment B's 1080 × 775 AI page obsolete; the real page area is 1003 × 658 at the default size.
- The current sidebar does not fit: it overflows even at 940 px tall.