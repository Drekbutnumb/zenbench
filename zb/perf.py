"""Overhead accounting + cheap I/O. The budget tests read PERF."""
import os

PERF = {'label_updates': 0, 'queue_draws': 0, 'file_reads': 0, 'spawns': 0, 'helper_requests': 0,
        'ticks': 0, 'config_writes': 0}


def install_label_hook(Gtk):
    """Every Gtk.Label.set_text goes through here: unchanged text is skipped (no relayout), changes are counted."""
    if getattr(Gtk.Label, '_zb_hooked', False):
        return
    orig = Gtk.Label.set_text

    def set_text(self, text):
        if self.get_text() == text:
            return
        PERF['label_updates'] += 1
        orig(self, text)
    Gtk.Label.set_text = set_text
    Gtk.Label._zb_hooked = True


class FastFile:
    """Keeps a sysfs/procfs file open and re-reads it with pread (no open/close per sample)."""
    __slots__ = ('path', 'fd', 'keep')

    def __init__(self, path):
        self.path, self.fd = path, None
        # only kernel files regenerate on pread(0); ordinary files (test sim) get replaced -> reopen
        self.keep = path.startswith(('/proc/', '/sys/'))

    def read(self, n=4096):
        PERF['file_reads'] += 1
        try:
            if self.fd is None:
                self.fd = os.open(self.path, os.O_RDONLY)
            t = os.pread(self.fd, n, 0).decode(errors='replace')
            if not self.keep:
                self.close()
            return t
        except OSError:
            self.close()
            return None

    def close(self):
        if self.fd is not None:
            try:
                os.close(self.fd)
            except OSError:
                pass
            self.fd = None


def self_usage(pid=None):
    """(cpu_seconds, rss_mb) of a process (default: this one)"""
    p = f'/proc/{pid or "self"}'
    try:
        with open(p + '/stat') as f:
            st = f.read()
        fields = st[st.rindex(')') + 2:].split()
        cpu = (int(fields[11]) + int(fields[12])) / os.sysconf('SC_CLK_TCK')
        rss = int(fields[21]) * os.sysconf('SC_PAGE_SIZE') / 1048576
        return cpu, rss
    except (OSError, ValueError, IndexError):
        return None, None
