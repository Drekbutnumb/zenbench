"""Controllers, scenes, rules, fan policy, undo. Pure logic: the GUI supplies an `Actuator` that talks to the
helper / ZenCool. Nothing here sends anything that is not in the whitelist below.
"""
import math, time, copy, uuid

PRESETS = ['90_75', '80_75', '90_65', '90_55', '90_45', '75_75', '65_65', '55_55', '45_45', '35_35', '90_75_t56', '90_75_t28']
TAUS = (1, 2, 4, 8, 16, 28, 56, 112, 224, 448)
BOUNDS = {'pl1_min': 5.0, 'pl1_max': 95.0, 'pl2_max': 115.0}
ZC_MODES = ('AUTO', 'QUIET', 'MAX', 'FIX', 'SW')
APPLY_ORDER = ['power', 'tcc', 'epp', 'hold', 'fan1', 'fan2', 'charge', 'zc_curve', 'zc_sw_curve', 'zc_mode', 'zc_watts']
EPPS = ('performance', 'balance_performance', 'balance_power', 'power', 'default')
LABELS = {'power': 'Power limits', 'tcc': 'Throttle point', 'epp': 'Energy preference', 'hold': 'Hold',
          'fan1': 'Fan 1', 'fan2': 'Fan 2', 'charge': 'Charge limit', 'zc_mode': 'ZenCool mode', 'zc_fix': 'ZenCool fixed %',
          'zc_curve': 'ZenCool curve', 'zc_sw_curve': 'ZenCool software curve', 'zc_watts': 'Send watts to ZenCool'}


def _num(v):
    return not isinstance(v, bool) and isinstance(v, (int, float)) and math.isfinite(v)


def validate(key, value, bounds=None):
    """None if the value is allowed, else the reason (mirrors the helper; the helper still decides)"""
    b = bounds or BOUNDS
    if key == 'power':
        if value == 'script' or value in PRESETS:
            return None
        if isinstance(value, dict):
            p1, p2, t = value.get('pl1'), value.get('pl2'), value.get('tau')
            if not (_num(p1) and _num(p2)):
                return 'PL1 and PL2 must be numbers'
            if type(t) is not int or t not in TAUS:
                return 'tau not allowed'
            if p1 * 2 != int(p1 * 2) or p2 * 2 != int(p2 * 2):
                return '0.5 W steps only'
            if not b['pl1_min'] <= p1 <= b['pl1_max'] or not p1 <= p2 <= b['pl2_max']:
                return f"outside {b['pl1_min']:g}-{b['pl1_max']:g} / PL1-{b['pl2_max']:g} W"
            return None
        return 'unknown power value'
    if key == 'tcc':
        return None if value == 'default' or (type(value) is int and 0 <= value <= 15) else 'throttle offset must be 0-15'
    if key == 'epp':
        return None if value in EPPS else 'unknown energy preference'
    if key in ('hold', 'zc_watts'):
        return None if isinstance(value, bool) else 'must be on or off'
    if key in ('fan1', 'fan2'):
        return None if value in ('auto', 'full', 'policy') else 'must be auto, full or policy'
    if key == 'charge':
        return None if value in (60, 80, 100) and type(value) is int else 'charge limit must be 60, 80 or 100'
    if key == 'zc_mode':
        return None if value in ZC_MODES else 'unknown ZenCool mode'
    if key == 'zc_fix':
        return None if type(value) is int and 0 <= value <= 100 else 'fixed % must be 0-100'
    if key == 'zc_curve':
        if isinstance(value, (list, tuple)) and len(value) == 2 and all(type(x) is int for x in value):
            a, c = value
            return None if 21 <= a <= 61 and a + 4 <= c <= 65 else 'curve start 21-61, full start+4-65'
        return 'curve must be [start, full]'
    if key == 'zc_sw_curve':
        return None if isinstance(value, str) and 0 < len(value) <= 40 else 'unknown curve'
    return 'unknown control'


