"""Sample conversion (live dict <-> DB row) and session summaries. No GTK."""
import statistics
from zb.core.common import LIMITS, MEM_LIMITED_PSI, MEM_LIMITED_SWAPIN_MB

BST = {'Charging': 1, 'Discharging': 2, 'Full': 3, 'Not charging': 4}
BST_NAME = {v: k for k, v in BST.items()}
F2 = {'full': 0, 'auto': 2}
F2_NAME = {0: 'full', 2: 'auto'}
ZC_MODE = {'AUTO': 0, 'QUIET': 1, 'MAX': 2, 'FIX': 3}


def to_row(s):
    """live sample dict (window.on_sample) -> samples columns"""
    lim = s.get('limits')
    bits = None
    if lim:
        bits = 0
        for i, n in enumerate(LIMITS):
            if lim.get(n):
                bits |= 1 << i
    z = s.get('zones') or {}
    m = s.get('mem') or {}
    zc = s.get('zc') or {}
    t = zc.get('t') or [None] * 4
    d = {'w': s.get('w'), 'tc': s.get('tc'), 'tb': s.get('tb'), 'p_req': s.get('p_mhz'), 'e_req': s.get('e_mhz'),
         'max_mhz': s.get('mhz'), 'vcore': s.get('vcore'), 'amps': s.get('amps'),
         'bst': BST.get(s.get('bst'), 0) if s.get('bst') else None, 'bw': s.get('bw'), 'assist': s.get('assist'),
         'f1rpm': s.get('rpm'), 'f1mode': s.get('fan'), 'f2rpm': s.get('f2rpm'), 'f2mode': F2.get(s.get('f2mode')),
         'lim': bits, 'raw64f': s.get('raw'),
         'pl1_mmio': (z.get('mmio') or {}).get('pl1'), 'pl2_mmio': (z.get('mmio') or {}).get('pl2'),
         'pl1_msr': (z.get('msr') or {}).get('pl1'), 'pl2_msr': (z.get('msr') or {}).get('pl2'),
         'ovr': s.get('override'),
         'mem_used': m.get('used'), 'mem_avail': m.get('avail'), 'mem_cache': m.get('cache'), 'swap_used': m.get('swap_used'),
         'swap_in': m.get('swap_in'), 'swap_out': m.get('swap_out'), 'psi_mem_some': m.get('psi_some'),
         'psi_mem_full': m.get('psi_full'), 'majflt': m.get('majflt'), 'commit_gb': m.get('commit'), 'oom': m.get('oom'),
         'psi_cpu_some': s.get('psi_cpu'), 'psi_io_some': s.get('psi_io'),
         'zc_rpm': zc.get('rpm'), 'zc_duty': zc.get('duty'), 'zc_mode': ZC_MODE.get(zc.get('mode')),
         'zc_alarm': zc.get('alarm'), 'tpkg': s.get('tpkg')}
    for k in ('peff', 'pefx', 'pact', 'pacx', 'eeff', 'eefx', 'eact', 'eacx'):
        d[k] = s.get(k)
    for i in range(4):
        d[f'zc_t{i}'] = t[i] if i < len(t) else None
    ai = s.get('ai_row') or {}
    d.update({k: ai.get(k) for k in ('ai_cls', 'ai_conf', 'ai_pred15', 'ai_active', 'ai_pl1', 'ai_pl2', 'ti')})
    return d


def to_legacy(r):
    """samples row -> the old in-memory row shape used by stats_text / mem_stats / clock_stats"""
    bits = r.get('lim')
    lim = None if bits is None else {n: bool(bits >> i & 1) for i, n in enumerate(LIMITS)}
    mem = {'used': r.get('mem_used'), 'avail': r.get('mem_avail'), 'cache': r.get('mem_cache'),
           'swap_used': r.get('swap_used'), 'swap_in': r.get('swap_in'), 'swap_out': r.get('swap_out'),
           'psi_some': r.get('psi_mem_some'), 'psi_full': r.get('psi_mem_full'), 'majflt': r.get('majflt'),
           'commit': r.get('commit_gb'), 'oom': r.get('oom')}
    d = {'t': r.get('t'), 'w': r.get('w'), 'tc': r.get('tc'), 'tb': r.get('tb'), 'p_mhz': r.get('p_req'),
         'e_mhz': r.get('e_req'), 'mhz': r.get('max_mhz'), 'vcore': r.get('vcore'), 'amps': r.get('amps'),
         'bst': BST_NAME.get(r.get('bst')), 'bw': r.get('bw'), 'assist': r.get('assist'), 'rpm': r.get('f1rpm'),
         'fan': r.get('f1mode'), 'f2rpm': r.get('f2rpm'), 'f2mode': F2_NAME.get(r.get('f2mode')), 'limits': lim,
         'raw': r.get('raw64f'), 'mem': mem if r.get('mem_used') is not None else None, 'override': r.get('ovr'),
         'zc_t': [r.get(f'zc_t{i}') for i in range(4)], 'zc_rpm': r.get('zc_rpm'), 'zc_duty': r.get('zc_duty')}
    for k in ('peff', 'pefx', 'pact', 'pacx', 'eeff', 'eefx', 'eact', 'eacx'):
        d[k] = r.get(k)
    return d


def _med(v):
    return statistics.median(v) if v else None


