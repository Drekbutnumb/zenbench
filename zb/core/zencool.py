"""ZenCool external blower controller (Arduino Nano, firmware v1.1) over USB serial. User-side, no root.

One open per app run (opening resets the Nano). Raw termios 115200 8N1, TIOCEXCL, non-blocking fd watched by
GLib (no polling). Commands go through one queue: >= 60 ms apart, acked within 1.5 s, retried twice, then
confirmed from the next status line. `W x` (CPU watts) is sent once per sampler tick, unacked.
"""
import os, sys, json, time, fcntl, termios, glob, errno, subprocess
from gi.repository import GLib, Gio

IDS = {('1a86', '7523'), ('1a86', '5523'), ('1a86', '55d4'), ('0403', '6001'), ('2341', '0043'), ('2a03', '0043'),
       ('2341', '0001'), ('10c4', 'ea60')}
ALARM_BITS = {'STALL': 0, 'NO_RPM_SIGNAL': 1, 'NO_PROBE': 2, 'HOT': 3, 'DISCONNECTED': 4}
MODES = ('AUTO', 'QUIET', 'MAX', 'FIX')
STATE_TEXT = {'disabled': 'off in Settings', 'searching': 'searching…', 'no_device': 'not plugged in',
              'no_permission': 'no permission for the port (run install.sh: udev rule)', 'connecting': 'connecting…',
              'connected': 'connected', 'stale': 'no data for 3 s', 'lost': 'disconnected', 'not_zencool': 'not a ZenCool'}


def valid_curve(a, b):
    return isinstance(a, (int, float)) and isinstance(b, (int, float)) and 21 <= a <= 61 and a + 4 <= b <= 65


def discover(root=''):
    """candidate tty device paths whose USB vendor/product is whitelisted"""
    out = []
    for cls in sorted(glob.glob(root + '/sys/class/tty/ttyUSB*') + glob.glob(root + '/sys/class/tty/ttyACM*')):
        dev = os.path.realpath(cls + '/device') if os.path.exists(cls + '/device') else os.path.realpath(cls)
        d = dev
        for _ in range(5):
            try:
                with open(d + '/idVendor') as f:
                    v = f.read().strip().lower()
                with open(d + '/idProduct') as f:
                    p = f.read().strip().lower()
                if (v, p) in IDS:
                    out.append('/dev/' + os.path.basename(cls))
                break
            except OSError:
                d = os.path.dirname(d)
    return out


def brltty_suspect(root=''):
    """a CH340 is on USB but no ttyUSB exists (brltty grabbed it)"""
    has_usb = False
    for d in glob.glob(root + '/sys/bus/usb/devices/*'):
        try:
            with open(d + '/idVendor') as f:
                if f.read().strip().lower() == '1a86':
                    has_usb = True
        except OSError:
            pass
    return has_usb and not glob.glob(root + '/sys/class/tty/ttyUSB*')


def alarm_bits(st, connected=True):
    """firmware reports one alarm; ZenBench derives HOT and NO_PROBE itself"""
    b = 0
    if not connected:
        return 1 << ALARM_BITS['DISCONNECTED']
    a = st.get('alarm') or 'none'
    if a in ('STALL', 'NO_RPM_SIGNAL'):
        b |= 1 << ALARM_BITS[a]
    t = [x for x in (st.get('t') or []) if isinstance(x, (int, float))]
    if not t:
        b |= 1 << ALARM_BITS['NO_PROBE']
    elif max(t) >= 75:
        b |= 1 << ALARM_BITS['HOT']
    return b


