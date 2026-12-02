import os, sys, json, glob, csv
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import *
HOME = os.environ['HOME']
EC = R + '/sim/ecram_37'
PW = R + '/sys/class/hwmon/hwmon5/pwm1_enable'
ec = lambda: int(open(EC).read().strip(), 16)
pw = lambda: open(PW).read().strip()
DB = os.path.join(HOME, '.config/zenbench/results.jsonl')
recs = lambda: [json.loads(l) for l in open(DB)] if os.path.exists(DB) else []
num = lambda t: [float(x) for x in t.replace('MHz', '').replace('/', ' ').split() if x.replace('.', '').isdigit()]
steps = [
    (0.1, lambda w: (sim('load', 0.8), open(EC, 'w').write('0x8b'))),
    (3.5, lambda w: check(w.helper.ready, 'helper ready')),
    (0.1, lambda w: check(len(num(w.live['pact'].get_text())) == 2 and len(num(w.live['peff'].get_text())) == 2,
                          f"P eff {w.live['peff'].get_text()} | P active {w.live['pact'].get_text()} | requested {w.live['pmhz'].get_text()}")),
    (0.1, lambda w: check(num(w.live['pact'].get_text())[0] > num(w.live['peff'].get_text())[0] and
                          num(w.live['pact'].get_text())[0] > num(w.live['eact'].get_text())[0], 'P active > P effective, P active > E active')),
    (0.1, lambda w: w.fan_full_btn.emit('clicked')),
    (1.8, lambda w: check(pw() == '0' and ec() == 0xCB and w.fan_lbl.get_text() == 'Both full · 7600 / 7400 rpm',
                          f'Full speed button: {w.fan_lbl.get_text()}  (pwm1 {pw()}, 0x37 0x{ec():02x})')),
    (0.1, lambda w: check(w.live['rpm'].get_text() == '7600 / 7400 RPM', 'live view: ' + w.live['rpm'].get_text())),
    (0.1, lambda w: w.fan_auto_btn.emit('clicked')),
    (1.8, lambda w: check(pw() == '2' and ec() == 0x8B and w.fan_lbl.get_text().startswith('Both auto'), f'Auto button: {w.fan_lbl.get_text()}')),
    # each fan on its own
    (0.1, lambda w: w.fan_btns['fan2'][0].emit('clicked')),
    (1.8, lambda w: check(ec() == 0xCB and pw() == '2' and w.fan_lbl.get_text().startswith('Fan 1 auto, Fan 2 full · ')
                          and w.fan_lbl.get_text().endswith('/ 7400 rpm'), f'Fan 2 Full only: {w.fan_lbl.get_text()}')),
    (0.1, lambda w: w.fan_btns['fan1'][0].emit('clicked')),
    (1.8, lambda w: check(pw() == '0' and ec() == 0xCB and w.fan_lbl.get_text().startswith('Both full'), f'+ Fan 1 Full: {w.fan_lbl.get_text()}')),
    (0.1, lambda w: w.fan_btns['fan2'][1].emit('clicked')),
    (1.8, lambda w: check(pw() == '0' and ec() == 0x8B and w.fan_lbl.get_text().startswith('Fan 1 full, Fan 2 auto'), f'Fan 2 Auto: {w.fan_lbl.get_text()}')),
    (0.1, lambda w: w.fan_btns['fan1'][1].emit('clicked')),
    (1.8, lambda w: check(pw() == '2' and ec() == 0x8B and w.fan_lbl.get_text().startswith('Both auto'), f'Fan 1 Auto: {w.fan_lbl.get_text()}')),
    (0.1, lambda w: w.fan_btns['fan2'][0].emit('clicked')),
    (1.2, lambda w: shot('fans-each')),
    (0.1, lambda w: w.fan_btns['fan2'][1].emit('clicked')),
    # logger
    (0.1, lambda w: w.start_log()),
    (4.2, lambda w: w.stop_log()),
    (0.5, lambda w: check_csv()),
    (0.1, lambda w: check('P eff' in w.stats_text(w.log_rows_cache) and 'F2' in w.stats_text(w.log_rows_cache),
                          'log summary: ' + w.clock_stats_text(w.log_rows_cache))),
    (0.1, lambda w: w.dialog and w.dialog.force_close()),
    # benchmark with "Fan full": both fans full during, both auto after
    (0.1, lambda w: (sim('cb_scores', '14000 14100 14100 14150'), w.fan_chk.set_active(True), w.run_label.set_text('fans'),
                     w.bbtns['cb3'].emit('clicked'))),
    (1.5, lambda w: check(pw() == '0' and ec() == 0xCB, f'during benchmark: pwm1 {pw()}, 0x37 0x{ec():02x}')),
    ('until', (lambda w: w.bench is None and recs() and recs()[-1]['label'] == 'fans', 30, 'benchmark done')),
    (1.0, lambda w: check(pw() == '2' and ec() == 0x8B, f'after benchmark both auto: pwm1 {pw()}, 0x37 0x{ec():02x}')),
    (0.1, lambda w: check('P eff' in w.result.get_text() and 'F2 7400' in w.result.get_text(), 'result: ' + w.result.get_text().split('\n')[1])),
    (0.1, lambda w: check(recs()[-1]['fan2_max'] == 7400 and recs()[-1]['p_act'] and recs()[-1]['p_eff'] and recs()[-1]['e_act'],
                          f"record: fan2_max {recs()[-1]['fan2_max']} P eff/act {recs()[-1]['p_eff']:.0f}/{recs()[-1]['p_act']:.0f}")),
    (0.1, lambda w: (w.stack.set_visible_child_name('cmp'), w.cmp_kind.set_selected(w.cmp_kinds.index(recs()[-1]['name'])))),
    (0.6, lambda w: check('P eff/act' == w.cmp_grid.get_child_at(7, 0).get_label() and '/' in w.cmp_grid.get_child_at(7, len(w.cmp_rows)).get_label(),
                          'Compare: ' + w.cmp_grid.get_child_at(7, len(w.cmp_rows)).get_label())),
    (0.2, lambda w: (w.stack.set_visible_child_name('bench'), shot('fans-clocks'))),
    # close the app with both fans full
    (0.1, lambda w: w.fan('fan_full')),
    (1.2, lambda w: check(pw() == '0' and ec() == 0xCB, 'fans full before closing')),
]
def check_csv():
    rows = list(csv.DictReader(open(sorted(glob.glob(HOME + '/vrlog-*.csv'))[-1])))
    need = ['p_eff_med', 'p_eff_max', 'p_act_med', 'p_act_max', 'e_eff_med', 'e_act_med', 'fan1_rpm', 'fan2_rpm', 'fan2_mode']
    check(all(k in rows[0] for k in need) and rows[-1]['p_act_med'] not in ('', 'n/a') and rows[-1]['fan2_mode'] == 'auto',
          f"CSV: P eff/act {rows[-1]['p_eff_med']}/{rows[-1]['p_act_med']}  E {rows[-1]['e_eff_med']}/{rows[-1]['e_act_med']}  F2 {rows[-1]['fan2_rpm']} {rows[-1]['fan2_mode']}")
run(steps)
time.sleep(1.5)
check(pw() == '2' and ec() == 0x8B, f'after closing the app: pwm1 {pw()}, 0x37 0x{ec():02x}')
sys.exit(len(FAILS))
