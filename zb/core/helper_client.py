"""Client for the root helper (JSON lines over pkexec stdin/stdout)."""
import os, json, shlex
from gi.repository import Gio, GLib
from zb.core.common import HELPER


class HelperClient:
    def __init__(self, on_state):
        self.on_state = on_state
        self.proc = None
        self.ready = False
        self.state = 'not started'
        self.next_id = 1
        self.pending = {}
        self.pid = None
        self.version = None

    def start(self):
        if self.proc:
            return
        cmd = os.environ.get('ZENBENCH_HELPER_CMD')
        argv = shlex.split(cmd) if cmd else ['pkexec', HELPER]
        try:
            self.proc = Gio.Subprocess.new(argv, Gio.SubprocessFlags.STDIN_PIPE | Gio.SubprocessFlags.STDOUT_PIPE)
        except GLib.Error as e:
            self.set_state(f'could not start: {e.message}')
            return
        self.set_state('waiting for password...')
        self.inp = Gio.DataInputStream.new(self.proc.get_stdout_pipe())
        self.out = self.proc.get_stdin_pipe()
        self.inp.read_line_async(GLib.PRIORITY_DEFAULT, None, self._on_line)

    def set_state(self, s):
        self.state = s
        self.on_state()

    def _on_line(self, stream, res):
        try:
            line, _ = stream.read_line_finish_utf8(res)
        except GLib.Error:
            line = None
        if line is None:                                 # helper exited
            self.proc = None
            self.pid = None
            was = self.ready
            self.ready = False
            for cb in self.pending.values():
                cb(None)
            self.pending.clear()
            self.set_state('stopped (helper exited)' if was else 'not authorized / cancelled')
            return
        try:
            msg = json.loads(line)
        except ValueError:
            msg = {}
        if msg.get('ready'):
            self.ready = True
            self.version = msg.get('version')
            try:
                self.pid = int(self.proc.get_identifier())     # pkexec execs the helper: same pid
            except (TypeError, ValueError):
                self.pid = None
            self.set_state('running')
        else:
            cb = self.pending.pop(msg.get('id'), None)
            if cb:
                cb(msg)
        stream.read_line_async(GLib.PRIORITY_DEFAULT, None, self._on_line)

    def request(self, cmd, cb=None, **args):
        if not self.ready or not self.proc:
            if cb:
                cb(None)
            return
        rid = self.next_id
        self.next_id += 1
        if cb:
            self.pending[rid] = cb
        try:
            self.out.write_all((json.dumps(dict(args, id=rid, cmd=cmd)) + '\n').encode(), None)
        except GLib.Error:
            self.pending.pop(rid, None)
            if cb:
                cb(None)

    def stop(self):
        """fan to auto, then close stdin -> helper also sets auto on EOF and exits."""
        if self.proc:
            self.request('fan_auto')
            try:
                self.out.close(None)
            except GLib.Error:
                pass
            p = self.proc
            GLib.timeout_add(2000, lambda: (p.force_exit() if p.get_identifier() else None, False)[1])

