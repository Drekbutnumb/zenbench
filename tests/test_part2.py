import os, sys, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import *

HOME = os.environ['HOME']
DB = os.path.join(HOME, '.config/zenbench/results.jsonl')
def recs(): return [json.loads(l) for l in open(DB)] if os.path.exists(DB) else []
def bench(w, key, label, notes, scores, mce=False):
    sim('cb_scores', scores)
    if mce: sim('cb_mce', 1)
    w.run_label.set_text(label); w.run_notes.set_text(notes)
    w.bbtns[key].emit('clicked')
done = lambda n: (lambda w: w.bench is None and len(recs()) >= n)

# --- parser unit checks (no GUI needed)
P = Z.parse_cinebench
r = P("0024:fixme:x 99999\nRendering (Pass 1)\nCB 13900.50 (0.00)\nRendering (Pass 2)\nCB 14300 (0.00)\nCB 14100.0 (0.00)\nCB 14500 (0.00)\n")
check(r['warmup'] == 13900.5 and r['score'] == 14300 and len(r['passes']) == 4, f'parser: warm-up + median of others {r}')
r = P("wine noise 12345\nCB 15012.37 (0.00)\n"); check(r['score'] == 15012.37 and r['warmup'] is None, f'parser: single pass {r}')
check(P('no score here 1234') == {}, 'parser: nothing found -> empty')

steps = [
    (2.5, lambda w: check(w.helper.ready and w.cfg['wine'].endswith('fakebin/wine'), 'helper ready, paths loaded from config')),
    (0.1, lambda w: bench(w, 'cb3', 'base', 'stock cooler', '13800 14000 14050 13950')),
    ('until', (done(1), 30, 'Cinebench run 1 finished')),
    (0.2, lambda w: check('14000 pts' in w.result.get_text() and 'warm-up 13800' in w.result.get_text(),
                          'result line: ' + w.result.get_text().replace('\n', ' | '))),
    (0.1, lambda w: check(recs()[-1]['label'] == 'base' and recs()[-1]['notes'] == 'stock cooler' and recs()[-1]['valid'] is True
                          and recs()[-1]['pl']['mmio']['pl2'] == 90 and recs()[-1]['pl']['msr']['pl1'] == 75, f"record saved {recs()[-1]}")),
    (0.1, lambda w: w.pw_btns['80_75'].emit('clicked')),
    (1.5, lambda w: bench(w, 'cb3', 'll120-80w', 'pad on separate charger', '14100 14250 14300 14200')),
    ('until', (done(2), 30, 'Cinebench run 2 finished')),
    (0.1, lambda w: check(recs()[-1]['pl']['mmio']['pl2'] == 80 and recs()[-1]['override'] == '80 / 75', 'run 2 saved PL 75/80 + override')),
    (0.1, lambda w: bench(w, 'cb3', 'repeat', '', '13900 14000 14080 14030')),
    ('until', (done(3), 30, 'Cinebench run 3 finished')),
    (0.1, lambda w: bench(w, 'cb3', 'mce-test', '', '14000 14100 14100 14100', mce=True)),
    ('until', (done(4), 30, 'Cinebench run 4 finished')),
    (0.2, lambda w: check(recs()[-1]['valid'] is False and 'INVALID' in w.result.get_text(), 'MCE in kernel log -> INVALID: ' + w.result.get_text()[:90])),
    (0.1, lambda w: w.pw_btns['script'].emit('clicked')),
    # compare tab
    (1.0, lambda w: (w.stack.set_visible_child_name('cmp'), w.cmp_base.set_selected(0))),
    (0.5, lambda w: check(len(w.cmp_rows) == 4, f'compare lists 4 Cinebench results ({len(w.cmp_rows)})')),
    (0.1, lambda w: check(cell(w, 2, 3) == '+250' and 'better' in cell_cls(w, 2, 3), f'run 2 Δ vs base = {cell(w, 2, 3)} {cell_cls(w, 2, 3)}')),
    (0.1, lambda w: check(cell(w, 3, 3) == '+30' and 'noise' in cell_cls(w, 3, 3), f'run 3 Δ {cell(w, 3, 3)} marked noise {cell_cls(w, 3, 3)}')),
    (0.1, lambda w: check(cell(w, 4, 15) == 'INVALID', 'run 4 shown INVALID')),
    (0.3, lambda w: shot('part2-compare')),
    (0.1, lambda w: w.cmp_base.set_selected(1)),
    (0.4, lambda w: check(cell(w, 1, 3) == '-250' and 'worse' in cell_cls(w, 1, 3), f'baseline switch -> run 1 Δ {cell(w, 1, 3)}')),
    (0.1, lambda w: w.cmp_valid.set_active(True)),
    (0.4, lambda w: check(len(w.cmp_rows) == 3, 'hide INVALID -> 3 rows')),
    # stress selector
    (0.1, lambda w: (w.stack.set_visible_child_name('bench'), w.stress_dd.set_selected(2))),
    (0.3, lambda w: check(w.stress_spin.get_visible(), 'custom shows minutes field')),
    (0.1, lambda w: (w.stress_spin.set_value(7), check(w.stress_secs() == 420, 'custom 7 min = 420 s'))),
    (0.1, lambda w: (w.stress_dd.set_selected(1), check(w.stress_secs() == 900 and not w.stress_spin.get_visible(), '15 min = 900 s'))),
    (0.1, lambda w: (w.stress_dd.set_selected(0), check(w.stress_secs() == 180, '3 min = 180 s'))),
    (0.1, lambda w: bench(w, 'stress', 'stress-a', '', '0')),
    ('until', (done(5), 30, 'stress run finished')),
    (0.2, lambda w: check('bogo ops/s' in w.result.get_text(), 'stress result: ' + w.result.get_text().split('\n')[0])),
    # wrong path
    (0.1, lambda w: (w.cfg.update(cinebench_dir='/nope'), w.bbtns['cb10'].emit('clicked'))),
    (0.3, lambda w: check('not found' in w.result.get_text() and w.bench is None, 'missing path reported: ' + w.result.get_text().split('\n')[0])),
    (0.1, lambda w: shot('part2-bench')),
    (0.1, lambda w: check('[ll120-80w]' in open(Z.RESULTS).read() and 'MMIO 75/80 W' in open(Z.RESULTS).read(),
                          'results.txt has label + PL: ' + [l for l in open(Z.RESULTS) if 'll120' in l][0][:160])),
]

def cell_w(w, row, col): return w.cmp_grid.get_child_at(col, row)
def cell(w, row, col): return cell_w(w, row, col).get_label()
def cell_cls(w, row, col): return ' '.join(cell_w(w, row, col).get_css_classes())
sys.exit(run(steps))
