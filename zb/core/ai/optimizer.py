"""Evidence statistics (Amendment B §13.6, §13.7): blocked fan-setup rounds and A B B A validation. Pure."""
import math

SETUPS = (('auto', 'auto'), ('full', 'auto'), ('auto', 'full'), ('full', 'full'))


def block_normalise(blocks):
    """blocks: [{setup: (work, temp)}] -> per setup lists of (ln work - block mean, temp - block mean)
    removes slow drifts (warming room, battery) that would otherwise favour whatever ran last"""
    out = {}
    for b in blocks:
        if len(b) < 2:
            continue
        lw = {k: math.log(v[0]) for k, v in b.items() if v[0] and v[0] > 0}
        tm = {k: v[1] for k, v in b.items() if v[1] is not None}
        mw = sum(lw.values()) / len(lw) if lw else 0
        mt = sum(tm.values()) / len(tm) if tm else 0
        for k in b:
            out.setdefault(k, []).append((lw.get(k, mw) - mw, tm.get(k, mt) - mt))
    return out


def _mean_var(x):
    n = len(x)
    if n == 0:
        return 0.0, 0.0
    m = sum(x) / n
    v = sum((a - m) ** 2 for a in x) / (n - 1) if n > 1 else 0.0
    return m, v


def fan_verdicts(blocks, throttle=None, z=2.33, floor=0.003):
    """{setup: ('helps'|'hurts'|'no effect'|'not sure', d_work_pct, d_temp)} relative to auto/auto"""
    norm = block_normalise(blocks)
    base = norm.get(SETUPS[0]) or []
    out = {}
    for k, v in norm.items():
        if k == SETUPS[0]:
            continue
        n = min(len(v), len(base))
        if n < 2:
            out[k] = ('not sure', None, None)
            continue
        dw = [v[i][0] - base[i][0] for i in range(n)]
        dt = [v[i][1] - base[i][1] for i in range(n)]
        mw, vw = _mean_var(dw)
        mt, _ = _mean_var(dt)
        se = math.sqrt(max(vw, floor ** 2) / n)
        zw = mw / se
        if (throttle or {}).get(k) or zw < -z or mt >= 1.0:
            out[k] = ('hurts', 100 * (math.exp(mw) - 1), mt)
        elif zw >= -z and (zw > z or mt <= -1.0):
            out[k] = ('helps', 100 * (math.exp(mw) - 1), mt)
        elif abs(zw) <= z and abs(mt) < 1.0:
            out[k] = ('no effect', 100 * (math.exp(mw) - 1), mt)
        else:
            out[k] = ('not sure', 100 * (math.exp(mw) - 1), mt)
    return out


def abba(scores_a, scores_b, noise_ln):
    """d = mean ln B - mean ln A; verdict better / equivalent / worse"""
    if len(scores_a) < 2 or len(scores_b) < 2 or any(s <= 0 for s in scores_a + scores_b):
        return 'not enough runs', None
    d = sum(math.log(s) for s in scores_b) / len(scores_b) - sum(math.log(s) for s in scores_a) / len(scores_a)
    if d > noise_ln:
        return 'better', d
    if abs(d) <= noise_ln:
        return 'equivalent', d
    return 'worse', d