class ZenCool:
    def __init__(self, settings, on_change=None, on_event=None, root=''):
        self.S = settings
        self.on_change = on_change or (lambda: None)
        self.on_event = on_event or (lambda kind, sev, text, data=None: None)
        self.root = root
        self.state = 'disabled'
        self.fd = None
        self.path = None
        self.watch = None
        self.buf = b''
        self.status = {}
        self.status_t = 0.0
        self.fw = None
        self.probes = None
        self.queue = []                  # [(line, expect, tries)]
        self.pending = None              # {'line','expect','t','tries'}
        self.last_write = 0.0
        self.replies = []                # last 10 device replies (for the panel)
        self.ever_connected = False
        self.lost_t = None
        self.dropped = 0
        self.mon = None
        self.hs_src = None
        self.q_src = None
        self.curve_known = False
        self.sent_w = 0
        self.held = None                 # mode the user chose while the heavy rule holds MAX
        self.listeners = []
        self.guardian = None             # child that writes AUTO if ZenBench dies while FIX / SW is active
        self.sw = None                   # SwCurve when the software curve drives the blower
        self.sw_curve = None
        self.sw_metric = None            # callable(name) -> value (set by the window)
        self.sw_note = ''

    # ---------------- connect
    def start(self):
        if not self.S.get('zencool.enabled'):
            self.set_state('disabled')
            return
        self.monitor()
        self.connect()

    def port_from_env(self):
        p = os.environ.get('ZENBENCH_ZENCOOL_PORT')
        if not p:
            return None
        if p.startswith('@'):                    # tests: file holding the current pty path
            try:
                with open(p[1:]) as f:
                    return f.read().strip() or None
            except OSError:
                return ''
        return p

    def candidates(self):
        env = self.port_from_env()
        if env is not None:
            return [env] if env else []
        cfg = self.S.get('zencool.port')
        if cfg and cfg != 'auto':
            return [cfg]
        return discover(self.root)

    def connect(self):
        if self.fd is not None:
            return
        cands = self.candidates()
        if not cands:
            self.set_state('no_device')
            return
        self.set_state('searching')
        self.try_open(cands)

    def try_open(self, cands):
        if not cands:
            self.set_state('no_device' if self.state != 'no_permission' else 'no_permission')
            return
        path = cands[0]
        try:
            fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        except OSError as e:
            self.set_state('no_permission' if e.errno in (errno.EACCES, errno.EPERM) else 'no_device')
            return self.try_open(cands[1:]) if e.errno not in (errno.EACCES, errno.EPERM) else None
        try:
            a = termios.tcgetattr(fd)
            a[0] = 0                                             # iflag raw
            a[1] = 0                                             # oflag raw
            a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL  # 8N1, no flow control
            a[3] = 0                                             # lflag raw
            a[4] = a[5] = termios.B115200
            a[6][termios.VMIN] = 0
            a[6][termios.VTIME] = 0
            termios.tcsetattr(fd, termios.TCSANOW, a)
            try:
                fcntl.ioctl(fd, termios.TIOCEXCL)
            except OSError:
                pass
        except termios.error:
            pass                                                 # not a tty (tests may use a pty: fine)
        self.fd, self.path, self.buf = fd, path, b''
        self.set_state('connecting')
        self.watch = GLib.io_add_watch(fd, GLib.PRIORITY_DEFAULT, GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR, self.on_io)
        rest = cands[1:]

        def hs_timeout():
            self.hs_src = None
            if self.state == 'connecting':
                self.close('not_zencool')
                self.try_open(rest)
            return False
        self.hs_src = GLib.timeout_add(4000, hs_timeout)

    def close(self, state='lost'):
        if self.watch:
            GLib.source_remove(self.watch)
            self.watch = None
        if self.hs_src:
            GLib.source_remove(self.hs_src)
            self.hs_src = None
        if self.fd is not None:
            try:
                os.close(self.fd)
            except OSError:
                pass
            self.fd = None
        was = self.state
        self.queue.clear()
        self.pending = None
        self.set_state(state)
        if was in ('connected', 'stale') and state == 'lost':
            self.lost_t = time.monotonic()
            self.on_event('zc_lost', 1, 'ZenCool disconnected')

    def monitor(self):
        """hot-plug without polling: watch /dev (or the tests' port file directory)"""
        if self.mon:
            return
        env = os.environ.get('ZENBENCH_ZENCOOL_PORT', '')
        d = os.path.dirname(env[1:]) if env.startswith('@') else (self.root + '/dev')
        try:
            self.mon = Gio.File.new_for_path(d).monitor_directory(Gio.FileMonitorFlags.NONE, None)
            self.mon.connect('changed', self.on_dev_change)
        except GLib.Error:
            self.mon = None

    def on_dev_change(self, _m, f, _o, ev):
        n = f.get_basename() or ''
        env = os.environ.get('ZENBENCH_ZENCOOL_PORT', '')
        relevant = n.startswith(('ttyUSB', 'ttyACM')) or (env.startswith('@') and n == os.path.basename(env[1:]))
        if not relevant or ev not in (Gio.FileMonitorEvent.CREATED, Gio.FileMonitorEvent.CHANGES_DONE_HINT):
            return
        if self.fd is None and self.S.get('zencool.enabled'):
            GLib.timeout_add(1500, lambda: (self.connect(), False)[1])

    # ---------------- input
    def on_io(self, fd, cond):
        if cond & (GLib.IO_HUP | GLib.IO_ERR):
            self.watch = None
            self.close('lost')
            return False
        try:
            data = os.read(fd, 4096)
        except BlockingIOError:
            return True
        except OSError:
            self.watch = None
            self.close('lost')
            return False
        if not data:
            return True
        self.buf += data
        if len(self.buf) > 8192:
            self.buf = self.buf[-1024:]
        while b'\n' in self.buf:
            line, self.buf = self.buf.split(b'\n', 1)
            line = line.strip(b'\r ')
            if not line:
                continue
            if len(line) > 256:
                self.dropped += 1
                continue
            try:
                msg = json.loads(line)
            except ValueError:
                self.dropped += 1
                continue
            if isinstance(msg, dict):
                self.handle(msg)
        return True

    def handle(self, msg):
        now = time.monotonic()
        if 'hello' in msg:
            self.fw = str(msg['hello'])[:40]
            self.probes = msg.get('probes')
            self.became_connected(boot=True)
            return
        if 't' in msg and 'mode' in msg:
            if self.state == 'connecting':
                self.became_connected(boot=False)
            self.status = msg
            self.status_t = now
            if self.state == 'stale':
                self.set_state('connected')
            n = len(msg.get('t') or [])
            if self.probes is not None and n != self.probes:
                self.on_event('zc_probe_count', 1, f'ZenCool probe count changed {self.probes} → {n}: check the names')
            self.probes = n
            for cb in self.listeners:
                cb(msg)
            if self.sw and str(self.sw_curve.get('input', '')).startswith('zc_t'):
                self.sw_feed(self.sw_input(msg))
            return
        self.replies.append(json.dumps(msg))
        del self.replies[:-10]
        P = self.pending
        if P is None:
            return
        if 'ok' in msg and P['expect'] == ('ok', msg['ok']):
            self.ack(True)
        elif 'probes' in msg and P['expect'][0] == 'probes':
            self.probes = msg['probes']
            self.ack(True)
        elif 'err' in msg:
            # commands are validated before sending, so an error reply means the line arrived damaged: resend
            if P['tries'] < 2:
                if P.get('src'):
                    GLib.source_remove(P['src'])
                self.pending = None
                self.queue.insert(0, (P['line'], P['expect'], P['tries'] + 1))
                self.pump()
            else:
                self.ack(False, msg['err'])

    def became_connected(self, boot):
        first = not self.ever_connected
        self.ever_connected = True
        self.lost_t = None
        if self.hs_src:
            GLib.source_remove(self.hs_src)
            self.hs_src = None
        self.status_t = time.monotonic()
        self.set_state('connected')
        if boot:
            self.on_event('zc_boot', 0, f'ZenCool started ({self.fw})')
            self.curve_known = False
            if self.S.get('zencool.apply_on_connect'):
                last = self.S.get('zencool.last') or {}
                c = last.get('curve') or [45, 60]
                if valid_curve(*c[:2]) and list(c[:2]) != [45, 60]:
                    self.cmd_curve(c[0], c[1], save=False)
                else:
                    self.curve_known = True
                m = last.get('mode', 'AUTO')
                if m != 'AUTO':
                    self.cmd_mode(m, last.get('fix'), save=False)
        if first:
            self.on_event('zc_connected', 0, f'ZenCool connected on {self.path}')
            if self.S.get('zencool.port') == 'auto' and self.path and not os.environ.get('ZENBENCH_ZENCOOL_PORT'):
                byid = [p for p in glob.glob('/dev/serial/by-id/*') if os.path.realpath(p) == os.path.realpath(self.path)]
                if byid:
                    self.S.set('zencool.port', byid[0])          # pin: never open other serial devices again

    # ---------------- output
    def write(self, line):
        if self.fd is None:
            return False
        try:
            os.write(self.fd, (line + '\n').encode())
            self.last_write = time.monotonic()
            return True
        except OSError:
            return False

    def enqueue(self, line, expect):
        self.queue = [q for q in self.queue if q[0].split()[0] != line.split()[0]]   # newer wins
        self.queue.append((line, expect, 0))
        self.pump()

    def pump(self):
        if self.pending or not self.queue or self.fd is None or self.state not in ('connected', 'stale'):
            return
        wait = 0.06 - (time.monotonic() - self.last_write)
        if wait > 0:
            if not self.q_src:
                self.q_src = GLib.timeout_add(int(wait * 1000) + 1, self._pump_later)
            return
        line, expect, tries = self.queue.pop(0)
        self.pending = {'line': line, 'expect': expect, 'tries': tries, 't': time.monotonic()}
        self.write(line)
        self.pending['src'] = GLib.timeout_add(1500, self.ack_timeout)

    def _pump_later(self):
        self.q_src = None
        self.pump()
        return False

    def ack_timeout(self):
        P = self.pending
        if not P:
            return False
        P['src'] = None
        if P['tries'] < 2:
            self.pending = None
            self.queue.insert(0, (P['line'], P['expect'], P['tries'] + 1))
            self.pump()
        else:
            self.pending = None
            exp = P['expect']
            if exp[0] == 'ok' and exp[1] in MODES and self.status.get('mode') == exp[1]:
                self.done(P, True)
            else:
                self.done(P, False, 'no reply')
            self.pump()
        return False

    def ack(self, ok, err=None):
        P = self.pending
        self.pending = None
        if P and P.get('src'):
            GLib.source_remove(P['src'])
        self.done(P, ok, err)
        self.pump()

    def done(self, P, ok, err=None):
        if P is None:
            return
        if P['line'].startswith('CURVE') and ok:
            self.curve_known = True
        if not ok:
            self.on_event('zc_cmd_failed', 1, f"ZenCool did not accept '{P['line']}': {err}")
        else:
            self.on_event('zc_mode_changed', 0, f"ZenCool: {P['line']}") if P['line'].split()[0] in MODES else None
        self.on_change()

    def cmd_mode(self, mode, fix=None, save=True, source='user'):
        mode = str(mode).upper()
        if mode == 'SW':
            return self.set_sw(self.sw_curve, save=save, source=source)
        if mode not in MODES:
            return False
        if source != 'sw' and source != 'rule':
            self.sw = None                                   # leaving the software curve
        if mode == 'FIX':
            if not isinstance(fix, (int, float)) or isinstance(fix, bool):
                return False
            fix = int(max(0, min(100, round(fix))))
            line = f'FIX {fix}'
        else:
            line = mode
        if source != 'rule' and self.held is not None:     # heavy rule holds MAX: remember, apply on release
            self.held = {'mode': mode, 'fix': fix}
            if save:
                self.save_last(mode, fix)
            self.on_change()
            return True
        if save:
            self.save_last(mode, fix)
        self.enqueue(line, ('ok', mode))
        if mode == 'FIX' or self.sw:
            self.arm_guardian()
        elif source != 'rule' or not self.sw:
            self.disarm_guardian()
        return True

    # ---------------- software curve + guardian
    def set_sw(self, curve, save=True, source='user'):
        from zb.core.swcurve import SwCurve, validate_curve, VRM_DEFAULT
        curve = curve or VRM_DEFAULT
        if validate_curve(curve):
            return False
        self.sw_curve = curve
        self.sw = SwCurve(curve, lambda d: self.cmd_mode('FIX', d, save=False, source='sw'), metric=self.sw_metric)
        if save:
            last = dict(self.S.get('zencool.last') or {})
            last['mode'] = 'SW'
            last['sw_curve'] = curve.get('id')
            self.S.set('zencool.last', last)
        self.arm_guardian()
        self.on_change()
        return True

    def sw_feed(self, x):
        if not self.sw or self.held is not None:
            return
        r = self.sw.feed(x)
        if r == 'lost':
            self.sw_note = 'curve input lost → firmware AUTO'
            self.enqueue('AUTO', ('ok', 'AUTO'))
            self.on_event('zc_sw_input_lost', 1, 'ZenCool software curve: input lost, firmware AUTO until it returns')
        elif r == 'back':
            self.sw_note = ''
            self.on_event('zc_sw_input_back', 0, 'ZenCool software curve: input back')

    def arm_guardian(self):
        if self.guardian and self.guardian.poll() is None:
            return
        if self.fd is None:
            return
        g = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'zc_guardian.py')
        exit_line = 'MAX' if self.S.get('zencool.on_exit') == 'max' else 'AUTO'
        try:
            self.guardian = subprocess.Popen([sys.executable, '-I', g, str(self.fd), exit_line], stdin=subprocess.PIPE,
                                             pass_fds=(self.fd,), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            self.guardian = None

    def disarm_guardian(self):
        g, self.guardian = self.guardian, None
        if g and g.poll() is None:
            try:
                g.stdin.write(b'D')
                g.stdin.close()
            except OSError:
                pass

    def cmd_curve(self, a, b, save=True):
        if not valid_curve(a, b):
            return False
        a, b = int(round(a)), int(round(b))
        if save:
            last = dict(self.S.get('zencool.last') or {})
            last['curve'] = [a, b]
            self.S.set('zencool.last', last)
        self.enqueue(f'CURVE {a} {b}', ('ok', 'CURVE'))
        return True

    def cmd_scan(self):
        self.enqueue('SCAN', ('probes', None))

    def save_last(self, mode, fix):
        last = dict(self.S.get('zencool.last') or {})
        last['mode'] = mode
        if fix is not None:
            last['fix'] = fix
        self.S.set('zencool.last', last)

    def send_watts(self, w):
        if w is None or self.state != 'connected' or not self.S.get('zencool.send_watts') or self.pending:
            return False
        if time.monotonic() - self.last_write < 0.06:
            return False
        ok = self.write(f'W {max(0.0, min(999.9, w)):.1f}')
        self.sent_w += ok
        return ok

    # ---------------- tick (sampler)
    def tick(self, watts):
        if self.state in ('connected', 'stale'):
            age = time.monotonic() - self.status_t
            if age >= 10:
                self.close('lost')
            elif age >= 3 and self.state == 'connected':
                self.set_state('stale')
            else:
                self.send_watts(watts)
                if self.sw and not str(self.sw_curve.get('input', '')).startswith('zc_t'):
                    self.sw_feed(self.sw_input())

    def snapshot(self):
        con = self.state in ('connected', 'stale')
        st = self.status if con else {}
        return {'connected': con, 'state': self.state, 't': list(st.get('t') or []), 'rpm': st.get('rpm'),
                'duty': st.get('duty'), 'mode': st.get('mode'), 'w': st.get('w'),
                'alarm': alarm_bits(st, con) if (con or self.ever_connected) else None,
                'alarm_name': st.get('alarm'), 'fw': self.fw}

    def sw_input(self, st=None):
        inp = self.sw_curve.get('input')
        if inp.startswith('zc_t'):
            t = (st or self.status).get('t') or []
            if inp == 'zc_t_max':
                v = [x for x in t if isinstance(x, (int, float))]
                return max(v) if v else None
            i = int(inp[4:])
            return t[i] if i < len(t) else None
        return self.sw_metric(inp) if self.sw_metric else None

    def lost_after_connect(self):
        return self.ever_connected and self.state in ('lost', 'no_device', 'searching') and \
            self.S.get('zencool.enabled')

    def set_state(self, s):
        if s != self.state:
            self.state = s
            self.on_change()

    def state_text(self):
        return STATE_TEXT.get(self.state, self.state)

    def exit_action(self):
        """clean exit: blocking write of the on-exit command (<= 100 ms)"""
        if self.fd is None or self.state not in ('connected', 'stale'):
            return
        act = self.S.get('zencool.on_exit')
        mode = self.status.get('mode')
        line = None
        if act == 'auto' and mode != 'AUTO':
            line = 'AUTO'
        elif act == 'max':
            line = 'MAX'
        if act == 'keep' and not self.sw:
            self.disarm_guardian()
        if self.sw and act == 'keep':
            line = 'AUTO'                                    # keep never applies to the software curve
        if line:
            try:
                fl = fcntl.fcntl(self.fd, fcntl.F_GETFL)
                fcntl.fcntl(self.fd, fcntl.F_SETFL, fl & ~os.O_NONBLOCK)
                os.write(self.fd, (line + '\n').encode())
                termios.tcdrain(self.fd)
            except (OSError, termios.error):
                pass

    def health(self):
        out = []
        if not self.S.get('zencool.enabled'):
            return out
        ok = self.state in ('connected', 'stale')
        out.append({'id': 'zencool', 'ok': ok if ok or self.state != 'no_device' else None,
                    'text': f'ZenCool {self.state_text()}' + (f' ({self.fw}, {self.path})' if ok else '')})
        if self.state == 'no_permission':
            out.append({'id': 'zc_udev', 'ok': os.path.exists('/etc/udev/rules.d/70-zencool.rules'),
                        'text': 'udev rule /etc/udev/rules.d/70-zencool.rules (re-run install.sh, then replug)'})
        if brltty_suspect(self.root):
            out.append({'id': 'brltty', 'ok': False,
                        'text': 'A CH340 USB adapter is present but no ttyUSB: brltty grabbed it. '
                                'Fix: sudo apt remove brltty (or disable its udev rule).'})
        return out
