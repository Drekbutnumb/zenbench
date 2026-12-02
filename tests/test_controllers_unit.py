"""controllers / scenes / rules / fan policy / undo / fuzz with a fake actuator and virtual clock (no GTK)"""
import os, sys, random, json
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from zb.core.controllers import Controllers, Rules, FanPolicy, DEFAULT_SCENES, DEFAULT_POLICY, validate, describe, PRESETS
F = []
def check(c, m):
    print(('PASS ' if c else 'FAIL ') + m, flush=True)
    c or F.append(m)
T = [0.0]
clock = lambda: T[0]
state = {'power': 'script', 'fan1': 'auto', 'fan2': 'auto', 'zc_mode': 'AUTO', 'charge': 100, 'hold': True, 'tcc': 'default',
         'zc_watts': True, 'zc_curve': [45, 60], 'epp': 'default'}
calls = []
refuse = set()
def act(k, v, done):
    calls.append((k, v))
    if k in refuse:
        return done(False, 'charger offline')
    state[k] = v[0] if isinstance(v, tuple) else v
    if isinstance(v, tuple):
        state['zc_fix'] = v[1]
    done(True)
events = []
C = Controllers(act, lambda k: state.get(k), on_event=lambda *a: events.append(a), clock=clock)
mc = DEFAULT_SCENES[0]
C.apply(mc['set'], name=mc['name'])
check(calls == [('power', '90_75'), ('fan1', 'full'), ('fan2', 'auto'), ('zc_mode', 'MAX')], f'Max cooling sends exactly, in order: {calls}')
check(describe(mc['set']) == '90/75 · F1 full · F2 auto · ZC MAX', describe(mc['set']))
calls.clear(); refuse.add('power')
res = C.apply(DEFAULT_SCENES[1]['set'], name='Quiet dev')
check(res['power'][0] == 'failed' and res['zc_mode'][0] == 'ok' and 'power' in events[-1][2].lower() or 'Power limits' in events[-1][2],
      f'partial failure: rest applied, summary "{events[-1][2]}"')
refuse.clear()
# temporary scene restore + manual wins
state.update(power='script', fan1='auto', zc_mode='AUTO')
C.push_temp('bench', {'fan1': 'full', 'zc_mode': 'MAX', 'power': '90_75'}, source='bench')
state['fan1'] = 'auto'; C.manual_change('fan1')            # user changed fan 1 by hand during the run
calls.clear()
C.pop_temp('bench')
check(('fan1', 'auto') not in calls and ('zc_mode', 'AUTO') in calls and ('power', 'script') in calls, f'restore skips the hand-changed key: {calls}')
# undo
state.update(fan1='auto'); C.undo.clear()
C.apply({'fan1': 'full'}); C.apply({'zc_mode': 'FIX', 'zc_fix': 40})
calls.clear(); C.undo_last()
check(calls == [('zc_mode', 'MAX')] or calls[-1][0] == 'zc_mode', f'undo re-applies before: {calls}')
C.undo_last()
check(state['fan1'] == 'auto', 'second undo restores fan 1')
# rules: for / release / min_on / priority / unknown metric not evaluated
T[0] = 0; calls.clear()
rules = [{'id': 'a', 'name': 'A', 'enabled': True, 'when': [{'metric': 'pkg_w', 'op': '>=', 'value': 45}], 'for_s': 10,
          'set': {'fan1': 'full'}, 'release_s': 20, 'restore': True, 'min_on_s': 30},
         {'id': 'b', 'name': 'B', 'enabled': True, 'when': [{'metric': 'pkg_w', 'op': '>=', 'value': 40}], 'for_s': 1,
          'set': {'fan1': 'auto', 'zc_mode': 'MAX'}, 'release_s': 5, 'restore': False, 'min_on_s': 0},
         {'id': 'c', 'name': 'C', 'enabled': True, 'when': [{'metric': 'zc_t_max', 'op': '>=', 'value': 50}], 'for_s': 0,
          'set': {'zc_mode': 'QUIET'}, 'release_s': 0, 'restore': False}]
