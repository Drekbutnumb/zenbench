#!/usr/bin/python3
"""Fake ZenCool v1.1 on a pty, faithful to the firmware as read.

usage: fake_zencool.py ROOT        (writes the slave path to ROOT/sim/zc_port)
Control files under ROOT/sim/:
  zc_temps   "34.5 41.0"  probe temps (°C; 'null' = invalid); empty = no probes
  zc_fault   none | stall | notach
  zc_reset   (touch) -> device resets: hello, AUTO, curve 45/60, 3 s kick
  zc_unplug  (touch) -> pty closed (the port disappears) until the file is removed
  zc_garble  (touch) -> drop one byte of the next received command
Received lines are appended to ROOT/sim/zc_rx.log.
"""
import os, sys, pty, time, json, select, tty

R = sys.argv[1]
S = lambda n: os.path.join(R, 'sim', n)


def rd(n, d=None):
    try:
        with open(S(n)) as f:
            return f.read().strip()
    except OSError:
        return d


class Fw:
    def __init__(self):
        self.reset()

    def reset(self):
        self.mode, self.fix, self.t_start, self.t_full = 'AUTO', 50, 45.0, 60.0
        self.watts, self.watts_at = -1.0, 0.0
        self.duty_f, self.duty, self.rpm = 100.0, 100, 0
        self.boot = time.monotonic()
        self.stall_s, self.stall, self.tach_seen = 0, False, False

    def temps(self):
        raw = rd('zc_temps', '34.0 30.0')
        out = []
        for x in raw.split()[:4]:
            try:
                out.append(None if x == 'null' else float(x))
            except ValueError:
                out.append(None)
        return out

    def target(self, t):
        if t is None:
            return 100
        if t >= 65.0:
            return 100
        fresh = self.watts >= 0 and time.monotonic() - self.watts_at < 10
        boost = fresh and self.watts >= 75.0
        if self.mode == 'MAX':
            return 100
        if self.mode == 'FIX':
            return self.fix
        if t <= self.t_start:
            d = 0
        elif t >= self.t_full:
            d = 100
        else:
            d = int(25 + (t - self.t_start) / (self.t_full - self.t_start) * 75)
        if self.mode == 'QUIET':
            return 100 if boost else min(d, 60)
        return 100 if boost else d

    def command(self, s):
        s = s.strip().upper()
        if s.startswith('AUTO'):
            self.mode = 'AUTO'; return '{"ok":"AUTO"}'
        if s.startswith('QUIET'):
            self.mode = 'QUIET'; return '{"ok":"QUIET"}'
        if s.startswith('MAX'):
            self.mode = 'MAX'; return '{"ok":"MAX"}'
        if s.startswith('FIX'):
            try:
                v = int(float(s[3:].strip() or 0))
            except ValueError:
                v = 0
            self.fix, self.mode = max(0, min(100, v)), 'FIX'
            return '{"ok":"FIX"}'
        if s.startswith('W'):
            try:
                self.watts = float(s[1:].strip() or 0)
            except ValueError:
                self.watts = 0.0
            self.watts_at = time.monotonic()
            return None
        if s.startswith('CURVE'):
            p = s[5:].split()
            try:
                a, b = float(p[0]), float(p[1])
            except (IndexError, ValueError):
                a = b = 0
            if a > 20 and b > a + 3 and b < 100:
                self.t_start, self.t_full = a, b
                return '{"ok":"CURVE"}'
            return '{"err":"CURVE start full"}'
        if s.startswith('SCAN'):
            return '{"probes":%d}' % len([t for t in self.temps()])
        if s:
            return '{"err":"AUTO QUIET MAX FIX n W n CURVE a b SCAN"}'
        return None

    def tick(self):
        ts = self.temps()
        valid = [t for t in ts if t is not None]
        t = max(valid) if valid else None
        now = time.monotonic()
        target = 100 if now - self.boot < 3 else self.target(t)
        if self.stall:
            target = 100
        if target > self.duty_f:
            self.duty_f = min(target, self.duty_f + 25)
        else:
            self.duty_f = max(target, self.duty_f - 3)
        self.duty = int(self.duty_f + 0.5)
        fault = rd('zc_fault', 'none')
        if fault == 'notach':
            self.rpm = 0
        elif fault == 'stall':
            self.rpm = 0 if now - self.boot > 6 else 3000
        else:
            self.rpm = int(self.duty * 42)
        if self.rpm >= 300:
            self.tach_seen = True
        if self.tach_seen and self.duty >= 30 and self.rpm < 300 and now - self.boot > 5:
            self.stall_s += 1
        else:
            self.stall_s = 0
        self.stall = self.stall_s >= 5
        hot = t is not None and t >= 75
        if self.stall:
            al = 'STALL'
        elif not self.tach_seen and now - self.boot > 5:
            al = 'NO_RPM_SIGNAL'
        elif t is None:
            al = 'NO_PROBE'
        elif hot:
            al = 'HOT'
        else:
            al = 'none'
        w = round(self.watts, 1) if self.watts >= 0 and now - self.watts_at < 10 else None
        return json.dumps({'t': [None if x is None else round(x, 1) for x in ts], 'rpm': self.rpm, 'duty': self.duty,
                           'mode': self.mode, 'w': w, 'alarm': al}, separators=(',', ':'))


def main():
    fw = Fw()
    while True:
        master, slave = pty.openpty()
        tty.setraw(slave)
        name = os.ttyname(slave)
        with open(S('zc_port') + '.tmp', 'w') as f:
            f.write(name)
        os.replace(S('zc_port') + '.tmp', S('zc_port'))
        fw.reset()
        hello_pending = True
        buf = b''
        last = time.monotonic()
        while True:
            if os.path.exists(S('zc_unplug')):
                os.close(master)
                os.close(slave)
                try:
                    os.unlink(S('zc_port'))
                except OSError:
                    pass
                while os.path.exists(S('zc_unplug')):
                    time.sleep(0.2)
                break
            if os.path.exists(S('zc_reset')):
                os.unlink(S('zc_reset'))
                fw.reset()
                hello_pending = True
            out = []
            if hello_pending:
                out.append('{"hello":"ZenCool v1.1","probes":%d}' % len(fw.temps()))
                hello_pending = False
            r, _, _ = select.select([master], [], [], 0.05)
            if r:
                try:
                    data = os.read(master, 4096)
                except OSError:
                    data = b''
                if os.path.exists(S('zc_garble')) and data:
                    os.unlink(S('zc_garble'))
                    data = data[:1] + data[2:]
                buf += data
                while b'\n' in buf:
                    line, buf = buf.split(b'\n', 1)
                    txt = line.decode(errors='replace').strip('\r')
                    with open(S('zc_rx.log'), 'a') as f:
                        f.write(f'{time.time():.3f} {txt}\n')
                    rep = fw.command(txt)
                    if rep:
                        out.append(rep)
            if time.monotonic() - last >= 1.0:
                last = time.monotonic()
                out.append(fw.tick())
            for o in out:
                try:
                    os.write(master, (o + '\r\n').encode())
                except OSError:
                    pass


if __name__ == '__main__':
    os.makedirs(os.path.join(R, 'sim'), exist_ok=True)
    main()
