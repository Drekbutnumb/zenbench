"""Amendment D in the helper (real time, ~4 min): refusals; start -> soak (fans full) -> test (explorer limits,
override 'explore'); score report bounds; user takes control -> stop + script; resume; unplug -> stop + script;
SIGKILL -> next helper start hands back."""
import os, sys, json, time, signal
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_ai_helper_base import H, check, sim, zones, pw, F, R

for f in (R + '/etc/zenbench/ai.json', R + '/var/lib/zenbench/brain/state.json', R + '/var/lib/zenbench/brain/explore.json',
          R + '/run/zenbench/override'):
    try:
        os.unlink(f)
    except OSError:
        pass
ov = lambda: (json.load(open(R + '/run/zenbench/override')) if os.path.exists(R + '/run/zenbench/override') else None)
sim('ac', 1); sim('plant_d', 1); sim('plant', 1); sim('load', 0.05)
time.sleep(2)
h = H()
h.req('power_profile', name='script')
time.sleep(1)
sim('ac', 0); time.sleep(1.5)
r = h.req('explore_start', depth='quick')
check(not r['ok'] and 'unplugged' in r['error'], f"refused on battery: {r.get('error')}")
sim('ac', 1); time.sleep(1.5)
r = h.req('power_set', pl1=75.0, pl2=85.0, tau=448)
r = h.req('explore_start', depth='quick')
check(r['ok'] and r['explore']['state'] == 'soak', f"starts on your own limits ({r.get('error')})")
time.sleep(2)
r = h.req('explore_stop')
time.sleep(1)
check(zones() == (75, 85, 448) and ov() and ov().get('name') == 'custom', f'stop returns to your limits {zones()} {ov()}')
h.req('power_profile', name='script')
time.sleep(1)
for bad in (-1, 1e9, 'x', True, None):
    r = h.req('explore_report', score=bad)
    check(not r['ok'], f'score {bad!r} refused')
r = h.req('explore_start', depth='quick', ceiling=999)
check(r['ok'] and r['explore']['state'] == 'soak', f"start -> soak ({r.get('error')})")
z0 = zones()


def wait(pred, secs, poll=1.0):
    t = time.time()
    while time.time() - t < secs:
        d = h.req('read_sample', level='min', ai='full')['data']
        x = (d.get('ai') or {}).get('explore') or {}
        if x.get('want_load'):
            h.req('explore_report', score=100.0 + 0.5 * (d.get('pkg_w') or 0))
            sim('load', 1.0)
        else:
            sim('load', 0.05)
        if pred(x, d):
            return x
        time.sleep(poll)
    return x


x = wait(lambda x, d: pw() == '0', 20)
check(pw() == '0', 'soak: fans full while cooling down')
x = wait(lambda x, d: x.get('state') == 'test', 200)
check(x.get('state') == 'test', f"first test starts: {x.get('exp')} · why: {x.get('why')}")
time.sleep(2)
o = ov()
check(o and o.get('name') == 'explore', f'override marker is the explorer: {o}')
check(x.get('exp', {}).get('kind') == 'sustain' and zones()[:2] == (75, 75), f'first test is steady PL1 = your sustained limit {zones()}')
check(max(zones()[:2]) <= 100, 'ceiling 999 clamped to 100')
# your script rewrites the limits mid-test -> put back
x = wait(lambda x, d: x.get('state') == 'test', 200)
want = zones()
open(R + '/sys/class/powercap/intel-rapl-mmio:0/constraint_1_power_limit_uw', 'w').write('60000000')
x = wait(lambda x, d: zones() == want, 6)
check(zones() == want, f'limits rewritten by something else are put back {zones()} (wanted {want})')
# fan 1 full by you: the run keeps going, fan stays yours
h.req('fan1_full')
time.sleep(2)
x = h.req('explore_get')['explore']
check(x['state'] in ('soak', 'test') and x.get('fan_pin') == 'f1', f"fan change keeps it running: {x['state']} pin={x.get('fan_pin')}")
x = wait(lambda x, d: x.get('state') == 'soak', 200)
check(pw() == '0', 'your fan 1 full is kept during the run')
# power limits change -> stop, back to the script
r = h.req('power_profile', name='script')
time.sleep(1)
x = h.req('explore_get')['explore']
check(x['state'] == 'stopped' and 'power limits' in (x.get('stopped_why') or ''), f"power change stops it: {x.get('stopped_why')}")
check(zones() == z0 and not ov(), f'script after stop {zones()}')
h.req('fan_auto'); time.sleep(1)
# resume, then unplug
r = h.req('explore_resume')
check(r['ok'] and r['explore']['state'] == 'soak', f"resume ({r.get('error')})")
x = wait(lambda x, d: x.get('state') == 'test', 200)
sim('ac', 0)
x = wait(lambda x, d: x.get('state') == 'stopped', 15)
check(x.get('state') == 'stopped' and 'unplugged' in (x.get('stopped_why') or ''), f"unplug stops: {x.get('stopped_why')}")
check(not ov() and pw() == '2', f'unplug: script + fans auto (override {ov()}, fan {pw()})')
sim('ac', 1); time.sleep(1.5)
# SIGKILL mid-test -> next helper start hands back
h.req('explore_resume')
x = wait(lambda x, d: x.get('state') == 'test', 200)
h.p.send_signal(signal.SIGKILL); h.p.wait()
time.sleep(1)
h = H()
time.sleep(1.5)
check(not ov() or ov().get('name') != 'explore', f'after SIGKILL a new helper hands back: {ov()}')
x = h.req('explore_get')['explore']
check(x and x['state'] == 'stopped', f"saved run shows as stopped (resumable): {x and x['state']}")
h.req('brain_set', mode='manual')
h.close()
sim('plant_d', 0); sim('plant', 0); sim('load', 0.3)
print('=== explore helper:', 'all passed' if not F else f'{len(F)} FAILED')
sys.exit(len(F))