def clean_set(st, bounds=None):
    """drop invalid keys; returns (clean, dropped [(key, reason)])"""
    out, dropped = {}, []
    if not isinstance(st, dict):
        return out, [('set', 'not an object')]
    for k, v in st.items():
        err = validate(k, v, bounds)
        if err:
            dropped.append((k, err))
        else:
            out[k] = v
    return out, dropped


def describe(st):
    """short scene summary, e.g. 'F1 full · ZC MAX · 90/75'"""
    parts = []
    p = st.get('power')
    if p == 'script':
        parts.append('script limits')
    elif isinstance(p, str):
        parts.append(p.replace('_t', ' τ').replace('_', '/'))
    elif isinstance(p, dict):
        parts.append(f"{p['pl2']:g}/{p['pl1']:g}" + ('' if p['tau'] == 448 else f" τ{p['tau']}"))
    if 'tcc' in st:
        parts.append('throttle default' if st['tcc'] == 'default' else f"throttle −{st['tcc']}")
    for k, n in (('fan1', 'F1'), ('fan2', 'F2')):
        if k in st:
            parts.append(f'{n} {st[k]}')
    if 'zc_mode' in st:
        parts.append(f"ZC {st['zc_mode']}" + (f" {st.get('zc_fix')}%" if st['zc_mode'] == 'FIX' and 'zc_fix' in st else ''))
    if 'zc_curve' in st:
        parts.append(f"curve {st['zc_curve'][0]}–{st['zc_curve'][1]}°")
    if 'charge' in st:
        parts.append(f"charge {st['charge']}%")
    if 'epp' in st:
        parts.append(f"EPP {st['epp']}")
    return ' · '.join(parts) or 'changes nothing'


DEFAULT_SCENES = [
    {'id': 'max_cooling', 'name': 'Max cooling', 'quick': True,
     'set': {'fan1': 'full', 'fan2': 'auto', 'zc_mode': 'MAX', 'power': '90_75'}},
    {'id': 'quiet_dev', 'name': 'Quiet dev', 'quick': True,
     'set': {'fan1': 'auto', 'fan2': 'auto', 'zc_mode': 'QUIET', 'power': 'script'}},
    {'id': 'benchmark', 'name': 'Benchmark', 'quick': True,
     'set': {'fan1': 'full', 'fan2': 'auto', 'zc_mode': 'AUTO', 'zc_watts': True}},
    {'id': 'stock', 'name': 'Stock', 'quick': True,
     'set': {'fan1': 'auto', 'fan2': 'auto', 'zc_mode': 'AUTO', 'power': 'script'}},
]
DEFAULT_RULES = [
    {'id': 'vrm_hot', 'name': 'VRM hot → ZenCool MAX', 'enabled': False, 'when': [{'metric': 'zc_t_max', 'op': '>=', 'value': 55}],
     'for_s': 5, 'set': {'zc_mode': 'MAX'}, 'release_s': 60, 'restore': True, 'min_on_s': 30, 'notify': False},
    {'id': 'heavy_fan1', 'name': 'Heavy load → Fan 1 full', 'enabled': False, 'when': [{'metric': 'pkg_w', 'op': '>=', 'value': 45}],
     'for_s': 10, 'set': {'fan1': 'full'}, 'release_s': 60, 'restore': True, 'min_on_s': 30, 'notify': False},
]
DEFAULT_POLICY = {
    'fan1': {'on': [{'metric': 'cpu_temp', 'op': '>=', 'value': 80}, {'metric': 'pkg_w', 'op': '>=', 'value': 45}], 'on_for_s': 5,
             'off': [{'metric': 'cpu_temp', 'op': '<=', 'value': 70}, {'metric': 'pkg_w', 'op': '<=', 'value': 30}], 'off_for_s': 30,
             'min_on_s': 30, 'min_off_s': 10},
    'fan2': {'on': [{'metric': 'cpu_temp', 'op': '>=', 'value': 92}], 'on_for_s': 5,
             'off': [{'metric': 'cpu_temp', 'op': '<=', 'value': 80}], 'off_for_s': 30, 'min_on_s': 30, 'min_off_s': 10},
}
OPS = {'>=': lambda a, b: a >= b, '<=': lambda a, b: a <= b, '==': lambda a, b: a == b, '!=': lambda a, b: a != b,
       '>': lambda a, b: a > b, '<': lambda a, b: a < b}
