"""tiny step runner for the headless GUI tests"""
import os, sys, time, subprocess
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import zenbench as Z
from gi.repository import GLib

R = os.environ['ZENBENCH_ROOT']
SHOTS = os.environ.get('SHOTS', '/tmp')
FAILS = []


def log(*a):
    print(f'[{time.strftime("%H:%M:%S")}]', *a, flush=True)


def check(cond, what):
    log(('PASS ' if cond else 'FAIL ') + what)
    if not cond:
        FAILS.append(what)


def zone(z='intel-rapl-mmio:0'):
    b = f'{R}/sys/class/powercap/{z}/'
    return tuple(int(open(b + f).read()) // 1000000 for f in
                 ('constraint_0_power_limit_uw', 'constraint_1_power_limit_uw', 'constraint_0_time_window_us'))


def sim(name, val):
    with open(f'{R}/sim/{name}', 'w') as f:
        f.write(str(val))


def shot(n):
    subprocess.run(['import', '-window', 'root', f'{SHOTS}/{n}.png'])


def run(steps):
    """steps: list of (delay_s, fn). Runs app, executes steps in sequence, quits, returns fail count."""
    app = Z.App()
    seq = list(steps)

    def nxt():
        if not seq:
            app.win.close() if app.win else app.quit()
            GLib.timeout_add(1500, lambda: (app.quit(), False)[1])
            return False
        d, fn = seq.pop(0)
        if d == 'until':                       # ('until', (pred, timeout_s, description))
            pred, tmo, desc = fn
            t0 = time.time()

            def poll():
                try:
                    ok = pred(app.win)
                except Exception:
                    ok = False
                if ok or time.time() - t0 > tmo:
                    check(ok, f'{desc} (after {time.time() - t0:.1f}s)')
                    nxt()
                    return False
                return True
            GLib.timeout_add(250, poll)
            return False

        def go():
            try:
                fn(app.win)
            except Exception as e:
                import traceback; traceback.print_exc()
                FAILS.append(f'exception: {e!r}')
            nxt()
            return False
        GLib.timeout_add(int(d * 1000), go)
        return False
    app.connect('activate', lambda a: nxt())
    app.run([])
    if app.win is None:
        FAILS.append('app window never opened (no display?)')
    log(f'=== {len(FAILS)} failure(s)' + (': ' + '; '.join(FAILS) if FAILS else ''))
    return len(FAILS)
