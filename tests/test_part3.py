import os, sys, glob
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import *

BAT = R + '/sys/class/power_supply/BAT0/charge_control_end_threshold'
txt = lambda w, k: w.live[k].get_text()
st = {}
steps = [
    (0.1, lambda w: sim('load', 0.8)),
    (3.0, lambda w: check(w.helper.ready, 'helper ready')),
    (0.1, lambda w: check(not hasattr(w.live, 'mhz') and 'mhz' not in w.live, '"Max core clock" row removed')),
    (0.1, lambda w: check(txt(w, 'pmhz').endswith('MHz') and txt(w, 'emhz').endswith('MHz') and
                          float(txt(w, 'pmhz').split()[0]) > float(txt(w, 'emhz').split()[0]),
                          f"P/E median clocks: P {txt(w, 'pmhz')}  E {txt(w, 'emhz')}")),
    (0.1, lambda w: check(abs(float(txt(w, 'vid').split()[0]) - (0.70 + 0.55 * 0.8)) < 0.01, f"VID from MSR 0x198: {txt(w, 'vid')}")),
    (0.1, lambda w: check(abs(w.last['amps'] - w.last['w'] / w.last['vcore']) < 0.01 and txt(w, 'amps').endswith(' A'),
                          f"est. current = W/V: {w.last['w']:.1f} W / {w.last['vcore']:.3f} V = {txt(w, 'amps')}")),
    (0.1, lambda w: sim('load', 0.45)),
    (1.5, lambda w: check('on' in w.badges['MAX-TURBO'].get_css_classes(), 'MAX-TURBO badge lights (bit 12)')),
    # battery assist
    (0.1, lambda w: check(not w.assist.get_visible(), 'no battery warning while charging')),
    (0.1, lambda w: sim('batmode', 'assist')),
    (1.6, lambda w: check(w.assist.get_visible() and 'battery is supplying' in w.assist.get_text(), 'red warning: ' + w.assist.get_text())),
    (0.1, lambda w: shot('part3-assist')),
    (0.1, lambda w: sim('ac', 0)),
    (1.6, lambda w: check(not w.assist.get_visible(), 'no warning on battery (charger offline is normal)')),
    (0.1, lambda w: (sim('ac', 1), sim('batmode', 'charge'))),
    (0.1, lambda w: w.pw_btns['script'].emit('clicked')),
    # charge limit
    (2.5, lambda w: check(w.chg_btns[100].get_active() and w.chg_lbl.get_text() == '100 %', 'charge limit shows 100 %')),
    (0.1, lambda w: w.chg_btns[80].set_active(True)),
    (1.5, lambda w: check(open(BAT).read().strip() == '80' and w.chg_lbl.get_text() == '80 %', f'charge limit -> 80 written: {open(BAT).read().strip()}')),
    (0.1, lambda w: w.chg_btns[100].set_active(True)),
    (1.5, lambda w: check(open(BAT).read().strip() == '100', 'charge limit -> 100')),
    # logger CSV + summary with new fields
    (0.1, lambda w: w.start_log()),
    (0.1, lambda w: sim('load', 0.45)),
    (4.2, lambda w: w.stop_log()),
    (0.5, lambda w: check_csv(w)),
    (0.1, lambda w: check('MAX-TURBO' in w.stats_text(w.last_rows) and 'P eff' in w.stats_text(w.last_rows),
                          'summary has MAX-TURBO + P/E + VID')),
    (0.3, lambda w: shot('part3-summary')),
    (0.1, lambda w: w.dialog and w.dialog.force_close()),
    # graph PNG
    (0.5, lambda w: w.png_btn.emit('clicked')),
    (0.5, lambda w: check(bool(glob.glob(os.environ['HOME'] + '/zenbench-graph-*.png')) and 'Saved' in w.png_lbl.get_text(),
                          'graph PNG saved: ' + w.png_lbl.get_text())),
    (0.1, lambda w: check(len(w.graph.v) > 5 and any(w.graph.pm), 'graph has VID + P-core lines')),
    # hung read_sample must not pile up requests
    (0.1, lambda w: (sim('hang', 1), st.update(id0=w.helper.next_id))),
    (6.0, lambda w: check(w.helper.next_id - st['id0'] <= 2 and 'slow to answer' in w.hlabel.get_text(),
                          f"hung read: {w.helper.next_id - st['id0']} request(s) sent in 6 s | {w.hlabel.get_text()}")),
    (0.1, lambda w: os.unlink(R + '/sim/hang')),
    (2.5, lambda w: check(w.helper.next_id - st['id0'] >= 3 and 'running' in w.hlabel.get_text() and w.big['w'].get_text() != 'n/a',
                          f"recovered: {w.hlabel.get_text()}")),
    (0.1, lambda w: (w.stack.set_visible_child_name('log'), sim('load', 'wave'))),
    (4.0, lambda w: shot('part3-graph')),
]

def check_csv(w):
    import csv
    path = sorted(glob.glob(os.environ['HOME'] + '/vrlog-*.csv'))[-1]
    rows = list(csv.DictReader(open(path)))
    w.last_rows = w.log_rows_cache
    need = ['p_mhz_median', 'e_mhz_median', 'vcore_v', 'est_amps', 'max_turbo', 'battery_assist_w', 'pl1_mmio', 'pl2_msr', 'override']
    check(all(k in rows[0] for k in need) and len(rows) >= 3, f'CSV has new columns ({len(rows)} rows)')
    check(any(r['max_turbo'] == '1' for r in rows), 'CSV max_turbo column records the bit')
sys.exit(run(steps))