FULL_ONLY = {'p_eff', 'zc_t_max', 'zc_rpm'}          # metrics that need the full sample level


def new_id():
    return uuid.uuid4().hex[:8]


class Controllers:
    """apply / snapshot / restore / undo over an actuator.

    actuator(key, value, done) must call done(ok, error) exactly once; current(key) returns the live value."""

    def __init__(self, actuator, current, on_event=None, clock=time.monotonic):
        self.actuator = actuator
        self.current = current
        self.on_event = on_event or (lambda *a, **k: None)
        self.clock = clock
        self.undo = []                   # [{controller, before, after, source}], last 20
        self.stack = []                  # temporary-scene snapshots: {'id', 'keys': {k: before}}
        self.owner = {}                  # key -> 'ai' | rule id   (keys a higher authority holds)

    def apply(self, st, source='user', name='', done=None, skip=None):
        st, dropped = clean_set(st)
        if 'zc_fix' in st and 'zc_mode' not in st:
            st['zc_mode'] = 'FIX'
        keys = [k for k in APPLY_ORDER if k in st]
        skip = set(skip or ())
        results = {k: ('dropped', err) for k, err in dropped}
        todo = []
        for k in keys:
            if k in skip or self.owner.get(k) == 'ai' and source != 'ai':
                results[k] = ('skipped', 'owned by AI' if self.owner.get(k) == 'ai' else 'skipped')
            else:
                todo.append(k)

        def step(i):
            if i >= len(todo):
                ok = [k for k, r in results.items() if r[0] == 'ok']
                bad = [(k, r[1]) for k, r in results.items() if r[0] not in ('ok',)]
                if name:
                    txt = f"{name}: {len(ok)} applied" + ('' if not bad else ', ' + ', '.join(f'{LABELS.get(k, k)} {e}' for k, e in bad))
                    self.on_event('scene_applied', 0 if not bad else 1, txt, {'results': {k: list(v) for k, v in results.items()}})
                if done:
                    done(results)
                return
            k = todo[i]
            v = st[k]
            if k == 'zc_mode' and v == 'FIX':
                fx = st.get('zc_fix', self.current('zc_fix'))
                v = ('FIX', fx if type(fx) is int and 0 <= fx <= 100 else 50)
            before = self.current(k)

            def fin(ok, err=None):
                results[k] = ('ok', None) if ok else ('failed', err or 'failed')
                if ok and source == 'user' and before != st[k]:
                    self.push_undo(k, before, st[k], source)
                self.on_event('control_changed', 0 if ok else 1, f"{LABELS.get(k, k)}: {fmt(before)} → {fmt(st[k])}"
                              + ('' if ok else f' (refused: {err})'),
                              {'controller': k, 'from': before, 'to': st[k], 'source': source, 'ok': ok, 'error': err})
                step(i + 1)
            self.actuator(k, v, fin)
        step(0)
        return results

    def push_undo(self, k, before, after, source):
        if before is None:
            return
        self.undo.append({'controller': k, 'before': before, 'after': after, 'source': source})
        del self.undo[:-20]

    def undo_last(self, done=None):
        if not self.undo:
            return False
        u = self.undo.pop()
        self.apply({u['controller']: u['before']}, source='undo', done=done)
        return True

    # temporary scenes (benchmark/session/rule with restore)
    def push_temp(self, tid, st, source, name='', done=None):
        st, _ = clean_set(st)
        snap = {k: self.current(k) for k in st if k in APPLY_ORDER or k == 'zc_fix'}
        self.stack.append({'id': tid, 'keys': snap})
        return self.apply(st, source=source, name=name, done=done)

    def manual_change(self, key):
        """a hand change wins: forget that key in every snapshot and rule claim"""
        for s in self.stack:
            s['keys'].pop(key, None)
        for k, o in list(self.owner.items()):
            if k == key and o != 'ai':
                self.owner.pop(k)

    def pop_temp(self, tid, done=None):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i]['id'] == tid:
                s = self.stack.pop(i)
                keys = {k: v for k, v in s['keys'].items() if v is not None}
                if keys:
                    self.apply(keys, source='restore', done=done)
                    self.on_event('scene_restored', 0, 'Previous state restored', {'keys': list(keys)})
                elif done:
                    done({})
                return True
        return False


