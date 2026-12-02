"""Mod Lab protocol "ZB-Lab v1", sweep, and the cooldown gate (base spec §6, Amendment A §7). Pure state machines,
driven once per sampler tick; the window supplies actions (start load, apply preset, record...). No GTK."""
import time

LAB_STEPS = ['precheck', 'cooldown', 'idle', 'load', 'recovery', 'cinebench', 'report']
STEP_LABEL = {'precheck': 'Pre-check', 'cooldown': 'Cooldown', 'idle': 'Idle baseline', 'load': 'Load', 'recovery': 'Recovery',
              'cinebench': 'Cinebench 10 min', 'report': 'Report'}


class Cooldown:
    """wait until CPU <= target and its change <= 1 °C over 30 s; give up after timeout (flagged)"""
    def __init__(self, target_c, timeout_s=600, clock=time.monotonic):
        self.target, self.timeout, self.clock = target_c, timeout_s, clock
        self.t0 = clock()
        self.hist = []

    def feed(self, tc):
        now = self.clock()
        if tc is not None:
            self.hist.append((now, tc))
        self.hist = [x for x in self.hist if now - x[0] <= 30]
        if now - self.t0 >= self.timeout:
            return 'timeout'
        if tc is None or len(self.hist) < 2 or now - self.hist[0][0] < 29:
            return 'wait'
        vals = [v for _, v in self.hist]
        if tc <= self.target and max(vals) - min(vals) <= 1:
            return 'done'
        return 'wait'

    def text(self, tc):
        return f"waiting for {self.target:.0f} °C (now {tc if tc is not None else '–'} °C, {int(self.clock() - self.t0)} s)"


class Lab:
    """actions: precheck() -> None|reason; start_load(secs); stop_load(); start_cinebench(); bench_running();
    mark(text); record(start|stop)"""
    def __init__(self, cfg, actions, clock=time.monotonic):
        self.cfg = dict({'cool_c': 50, 'idle_s': 60, 'load_min': 10, 'recovery_s': 180, 'cinebench': False,
                         'cool_timeout_s': 600}, **cfg)
        self.a = actions
        self.clock = clock
        self.steps = [s for s in LAB_STEPS if s != 'cinebench' or self.cfg['cinebench']]
        self.i = -1
        self.state = {s: 'pending' for s in self.steps}
        self.flags = []
        self.t_step = None
        self.done = False
        self.result = None
        self.cool = None
        self.marks = {}

    def start(self):
        self.next()

    def next(self):
        if 0 <= self.i < len(self.steps):
            self.state[self.steps[self.i]] = 'done'
        self.i += 1
        if self.i >= len(self.steps):
            self.done = True
            self.result = 'ok'
            return
        st = self.steps[self.i]
        self.state[st] = 'running'
        self.t_step = self.clock()
        self.marks[st] = self.t_step
        self.a['mark'](f'Lab: {STEP_LABEL[st]}')
        if st == 'precheck':
            why = self.a['precheck']()
            if why:
                self.fail(why)
                return
            self.a['record']('start')
            self.next()
        elif st == 'cooldown':
            self.cool = Cooldown(self.cfg['cool_c'], self.cfg['cool_timeout_s'], self.clock)
        elif st == 'load':
            self.a['start_load'](int(self.cfg['load_min'] * 60))
        elif st == 'cinebench':
            self.a['start_cinebench']()
        elif st == 'report':
            self.a['record']('stop')
            self.next()

    def tick(self, s):
        if self.done or self.i < 0:
            return
        st = self.steps[self.i]
        el = self.clock() - self.t_step
        if st == 'cooldown':
            r = self.cool.feed((s or {}).get('tc'))
            if r == 'timeout':
                self.flags.append('cooldown timed out')
                self.next()
            elif r == 'done':
                self.next()
        elif st == 'idle' and el >= self.cfg['idle_s']:
            self.next()
        elif st == 'load' and el >= self.cfg['load_min'] * 60 + 2:
            self.a['stop_load']()
            self.next()
        elif st == 'recovery' and el >= self.cfg['recovery_s']:
            self.next()
        elif st == 'cinebench' and el > 5 and not self.a['bench_running']():
            self.next()

    def cancel(self, why='cancelled'):
        if self.done:
            return
        st = self.steps[self.i] if 0 <= self.i < len(self.steps) else None
        if st == 'load':
            self.a['stop_load']()
        self.fail(why)

    def fail(self, why):
        if 0 <= self.i < len(self.steps):
            self.state[self.steps[self.i]] = 'failed'
        self.done = True
        self.result = why
        try:
            self.a['record']('stop')
        except Exception:
            pass

    def progress(self):
        if self.done or self.i < 0:
            return None
        st = self.steps[self.i]
        tot = {'idle': self.cfg['idle_s'], 'load': self.cfg['load_min'] * 60, 'recovery': self.cfg['recovery_s']}.get(st)
        el = self.clock() - self.t_step
        return st, el, tot


class Sweep:
    """for each preset (or PL1 step): apply by name/values, cooldown, stress, record; restore on any abort"""
    def __init__(self, items, step_min, actions, cool_c=50, clock=time.monotonic, cool_timeout_s=600):
        self.items = list(items)
        self.step_s = step_min * 60
        self.a = actions                    # apply(item, cb(ok, err)); start_load(secs); stop_load(); restore(); record(item, start|stop)
        self.cool_c = cool_c
        self.cool_timeout = cool_timeout_s
        self.clock = clock
        self.i = -1
        self.phase = None
        self.t = None
        self.done = False
        self.result = None
        self.rows = []
        self.cool = None

    def start(self):
        self.advance()

    def advance(self):
        self.i += 1
        if self.i >= len(self.items):
            self.finish('ok')
            return
        self.phase = 'apply'

        def applied(ok, err=None):
            if not ok:
                self.abort(f'{self.items[self.i]}: {err}')
                return
            self.phase = 'cool'
            self.cool = Cooldown(self.cool_c, self.cool_timeout, self.clock)
        self.a['apply'](self.items[self.i], applied)

    def tick(self, s, ac=True, helper_ok=True):
        if self.done:
            return
        if ac is False:
            self.abort('charger unplugged')
            return
        if not helper_ok:
            self.abort('helper stopped')
            return
        if self.phase == 'cool':
            r = self.cool.feed((s or {}).get('tc'))
            if r in ('done', 'timeout'):
                self.phase = 'load'
                self.t = self.clock()
                self.a['record'](self.items[self.i], 'start')
                self.a['start_load'](self.step_s)
                self.cool_flag = r == 'timeout'
        elif self.phase == 'load' and self.clock() - self.t >= self.step_s + 2:
            self.a['stop_load']()
            self.rows.append(self.a['record'](self.items[self.i], 'stop'))
            self.advance()

    def abort(self, why):
        if self.phase == 'load':
            self.a['stop_load']()
        self.finish(why)

    def finish(self, why):
        self.done = True
        self.result = why
        self.a['restore']()


def best_sweep_row(rows):
    """highest score with THERMAL < 2 % of time, EC-PROCHOT 0 % and no battery assist"""
    ok = [r for r in rows if r and r.get('score') is not None and (r.get('thermal_pct') or 0) < 2
          and not (r.get('prochot_pct') or 0) and not (r.get('assist_s') or 0)]
    return max(ok, key=lambda r: r['score']) if ok else None
