<div align="center">

# ZenBench

### Measure performance. Understand the limits. Compare with evidence.

**A Linux desktop workbench for benchmarking, hardware monitoring, and adaptive thermal control.**

Built around the ASUS Zenbook 14X UX5401ZA, with a native GTK interface, recorded sessions, cooling experiments, and optional ZenCool integration.

![Python](https://img.shields.io/badge/Python-3-3776AB?logo=python&logoColor=white)
![Desktop](https://img.shields.io/badge/Desktop-GTK4_%2B_libadwaita-4A86CF?logo=gtk&logoColor=white)
![Platform](https://img.shields.io/badge/Platform-Linux-334155?logo=linux&logoColor=white)
![Storage](https://img.shields.io/badge/Storage-SQLite-003B57?logo=sqlite&logoColor=white)
![Status](https://img.shields.io/badge/Status-Development-D69B24)

[Overview](#overview) · [Screenshots](#screenshots) · [Features](#features) · [Architecture](#architecture) · [Installation](#installation) · [Testing](#testing) · [Technical report](#technical-report)

</div>

![ZenBench Live dashboard with temperature, package power, clocks, voltage, memory, and the control dock](docs/screenshots/live.png)

<p align="center"><em>The Live workspace: hardware readings, aligned timelines, and controls in one view.</em></p>

---

## Overview

A benchmark score tells you what happened. ZenBench records the conditions that help explain why: power limits, temperatures, clock behavior, fan modes, memory pressure, battery assistance, and throttling.

The application brings those measurements together with benchmark launchers, session history, controlled experiments, and local thermal-model logic. It is designed for investigating a specific laptop and comparing operating profiles or cooling changes under recorded conditions.

### One workflow, from observation to comparison

1. **Observe** temperatures, power, clocks, and limiting conditions on aligned timelines.
2. **Record** a named session with setup details, tags, notes, ambient temperature, and event markers.
3. **Compare** repeated runs in History or use Mod Lab to structure a cooling experiment.
4. **Explore** scenes, bounded controls, and local thermal-model recommendations with the conditions recorded.

**Compatibility:** hardware-control paths target the ASUS Zenbook 14X UX5401ZA. Compatibility with other models is not established. The constants in the source are implementation bounds, not manufacturer-approved operating recommendations.

## Current status

ZenBench is a working, hardware-specific development project with a desktop interface, benchmark integrations, recorded sessions, and local control logic. The screenshots and report document the reviewed snapshot. The adaptive controller and calibration remain experimental; the reproduced measurement issues and validation limits are listed under Testing. Broader hardware support and the build-note items remain future work.

No cloud account, API token, or `.env` file is required for the local application. Benchmark executables and their configured paths are separate prerequisites.

## Features

| Area | Capabilities |
| :--- | :--- |
| **Live monitoring** | Power, temperatures, clocks, fans, limiting conditions, memory, and battery-related readings. |
| **Sensor browser** | Current/min/max/average readings, category selection, pinned sensors, and tiered sampling. |
| **Benchmark integration** | Cinebench R23 through Wine, Geekbench 7, Blender, 7-Zip through Phoronix Test Suite, and stress-ng. |
| **Sessions and history** | SQLite-backed samples, events, conditions, notes, labels, baselines, and comparisons. |
| **Mod Lab** | Precheck, cooldown, idle/load/recovery stages, optional Cinebench, and power sweeps. |
| **Control** | Bounded power settings, fan modes, charge thresholds, named energy preferences, scenes, and rules. |
| **Adaptive intelligence** | Local thermal estimation, workload classification, recommendations, calibration, and a proven-limit ledger. |
| **ZenCool** | Optional external serial blower controller, alarms, software curves, and guardian recovery. |
| **Exports** | Legacy text/JSONL results, CSV logging, graph images, and a one-page before/after PDF. |
| **Desktop workflow** | Command palette, keyboard shortcuts, onboarding, alerts, and theme handling. |

The interface provides **Live, Sensors, Memory, Sessions, Benchmarks, History, Mod Lab, Control, and AI** pages.

## Screenshots

Captured by the project creator on **2 December 2026**. These images show the running application and its current interface. Displayed readings, model estimates, and saved-run lists are snapshots, not independently validated performance results.

<details>
<summary><strong>Observe - sensors and memory</strong></summary>

<table>
<tr>
<td width="50%"><img src="docs/screenshots/sensors.png" alt="ZenBench Sensors page showing searchable temperature readings with minimum and maximum values" width="100%"></td>
<td width="50%"><img src="docs/screenshots/memory.png" alt="ZenBench Memory page showing memory history and per-application proportional memory usage" width="100%"></td>
</tr>
<tr>
<td><strong>Sensors.</strong> Search grouped readings, inspect min/max values, and pin the signals you want to follow.</td>
<td><strong>Memory.</strong> Connect RAM use and pressure history with application-level memory accounting.</td>
</tr>
</table>

</details>

<details>
<summary><strong>Record and revisit - sessions and history</strong></summary>

<table>
<tr>
<td width="50%"><img src="docs/screenshots/sessions.png" alt="ZenBench Sessions page with session name, tags, setup, ambient temperature, markers, and an event timeline" width="100%"></td>
<td width="50%"><img src="docs/screenshots/history.png" alt="ZenBench History page listing saved benchmark runs with filters, baseline, comparison, and export controls" width="100%"></td>
</tr>
<tr>
<td><strong>Sessions.</strong> Keep experiment context alongside samples, events, and markers.</td>
<td><strong>History.</strong> Revisit saved runs, select baselines, compare results, and export records.</td>
</tr>
</table>

</details>

<details>
<summary><strong>Experiment - benchmarks and Mod Lab</strong></summary>

<table>
<tr>
<td width="50%"><img src="docs/screenshots/benchmarks.png" alt="ZenBench benchmark launcher with Cinebench, 7-Zip, Geekbench, Blender, stress, labels, and notes" width="100%"></td>
<td width="50%"><img src="docs/screenshots/mod-lab.png" alt="ZenBench Mod Lab showing the staged test protocol, cooling experiment options, and selectable power sweep limits" width="100%"></td>
</tr>
<tr>
<td><strong>Benchmarks.</strong> Launch a configured workload with a label, notes, and setup context.</td>
<td><strong>Mod Lab.</strong> Structure precheck, cooldown, idle, load, recovery, and report stages; configure power sweeps.</td>
</tr>
</table>

</details>

<details>
<summary><strong>Control and learn - scenes and adaptive intelligence</strong></summary>

<table>
<tr>
<td width="50%"><img src="docs/screenshots/control.png" alt="ZenBench Control page listing Max cooling, Quiet dev, Benchmark, and Stock scenes with apply and edit actions" width="100%"></td>
<td width="50%"><img src="docs/screenshots/ai.png" alt="ZenBench AI page with manual, recommendation and automatic modes, calibration options, forecast, model status, and known limits" width="100%"></td>
</tr>
<tr>
<td><strong>Control.</strong> Save and apply scenes; organize automation, rules, laptop settings, and optional ZenCool controls.</td>
<td><strong>AI.</strong> Inspect local model status, forecasts, workload classification, calibration options, and observed operating limits.</td>
</tr>
</table>

</details>

Open any image to inspect it at full resolution. The optional ZenCool controller is disconnected in these captures.

## Benchmark integrations

ZenBench orchestrates external benchmark programs; it does not replace their scoring engines. Install the tools you intend to use and configure their paths in Settings. Missing tools are reported before launch.

Cinebench entries use 3-minute or 10-minute CPU minimum durations. Learning and stress workloads serve different purposes and should not be presented as interchangeable standardized benchmark scores.

## Architecture

```mermaid
flowchart TD
    UI[GTK4 / libadwaita desktop] --> CORE[Sessions, metrics, validity, experiments]
    CORE --> DB[(SQLite)]
    UI --> CLIENT[JSON-lines helper client]
    CLIENT --> HELPER[polkit-authorized hardware helper]
    HELPER --> HW[Fixed sensor and hardware-control paths]
    HELPER --> MODEL[Local thermal model and calibration logic]
    UI --> BENCH[External benchmark processes]
    UI --> ZC[Optional ZenCool serial device]
```

The desktop and benchmarks run as the ordinary user. Privileged operations pass through a command-dispatched helper started using `pkexec`. The helper validates supported commands and values; the interface does not need to run as root.

Core state machines and model calculations are separated from the hardware operations so they can be tested with fake actuators, virtual clocks, and a simulated thermal plant.

### Adaptive intelligence

The adaptive logic uses recursive least squares, filtered histories, workload classes, and observed operating limits. It runs locally and does not require a cloud API or language model.

Model forecasts and simulated gains are estimates. They require validation against real-device traces before being treated as measured hardware improvements.

### Recovery mechanisms

The code includes fan-auto restoration on application disconnect and normal signals, watchdogs, guardian processes, and adaptive-controller handback. Restore behavior depends on the active control state; closing the application should not be described as resetting every manual setting in all circumstances.

## Installation

The installer targets an **apt-based Linux system** with GTK4, libadwaita, Python GObject bindings, VTE, polkit, and systemd support.

Clone the repository and run the installer:

```bash
git clone https://github.com/Drekbutnumb/zenbench-source.git
cd zenbench-source
./install.sh
```

The installer requests administrator authorization. It installs the application under `/usr/local/lib/zenbench`, adds a desktop entry and polkit policy, configures kernel-module loading, enables a fan-auto boot service, and installs ZenCool serial-device rules.

The installer attempts to load `msr` and `acpi_call`; it does not install a missing `acpi_call` module package. Readings and controls depend on the required kernel interfaces being available.

Open **ZenBench** from the application menu after installation. Install external benchmark tools separately, then set their paths in the application. Do not run the desktop interface with `sudo`.

Remove the installation with:

```bash
./uninstall.sh
```

Read the install and uninstall scripts before applying them to a different system. This review did not execute installation or hardware controls.

## Data and reproducibility

The main application data lives under `~/.config/zenbench/`, including configuration, settings, the SQLite database, and legacy structured results. Export destinations are configurable.

For a meaningful comparison, record the setup, ambient temperature, charger and battery state, firmware/kernel, fan modes, starting temperature, power limits, and background load. Use repeated runs and report variability rather than selecting a single best score.

The store can fall back to an in-memory database if persistent storage fails. That keeps a run alive but changes durability; in-memory data is not equivalent to a saved recording.

## Testing

The source includes 37 `test_*.py` scripts spanning pure logic, simulations, helper behavior, and GUI scenarios. They are executable scripts rather than a single pytest suite.

Examples from the repository root:

```bash
python3 tests/test_validity.py
python3 tests/test_lab_unit.py
python3 tests/test_optimizer.py
python3 tests/test_brain.py
```

Some tests require GTK/Python bindings even when no window is opened. The full runner, `tests/run_all.sh`, also requires the documented simulator setup, Xvfb, and Python 3.12; it manages shared scratch paths and simulator processes. Inspect it before running on a working desktop.

### Recorded source-review results

On **2 December 2026**, the accompanying technical review recorded:

- Successful syntax parsing of 96 `.py` files and the extensionless helper.
- **12 selected unit/simulation scripts passed**, with 176 passing printed checks.
- Successful generation of the built-in comparison PDF in its unit test.

These results cover the selected source snapshot. They do not claim that the entire suite, real benchmarks, GUI workflows, or physical-device recovery were validated. Test logs and source fingerprints are included with the report evidence.

### Known measurement findings

The review reproduced two issues in the current source:

1. Battery-assistance validity penalties depend on the sampling interval because seconds are compared with a sample count.
2. Summary-level power-change detection compares endpoints and can miss a change that is restored before the run ends.

The report documents reproductions and recommended regression cases. These findings have not been patched. Build notes also identify unfinished work including French translation and calibration-report integration.

## Technical report

- [Professional technical report - PDF](docs/report/ZenBench-Technical-Report.pdf)
- [Browser-readable technical report - HTML](docs/report/ZenBench-Technical-Report.html)
- [Test results](docs/report/evidence/test-results.json)
- [Reproduced findings](docs/report/evidence/reproduced-findings.json)
- [Review snapshot fingerprints](docs/report/evidence/source-manifest.json)
- [Test logs](docs/report/evidence/test-logs/)

The report covers architecture, monitoring, benchmark methodology, persistence, adaptive control, recovery, executed checks, limitations, and an engineering roadmap. Source fingerprints refer to the reviewed software snapshot before this README and report were added.

## Project structure

```text
zenbench/
├── zenbench.py          # Desktop entry point
├── zenbench-helper      # Privileged hardware service process
├── zb_brain.py          # Thermal estimation and adaptive decisions
├── zb_explore.py        # Calibration state machine
├── zb/
│   ├── core/            # Storage, recording, sensors, controls, analysis
│   ├── ui/              # Desktop shell, pages, graphs, assets
│   └── zc_guardian.py   # External blower recovery process
├── tests/               # Logic, simulation, helper, and GUI checks
├── docs/                # Design plans, screenshots, build notes, and report
├── install.sh
└── uninstall.sh
```

### Contributing

Keep changes focused and identify the hardware, firmware, kernel, and test environment used. For metrics changes, include interval and missing-data cases. For control changes, document validation, ownership, and restore behavior. Distinguish simulated evidence from physical measurements.

---

<div align="center">

**ZenBench · Performance with context. Experiments with a record.**

</div>