def fmt(v):
    if isinstance(v, dict):
        return describe({'power': v})
    if isinstance(v, tuple):
        return ' '.join(str(x) for x in v)
    return str(v)


# ---------------- metrics shared by rules and fan policy
def metric(name, s, ctx=None):
    from zb.core.alerts import metric as am
    ctx = ctx or {}
    s = s or {}
    zc = s.get('zc') or {}
    if name == 'pkg_w':
        return s.get('w')
    if name == 'zc_t_max':
        t = [x for x in (zc.get('t') or []) if x is not None] if zc.get('connected') else []
        return max(t) if t else None
    if name.startswith('zc_t') and name[4:].isdigit():
        t = zc.get('t') or []
        i = int(name[4:])
        return t[i] if zc.get('connected') and i < len(t) else None
    if name in ('zc_rpm', 'zc_duty'):
        return zc.get(name[3:]) if zc.get('connected') else None
    if name == 'zc_alarm':
        return zc.get('alarm') if zc.get('connected') else None
    if name == 'ac':
        return ctx.get('ac')
    if name == 'bat_pct':
        return s.get('bpct')
    if name == 'mem_avail_gb':
        return (s.get('mem') or {}).get('avail')
    if name == 'fan2_rpm':
        return s.get('f2rpm')
    if name == 'bench_running':
        return int(bool(ctx.get('bench')))
    if name == 'session_recording':
        return int(bool(ctx.get('session')))
    if name == 'tcc_offset':
        return ctx.get('tcc_offset')
    return am(name, s, ctx)


def cond_true(conds, s, ctx, any_=False):
    """None if any metric is unknown (rule not evaluated)"""
    vals = []
    for c in conds:
        v = metric(c['metric'], s, ctx)
        if v is None:
            return None
        vals.append(OPS.get(c['op'], OPS['>='])(v, c['value']))
    if not vals:
        return None
    return any(vals) if any_ else all(vals)


