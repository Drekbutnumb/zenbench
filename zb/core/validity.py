"""Run validity (base spec §6 fixed rules) and noise groups. Pure."""
import math, statistics

LABEL = [(85, 'clean'), (60, 'usable'), (0, 'doubtful')]


def validity(cond, summary, events=(), kind='bench', missing_pct=0.0, start_temp_c=55, pre_load_pct=10, n_expected=None):
    """returns (score 0-100, [reasons])"""
    score = 100
    why = []

    def sub(pts, text):
        nonlocal score
        score -= pts
        why.append(f'{text} (−{pts})')
    st = cond.get('start_tc')
    if st is not None and st > start_temp_c:
        sub(min(20, int(round(st - start_temp_c))), f'started hot ({st:.0f} °C)')
    if (cond.get('pre_load_pct') or 0) > pre_load_pct:
        sub(15, f"background load {cond['pre_load_pct']:.0f} % before start")
    if cond.get('ac') is False:
        sub(30, 'charger offline')
    a_s = (summary or {}).get('assist_s') or 0
    dur = (summary or {}).get('n') or 0
    if a_s > 0:
        if dur and a_s > 0.10 * dur:
            sub(20, f'battery assisted the charger for {a_s:.0f} s')
        else:
            sub(10, 'battery assisted the charger')
    if (summary or {}).get('pl_changed'):
        sub(25, 'power limits changed during the run')
    z = cond.get('zones') or {}
    a, b = z.get('mmio') or {}, z.get('msr') or {}
    if a and b and any(a.get(k) is not None and b.get(k) is not None and abs(a[k] - b[k]) > 0.5 for k in ('pl1', 'pl2')):
        sub(10, 'the two power zones disagree')
    if kind == 'bench' and cond.get('ppd_profile') not in (None, '', 'n/a', 'performance'):
        sub(10, f"power profile is {cond.get('ppd_profile')}")
    kinds = [e.get('kind') for e in events]
    if 'fan_mode_changed' in kinds:
        sub(10, 'fan mode changed mid-run')
    if ((summary or {}).get('mem') or {}).get('limited'):
        sub(20, 'memory-limited')
    if any(k == 'zc_alarm' or (k == 'alert' and str((e.get('data') or {}).get('id', '')).startswith('zc_'))
           for k, e in zip(kinds, events)):
        sub(10, 'ZenCool alarm during the run')
    if 'zc_lost' in kinds:
        sub(5, 'ZenCool lost mid-run')
    if missing_pct > 5:
        sub(10, f'{missing_pct:.0f} % of samples missing')
    return max(0, score), why


def label(score):
    for lim, name in LABEL:
        if score is not None and score >= lim:
            return name
    return 'doubtful'


def noise_group_key(s):
    sm = s.get('summary') or {}
    c = s.get('conditions') or {}
    pl = sm.get('pl_end') or c.get('zones') or {}
    m = (pl.get('mmio') or {}) if isinstance(pl, dict) else {}
    return (s.get('bench_name'), s.get('setup_id'), m.get('pl1'), m.get('pl2'), c.get('fan1_mode'), c.get('fan2_mode'),
            (c.get('zencool') or {}).get('mode'), (c.get('ai') or {}).get('profile_id'))


def noise(runs, kind=None, baseline=None, cinebench_pts=100):
    """max(2 sd, 0.3 % of mean) with >= 3 valid runs of the same group; else the fallback"""
    sc = [r['score'] for r in runs if r.get('score') is not None and r.get('valid') != 0 and not r.get('cancelled')]
    if len(sc) >= 3:
        return max(2 * statistics.stdev(sc), 0.003 * statistics.mean(sc)), 'measured'
    if kind == 'cinebench':
        return float(cinebench_pts), 'default'
    return abs(baseline or (sc[0] if sc else 0)) * 0.01, 'default'


def limited_by(summary, n=2):
    ls = (summary or {}).get('limits_s') or {}
    top = sorted(((k, v) for k, v in ls.items() if v and k not in ('MAX-TURBO',)), key=lambda x: -x[1])[:n]
    return ', '.join(f'{k} {v:.0f} s' for k, v in top) or 'nothing'


def derived(rows, summary, ambient=None, load_end_t=None):
    """c_per_w and recovery_s (others are in metrics.summarize)"""
    out = {}
    sw = (summary or {}).get('sustained_w')
    st = (summary or {}).get('steady_tc')
    if ambient is not None and sw and st is not None:
        out['c_per_w'] = (st - ambient) / sw
    if load_end_t is not None:
        after = [r for r in rows if r.get('t') is not None and r['t'] >= load_end_t and r.get('tc') is not None]
        hit = next((r['t'] for r in after if r['tc'] < 60), None)
        out['recovery_s'] = (hit - load_end_t) if hit is not None else None
    if summary and summary.get('avg_w') and summary.get('score'):
        out['score_per_w'] = summary['score'] / summary['avg_w']
    return out
