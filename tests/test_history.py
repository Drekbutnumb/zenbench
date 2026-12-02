"""History: Runs list from the DB after a benchmark, baseline delta, Compare grid unchanged, detail, export, edit"""
import os, sys, json, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import *
HOME = os.environ['HOME']
DB = os.path.join(HOME, '.config/zenbench/results.jsonl')
def recs(): return [json.loads(l) for l in open(DB)] if os.path.exists(DB) else []
st = {}
def bench(w, scores, label):
    sim('cb_scores', scores)
    w.run_label.set_text(label)
    st['n'] = len(recs())
    w.bbtns['cb3'].emit('clicked')
done = lambda w: w.bench is None and len(recs()) > st['n']
def runs(w):
    w.stack.set_visible_child_name('cmp')
    w.history.view_runs.set_active(True)
    w.history.reload()
    return [d for d in w.history.rows if d['kind'] == 'bench' and d.get('bench_key') == 'cb3']
steps = [
    (2.5, lambda w: bench(w, '13800 14000 14050 13950', 'h-base')),
    ('until', (done, 30, 'run 1 finished')),
    (0.5, lambda w: check(runs(w) and runs(w)[0]['label'] == 'h-base' and runs(w)[0]['score'] == 14000, 'Runs list has the new row')),
    (0.1, lambda w: (w.history.select_id(runs(w)[0]['id']), w.history.set_baseline())),
    (0.3, lambda w: check(w.store.baseline_for('Cinebench R23 4 s')['label'] == 'h-base', 'baseline set from History')),
    (0.1, lambda w: bench(w, '14100 14300 14250 14200', 'h-two')),
    ('until', (done, 30, 'run 2 finished')),
    (0.5, lambda w: check('Δ vs baseline +250' in w.result.get_text(), 'result card shows Δ vs baseline: ' + w.result.get_text().split('\n')[-1])),
    (0.1, lambda w: (lambda r: check(r[0]['_cells'][6] == '+250' and r[0]['_dcls'] == 'better', f"Runs Δ column {r[0]['_cells'][6]} {r[0]['_dcls']}"))(runs(w))),
    (0.1, lambda w: (w.history.select_id(runs(w)[0]['id']))),
    (0.3, lambda w: check('Score' in w.history.det_lbl.get_text() and 'Benchmark started' in w.history.det_ev.get_text()
                          and len(w.history.replay.w) >= 2, 'detail: summary, events, replay graph')),
    (0.1, lambda w: check(os.path.exists(w.history.export_csv() or '/nope'), 'export CSV')),
    (0.1, lambda w: (w.store.update_session(runs(w)[0]['id'], notes='edited'), w.history.reload())),
    (0.1, lambda w: check(runs(w)[0]['notes'] == 'edited', 'edit stored')),
    (0.1, lambda w: w.history.view_cmp.set_active(True)),
    (0.5, lambda w: check(w.cmp_grid.get_child_at(0, 1) is not None and len(w.cmp_rows) >= 2, f'Compare grid still has cells ({len(w.cmp_rows)} rows)')),
    (0.1, lambda w: check(len(w.history.trend.pts) >= 2, f'trend chart points {len(w.history.trend.pts)}')),
    # imported legacy line not duplicated on restart: new store over the same file
    (0.1, lambda w: check(w.store.import_results_jsonl(DB) == 0, 'restart import adds no duplicates of runs recorded live')),
    (0.1, lambda w: (w.history.view_runs.set_active(True), w.history.filter.set_text('h-two'))),
    (0.5, lambda w: check(len(w.history.rows) == 1, f'filter finds 1 run ({len(w.history.rows)})')),
]
rc = run(steps)
sys.exit(len(FAILS))