class Rules:
    def __init__(self, ctrl, rules, clock=time.monotonic, notify=None):
        self.ctrl = ctrl
        self.rules = rules
        self.clock = clock
        self.notify = notify or (lambda r, on: None)
        self.st = {}

    def needs_full(self):
        return any(r.get('enabled') and any(c['metric'] in FULL_ONLY for c in r['when']) for r in self.rules)

    def feed(self, s, ctx):
        now = self.clock()
        held = {}                                    # key -> rule id (higher priority = earlier in the list)
        for r in self.rules:
            S = self.st.setdefault(r['id'], {'on': False, 'true_since': None, 'false_since': None, 'on_t': None})
            if not r.get('enabled'):
                if S['on']:
                    self.release(r, S)
                continue
            v = cond_true(r['when'], s, ctx)
            if v is None:
                continue                              # unknown metric: not evaluated
            if v:
                S['false_since'] = None
                S['true_since'] = S['true_since'] or now
                if not S['on'] and now - S['true_since'] >= r.get('for_s', 0):
                    self.fire(r, S, held, now)
            else:
                S['true_since'] = None
                if S['on']:
                    S['false_since'] = S['false_since'] or now
                    if now - S['false_since'] >= r.get('release_s', 0) and now - S['on_t'] >= r.get('min_on_s', 30):
                        self.release(r, S)
            if S['on']:
                for k in (r.get('set') or {}):
                    held.setdefault(k, r['id'])

    def fire(self, r, S, held, now):
        st = dict(r.get('set') or {})
        for k in list(st):
            if k in held or self.ctrl.owner.get(k) == 'ai':
                st.pop(k)                             # a higher rule (or the AI) holds this key
        S['on'], S['on_t'] = True, now
        for k in st:
            self.ctrl.owner[k] = r['id']
        if r.get('restore', True):
            self.ctrl.push_temp('rule:' + r['id'], st, source='rule', name=r['name'])
        else:
            self.ctrl.apply(st, source='rule', name=r['name'])
        self.ctrl.on_event('rule_on', 0, f"Rule on: {r['name']}", {'rule': r['id']})
        if r.get('notify'):
            self.notify(r, True)

    def release(self, r, S):
        S['on'] = False
        S['true_since'] = S['false_since'] = None
        for k, o in list(self.ctrl.owner.items()):
            if o == r['id']:
                self.ctrl.owner.pop(k)
        if r.get('restore', True):
            self.ctrl.pop_temp('rule:' + r['id'])
        self.ctrl.on_event('rule_off', 0, f"Rule off: {r['name']}", {'rule': r['id']})
        if r.get('notify'):
            self.notify(r, False)

    def state_text(self, rid):
        S = self.st.get(rid)
        if not S or not S['on']:
            return 'idle'
        return 'active since ' + time.strftime('%H:%M:%S', time.localtime(time.time() - (self.clock() - S['on_t'])))


class FanPolicy:
    """auto <-> full per fan from conditions; sends only on change"""
    def __init__(self, policies, send, clock=time.monotonic):
        self.p = policies
        self.send = send                              # send(fan, 'full'|'auto')
        self.clock = clock
        self.active = {'fan1': False, 'fan2': False}  # fan handed to the policy
        self.state = {'fan1': None, 'fan2': None}     # 'full' | 'auto' as last sent by the policy
        self.since = {}
        self.changed_t = {'fan1': -1e9, 'fan2': -1e9}
        self.suspended = False
        self.sent = 0

    def set_active(self, fan, on):
        self.active[fan] = on
        if not on:
            self.state[fan] = None

    def feed(self, s, ctx=None):
        if self.suspended:
            return
        now = self.clock()
        for fan in ('fan1', 'fan2'):
            if not self.active[fan]:
                continue
            P = self.p[fan]
            cur = self.state[fan] or 'auto'
            if cur == 'auto':
                v = cond_true(P['on'], s, ctx, any_=True)
                key = fan + ':on'
                if v:
                    self.since.setdefault(key, now)
                    if now - self.since[key] >= P.get('on_for_s', 5) and now - self.changed_t[fan] >= P.get('min_off_s', 10):
                        self._set(fan, 'full', now)
                else:
                    self.since.pop(key, None)
            else:
                v = cond_true(P['off'], s, ctx, any_=False)
                key = fan + ':off'
                if v:
                    self.since.setdefault(key, now)
                    if now - self.since[key] >= P.get('off_for_s', 30) and now - self.changed_t[fan] >= P.get('min_on_s', 30):
                        self._set(fan, 'auto', now)
                else:
                    self.since.pop(key, None)
            if self.state[fan] is None:
                self.state[fan] = 'auto'

    def _set(self, fan, mode, now):
        self.state[fan] = mode
        self.changed_t[fan] = now
        self.since.clear()
        self.sent += 1
        self.send(fan, mode)
