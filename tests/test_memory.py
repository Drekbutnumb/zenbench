import os, sys, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import *
HOME = os.environ['HOME']
DB = os.path.join(HOME, '.config/zenbench/results.jsonl')
recs = lambda: [json.loads(l) for l in open(DB)] if os.path.exists(DB) else []
mb = lambda w, k: w.membig[k].get_text()
def grid_names(w):
    g, out, r = w.memtop_grid, [], 1
    while g.get_child_at(0, r):
        out.append((g.get_child_at(0, r).get_label(), g.get_child_at(1, r).get_label(), g.get_child_at(4, r).get_label())); r += 1
    return out
st = {}
steps = [
    (0.1, lambda w: (sim('memused', 9.5), sim('swapping', 0))),
    (3.0, lambda w: (check(w.helper.ready, 'helper ready'), w.stack.set_visible_child_name('mem'))),
    (0.1, lambda w: check(mb(w, 'used').endswith(' GB') and abs(float(mb(w, 'used').split()[0]) - 9.5) <= 0.3 and
                          abs(float(mb(w, 'avail').split()[0]) - 5.9) <= 0.3, f"USED {mb(w, 'used')}  AVAILABLE {mb(w, 'avail')}  {mb(w, 'pct')}")),
    (0.1, lambda w: check(not w.mem_warn.get_visible(), 'no memory warning at 9.5 GB used')),
    (0.1, lambda w: check(w.memv['swap'].get_text() == '0.30 / 4.0 GB' and w.memv['psi'].get_text().startswith('0.0'),
                          f"swap {w.memv['swap'].get_text()}  pressure {w.memv['psi'].get_text()}")),
    (3.5, lambda w: check(grid_names(w)[:3] == [('Android emulator', '2.19 GB', '1'), ('Chrome', '1.91 GB', '3'), ('Node.js', '811 MB', '2')],
                          f'top apps grouped: {grid_names(w)[:5]}')),
    (0.1, lambda w: check('256 MB' in w.mem_gpu_lbl.get_text() and 'Chrome' in w.mem_gpu_lbl.get_text(), w.mem_gpu_lbl.get_text())),
    # backend under memory pressure
    (0.1, lambda w: (w.start_log(), sim('memused', 14.4), sim('swapping', 1), sim('oom', 1))),
    (2.5, lambda w: check(w.mem_warn.get_visible() and 'Low memory' in w.mem_warn.get_text() and 'Swapping IN' in w.mem_warn.get_text()
                          and 'killed' in w.mem_warn.get_text(), 'warning: ' + w.mem_warn.get_text().replace('\n', ' | '))),
    (0.1, lambda w: check('crit' in w.mem_bar.get_css_classes(), 'bar turns red')),
    (0.1, lambda w: check(float(w.memv['swapio'].get_text().split()[0]) > 5 and w.memv['oom'].get_text().startswith('1'),
                          f"swap in/out {w.memv['swapio'].get_text()}  OOM {w.memv['oom'].get_text()}")),
    (0.1, lambda w: (w.stack.set_visible_child_name('mem'))),
    (2.0, lambda w: shot('mem-tab')),
    (0.1, lambda w: w.stop_log()),
    (0.5, lambda w: check('MEMORY-LIMITED' in w.stats_text(w.log_rows_cache) and 'peak used 14.' in w.stats_text(w.log_rows_cache),
                          'log summary: ' + w.mem_stats_text(w.log_rows_cache).replace('\n', ' | '))),
    (0.1, lambda w: shot('mem-summary')),
    (0.1, lambda w: w.dialog and w.dialog.force_close()),
    (0.1, lambda w: check_csv()),
    # benchmark under pressure is flagged; normal one is not
    (0.1, lambda w: (sim('cb_scores', '14000 14100 14100'), w.run_label.set_text('swapping'), w.bbtns['cb3'].emit('clicked'))),
    ('until', (lambda w: w.bench is None and recs() and recs()[-1]['label'] == 'swapping', 30, 'bench under memory pressure done')),
    (0.2, lambda w: check(recs()[-1]['mem_limited'] and 'MEMORY-LIMITED' in w.result.get_text(), 'run flagged MEMORY-LIMITED: ' + w.result.get_text().split('\n')[-1])),
    (0.1, lambda w: (sim('memused', 8), sim('swapping', 0))),
    (12.0, lambda w: (w.run_label.set_text('normal'), w.bbtns['cb3'].emit('clicked'))),
    ('until', (lambda w: w.bench is None and recs()[-1]['label'] == 'normal', 30, 'normal bench done')),
    (0.2, lambda w: check(not recs()[-1]['mem_limited'] and abs(recs()[-1]['mem_peak_gb'] - 8.2) < 0.3, f"normal run not flagged, RAM peak {recs()[-1]['mem_peak_gb']:.1f} GB")),
    (0.1, lambda w: (w.stack.set_visible_child_name('cmp'), w.cmp_kind.set_selected(w.cmp_kinds.index(recs()[-1]['name'])))),
    (0.6, lambda w: check(any('MEM-LIMITED' in (w.cmp_grid.get_child_at(15, r).get_label() if w.cmp_grid.get_child_at(15, r) else '') for r in range(1, 10)),
                          'Compare shows MEM-LIMITED + RAM peak column')),
    (0.2, lambda w: shot('mem-compare')),
    (0.1, lambda w: w.stack.set_visible_child_name('mem')),
    (1.0, lambda w: shot('mem-tab-normal')),
]
def check_csv():
    import csv, glob
    rows = list(csv.DictReader(open(sorted(glob.glob(HOME + '/vrlog-*.csv'))[-1])))
    need = ['mem_used_gb', 'mem_avail_gb', 'mem_cache_gb', 'swap_used_gb', 'swap_in_mbs', 'psi_mem_some', 'major_faults_s', 'oom_kills']
    check(all(k in rows[0] for k in need) and float(rows[-1]['mem_used_gb']) > 14, f"CSV memory columns ok, last used {rows[-1]['mem_used_gb']} GB, swap in {rows[-1]['swap_in_mbs']} MB/s")
sys.exit(run(steps))
