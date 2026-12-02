import os, sys, subprocess
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import *

def click(w, n): w.pw_btns[n].emit('clicked')
SCRIPT = R + '/usr/local/bin/power-profile-auto'
steps = [
    (2.5, lambda w: check(w.helper.ready, 'helper ready')),
    (0.1, lambda w: check('your script' in w.pw_active.get_text(), 'starts on script default: ' + w.pw_active.get_text())),
    (0.1, lambda w: click(w, '80_75')),
    (1.0, lambda w: check(zone() == (75, 80, 448) and zone('intel-rapl:0') == (75, 80, 448), f'80/75 written to both zones {zone()} {zone("intel-rapl:0")}')),
    (1.2, lambda w: check('75 / 80 W' in w.pw_active.get_text() and 'your script' not in w.pw_active.get_text(), 'label shows override: ' + w.pw_active.get_text())),
    (5.5, lambda w: subprocess.run([SCRIPT], capture_output=True)),           # boot timer re-runs the script
    (0.05, lambda w: check(zone()[1] == 90 or w.hold_count == 1, f'script overwrote PL2 (or Hold already caught it) -> {zone()} hold={w.hold_count}')),
    (1.6, lambda w: check(zone()[1] == 80 and w.hold_count == 1, f'HOLD re-applied: {zone()} count={w.hold_count}')),
    (0.1, lambda w: subprocess.run([SCRIPT], capture_output=True)),           # overwritten again right away
    (2.0, lambda w: check(zone()[1] == 90 and w.hold_count == 1, f'2nd re-apply waits (max once per 5 s): {zone()} count={w.hold_count}')),
    (4.0, lambda w: check(zone()[1] == 80 and w.hold_count == 2, f'2nd re-apply after 5 s: {zone()} count={w.hold_count} | {w.pw_info.get_text()!r}')),
    (0.1, lambda w: click(w, '90_75')),
    (1.5, lambda w: check(zone() == (75, 90, 448) and '75 / 90 W · since' in w.pw_active.get_text(), f'90/75 active {zone()}')),
    (0.1, lambda w: sim('ac', 0)),                                             # unplug
    (3.0, lambda w: check(zone() == (15, 25, 56) and 'your script' in w.pw_active.get_text(),
                          f'unplug -> script battery profile {zone()} | {w.pw_active.get_text()} | {w.pw_info.get_text()}')),
    (0.1, lambda w: check(not w.pw_btns['80_75'].get_sensitive(), 'override buttons disabled on battery')),
    (0.1, lambda w: w.set_profile('80_75', 'button')),
    (0.5, lambda w: check('Not applied' in w.pw_info.get_text() and zone()[0] == 15, 'override refused on battery: ' + w.pw_info.get_text())),
    (0.1, lambda w: sim('ac', 1)),
    (1.5, lambda w: click(w, 'script')),
    (1.5, lambda w: check(zone() == (75, 90, 448) and not os.path.exists(R + '/run/zenbench/override'), f'script button -> AC defaults {zone()}, marker cleared')),
    (0.1, lambda w: open(R + '/sys/class/powercap/intel-rapl-mmio:0/constraint_1_power_limit_uw', 'w').write('60000000')),
    (1.5, lambda w: check(w.pw_warn.get_visible() and 'The lower one applies: burst 60 W' in w.pw_warn.get_text(), 'zone mismatch flagged: ' + w.pw_warn.get_text())),
    (0.2, lambda w: shot('part1')),
    (0.1, lambda w: click(w, 'script')),
    (1.0, lambda w: None),
]
sys.exit(run(steps))
