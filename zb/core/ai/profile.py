"""Profile synthesis and recommendation (Amendment B §13). User side, pure; reads the helper's brain status.

Only numbers within the proven ledger are offered as applicable; anything the model allows beyond it is shown
as potential. Every candidate passes zb_brain.profile_ok (never below the script) and a 1800 s full-demand
simulation through the thermal model (T <= T_static)."""
import math, os, sys

_here = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
if _here not in sys.path:
    sys.path.insert(0, _here)
import zb_brain as B                                    # noqa: E402  (pure, math only)

TAUS = (8, 16, 28, 56, 112, 224, 448)
REF = {'sustained_multi': ('steady', 900), 'sustained_few': ('steady', 900), 'bursty': ('bursts', None)}


def half(x):
    return math.floor(x * 2) / 2


def model_from(status):
    m = B.CpuModel()
    th = status.get('model') or {}
    for i, n in enumerate(B.P_NAMES):
        if n in th:
            m.rls.th[i] = th[n][0]
    return m


def simulate(m, pl1, pl2, tau, secs, kappa=0.0, rho1=0.0, rho2=0.0, s=0.0, demand=lambda t: 1e9, start_w=8.0):
    """full demand from idle through the hardware limiter and the model; returns (max_T, work, energy)"""
    E = {t: start_w for t in B.TAUS_F}
    avg = start_w
    tmax, work, energy = 0.0, 0.0, 0.0
    for t in range(int(secs)):
        p, avg = B.limiter_power(demand(t), pl1, pl2, tau, avg, 1.0)
        for k in B.TAUS_F:
            a = math.exp(-1.0 / k)
            E[k] = a * E[k] + (1 - a) * p
        T = m.forecast(0, p, E, kappa, rho1, rho2, s)
        tmax = max(tmax, T)
        work += max(0.0, p - 7) ** 0.35
        energy += p
    return tmax, work, energy


def bursty_demand(t):
    return 1e9 if t % 135 < 45 else 8.0


def synthesize(status, floor, cls, max_pl1=95.0, max_pl2=100.0, fans=('auto', 'auto')):
    """best applicable profile for a class, or None (= the script is best). Returns dict with 'main', 'gain_pct',
    'potential_w' (model allows beyond the ledger), 'why' (limiting estimate)."""
    if not status or not status.get('model'):
        return None
    m = model_from(status)
    led = status.get('led') or {}
    est = status.get('est') or {}
    t_static = status.get('t_static') or 94.0
    kappa = 0.0 if cls == 'sustained_multi' else 0.5
    rho1 = 1.0 if fans[0] == 'full' else 0.6
    rho2 = 1.0 if fans[1] == 'full' else 0.5
    P1s, P2s, Ts = floor
    sus_led, burst_led = led.get('sus', P1s), led.get('burst', P2s)
    ceil = [x for x in (est.get('ec'), est.get('vrhot'), est.get('charger')) if x is not None]
    rt = m.r_tot(kappa, rho1, rho2, 0.0)
    w1_model = (t_static - m.th('T0')) / rt if rt > 0 else P1s
    knee = (status.get('knee') or {}).get(cls)
    W1 = min([w1_model, max_pl1, sus_led] + ceil + ([knee] if knee else []))
    W2 = min([max_pl2, burst_led] + ceil)
    potential = half(min([w1_model, max_pl1] + ceil)) if w1_model > sus_led + 2 else None
    secs = REF[cls][1] or 1800
    dem = bursty_demand if cls == 'bursty' else (lambda t: 1e9)
    base_T, base_work, _ = simulate(m, P1s, P2s, Ts, secs, kappa, rho1, rho2, demand=dem)
    cands = []
    if W1 >= P2s:
        for tau in TAUS:
            p1 = half(min(W1, W2 - 5))
            cands.append({'pl1': p1, 'pl2': half(W2), 'tau': tau})
    p1 = P1s
    while p1 <= min(W1, P2s - 0.5) + 1e-9:
        for p2 in (P2s, half((P2s + W2) / 2), half(W2)):
            if p2 >= P2s:
                cands.append({'pl1': p1, 'pl2': p2, 'tau': 448})
        p1 += 2.5
    best = None
    for c in cands:
        if B.profile_ok(c, floor, sus_led + 1e-6, burst_led + 1e-6, max_pl1, max_pl2) is not None:
            continue
        tmax, work, _ = simulate(m, c['pl1'], c['pl2'], c['tau'], 1800 if cls != 'bursty' else secs, kappa, rho1, rho2, demand=dem)
        if tmax > t_static:
            continue
        _, w_ref, _ = simulate(m, c['pl1'], c['pl2'], c['tau'], secs, kappa, rho1, rho2, demand=dem)
        if best is None or w_ref > best[1]:
            best = (c, w_ref)
    if best is None:
        return {'main': None, 'gain_pct': 0.0, 'potential_w': potential, 'why': 'nothing proven beats the script'}
    gain = 100.0 * (best[1] / base_work - 1) if base_work > 0 else 0.0
    if gain < 1.0:
        return {'main': None, 'gain_pct': gain, 'potential_w': potential, 'why': 'gain below 1 %'}
    return {'main': best[0], 'gain_pct': gain, 'potential_w': potential, 'fan1': fans[0], 'fan2': fans[1],
            'why': 'proven ledger' if W1 >= sus_led - 0.5 else 'model'}


def label(main):
    if not main:
        return 'your script'
    return f"{main['pl2']:g} / {main['pl1']:g} W" + ('' if main['tau'] == 448 else f" (burst τ {main['tau']} s)")