def summarize(rows, interval_s=1.0):
    """DB sample rows -> summary JSON (§4.2)"""
    def col(k):
        return [r[k] for r in rows if r.get(k) is not None]
    n = len(rows)
    w, tc, tb = col('w'), col('tc'), col('tb')
    out = {'n': n}
    if not n:
        return out
    dt = interval_s
    if n > 1:
        span = rows[-1]['t'] - rows[0]['t']
        if span > 0:
            dt = span / (n - 1)
    out['avg_w'] = sum(w) / len(w) if w else None
    out['max_w'] = max(w) if w else None
    half = [r['w'] for r in rows[n // 2:] if r.get('w') is not None]
    out['sustained_w'] = _med(half)
    out['energy_wh'] = sum(w) * dt / 3600 if w else None
    out['avg_tc'] = sum(tc) / len(tc) if tc else None
    out['max_tc'] = max(tc) if tc else None
    out['p95_tc'] = sorted(tc)[int(0.95 * (len(tc) - 1))] if tc else None
    out['max_tb'] = max(tb) if tb else None
    out['secs_ge_90'] = sum(1 for x in tc if x >= 90) * dt
    known = [r for r in rows if r.get('lim') is not None]
    out['limits_pct'] = {nm: (100.0 * sum(1 for r in known if r['lim'] >> i & 1) / len(known) if known else None)
                         for i, nm in enumerate(LIMITS)}
    out['limits_s'] = {nm: sum(1 for r in known if r['lim'] >> i & 1) * dt for i, nm in enumerate(LIMITS)}
    th = [r['t'] for r in known if r['lim'] >> LIMITS.index('THERMAL') & 1]
    out['time_to_thermal_s'] = (th[0] - rows[0]['t']) if th else None
    out['clocks'] = {'peff': _med(col('peff')), 'pact': _med(col('pact')), 'eeff': _med(col('eeff')),
                     'eact': _med(col('eact')), 'pact_max': max(col('pacx')) if col('pacx') else None,
                     'eact_max': max(col('eacx')) if col('eacx') else None}
    out['p_req_med'], out['e_req_med'] = _med(col('p_req')), _med(col('e_req'))
    out['vcore_max'] = max(col('vcore')) if col('vcore') else None
    out['amps_max'] = max(col('amps')) if col('amps') else None
    ast = col('assist')
    out['assist_s'] = len(ast) * dt
    out['assist_max_w'] = max(ast) if ast else None
    out['fan1_max'] = max(col('f1rpm')) if col('f1rpm') else None
    out['fan2_max'] = max(col('f2rpm')) if col('f2rpm') else None
    used, avail, psi, psf, sin = col('mem_used'), col('mem_avail'), col('psi_mem_some'), col('psi_mem_full'), col('swap_in')
    oom = col('oom')
    mem = {'peak_used': max(used) if used else None, 'min_avail': min(avail) if avail else None,
           'psi_max': max(psi) if psi else None, 'psi_full_max': max(psf) if psf else None,
           'swap_in_mb': sum(sin) * dt, 'swap_peak': max(col('swap_used')) if col('swap_used') else None,
           'oom': (max(oom) - min(oom)) if oom else None}
    mem['limited'] = bool((mem['psi_max'] or 0) >= MEM_LIMITED_PSI or mem['swap_in_mb'] >= MEM_LIMITED_SWAPIN_MB
                          or (mem['oom'] or 0) > 0)
    out['mem'] = mem
    zt = [[r.get(f'zc_t{i}') for r in rows if r.get(f'zc_t{i}') is not None] for i in range(4)]
    if any(zt) or col('zc_rpm'):
        al = col('zc_alarm')
        out['zc'] = {'t_max': [max(x) if x else None for x in zt], 't_avg': [sum(x) / len(x) if x else None for x in zt],
                     'rpm_max': max(col('zc_rpm')) if col('zc_rpm') else None,
                     'duty_avg': sum(col('zc_duty')) / len(col('zc_duty')) if col('zc_duty') else None,
                     'alarm_s': {nm: sum(1 for a in al if a >> b & 1) * dt
                                 for b, nm in enumerate(('STALL', 'NO_RPM_SIGNAL', 'NO_PROBE', 'HOT', 'DISCONNECTED'))}}
    first = next((r for r in rows if r.get('pl1_mmio') is not None), None)
    last = next((r for r in reversed(rows) if r.get('pl1_mmio') is not None), None)
    def pl(r):
        return None if not r else {'mmio': {'pl1': r['pl1_mmio'], 'pl2': r['pl2_mmio']},
                                   'msr': {'pl1': r['pl1_msr'], 'pl2': r['pl2_msr']}}
    out['pl_start'], out['pl_end'] = pl(first), pl(last)
    out['pl_changed'] = bool(first and last and pl(first) != pl(last))
    # derived (§6 fixed rules)
    tail = [r['tc'] for r in rows[int(n * 0.7):] if r.get('tc') is not None]
    steady = _med(tail)
    start = tc[0] if tc else None
    out['steady_tc'] = steady
    sw = out['sustained_w']
    out['rise_per_w'] = (steady - start) / sw if steady is not None and start is not None and sw else None
    if steady is not None and start is not None and steady > start:
        target = start + 0.632 * (steady - start)
        hit = next((r['t'] for r in rows if r.get('tc') is not None and r['tc'] >= target), None)
        out['tau_s'] = (hit - rows[0]['t']) if hit is not None else None
    else:
        out['tau_s'] = None
    return out


def summary_line(sm):
    """one line for the Sessions 'Now' panel and History detail"""
    if not sm or not sm.get('n'):
        return 'no samples'
    def f(v, fmt):
        return 'n/a' if v is None else fmt.format(v)
    lp = sm.get('limits_s') or {}
    th = ', '.join(f'{k} {v:.0f} s' for k, v in sorted(lp.items(), key=lambda x: -x[1]) if v) or 'none'
    return (f"{sm['n']} samples · avg {f(sm.get('avg_w'), '{:.1f}')} W · max {f(sm.get('max_w'), '{:.1f}')} W · "
            f"max CPU {f(sm.get('max_tc'), '{:.0f}')} °C · throttle: {th}")