state.update(fan1='auto', zc_mode='AUTO')
RU = Rules(C, rules, clock=clock)
def feed(w, secs):
    for _ in range(secs):
        T[0] += 1
        RU.feed({'w': w, 'zc': {'connected': False}}, {})
feed(50, 5)
check(RU.st['b']['on'] and not RU.st['a']['on'], 'rule B on after 1 s, A not before 10 s')
check(not RU.st.get('c', {}).get('on'), 'rule with unknown metric (ZenCool absent) not evaluated')
feed(50, 6)
check(RU.st['a']['on'] and state['fan1'] == 'full', 'A on after 10 s and holds fan1 (higher priority)')
feed(10, 22)
check(RU.st['a']['on'], 'A respects min_on 30 s')
feed(10, 10)
check(not RU.st['a']['on'] and state['fan1'] == 'auto', 'A released and restored fan 1')
check(RU.needs_full(), 'zc_t_max rule keeps full sampling on')
# fan policy
T[0] = 0
sent = []
FP = FanPolicy(DEFAULT_POLICY, lambda f, m: sent.append((f, m)), clock=clock)
FP.set_active('fan1', True)
def fp(temp, w, secs):
    for _ in range(secs):
        T[0] += 1
        FP.feed({'tc': temp, 'w': w})
fp(60, 10, 20)
check(sent == [], 'no command while nothing changes')
fp(85, 20, 4)
check(sent == [], 'not before on_for 5 s')
fp(85, 20, 2)
check(sent == [('fan1', 'full')], f'full after 5 s: {sent}')
fp(65, 20, 25)
check(sent == [('fan1', 'full')], 'off_for 30 s not yet')
fp(65, 20, 6)
check(sent[-1] == ('fan1', 'auto'), 'auto after 30 s below thresholds (min_on respected)')
fp(85, 20, 11)
check(len(sent) == 3, 'back on (min_off 10 s respected)')
FP.suspended = True; n = len(sent); fp(60, 10, 60)
check(len(sent) == n, 'suspended (benchmark Fan full) sends nothing')
# fuzz: random scene JSON never produces a call outside the whitelist
rnd = random.Random(3)
keys = ['power', 'tcc', 'epp', 'hold', 'fan1', 'fan2', 'charge', 'zc_mode', 'zc_fix', 'zc_curve', 'zc_watts', 'zc_sw_curve', 'evil', '__proto__']
vals = [True, False, None, 0, 1, 15, 16, 60, 70, 80, 100, -1, 1.5, 'script', '90_75', '99_99', 'full', 'auto', 'policy', 'MAX', 'FIX',
        'SW', 'rm -rf /', [45, 60], [10, 90], [45], {'pl1': 75, 'pl2': 90, 'tau': 448}, {'pl1': 75, 'pl2': 300, 'tau': 448},
        {'pl1': 75.25, 'pl2': 90, 'tau': 448}, {'pl1': 75, 'pl2': 90, 'tau': 449}, 'performance', 'x' * 100]
bad = 0
for i in range(3000):
    st = {rnd.choice(keys): rnd.choice(vals) for _ in range(rnd.randint(0, 6))}
    calls.clear()
    C.apply(st)
    for k, v in calls:
        vv = v[0] if isinstance(v, tuple) else v
        if validate(k, vv) is not None or (isinstance(v, tuple) and validate('zc_fix', v[1]) is not None):
            bad += 1
check(bad == 0, f'3000 random scenes: no call outside the whitelist ({bad})')
check(validate('power', {'pl1': 75, 'pl2': 90, 'tau': 448}) is None and validate('charge', 60) is None and validate('charge', 70),
      'validate mirrors the helper')
print('=== controllers unit:', 'all passed' if not F else f'{len(F)} FAILED')
sys.exit(len(F))
