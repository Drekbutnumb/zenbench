"""Shared constants and tiny helpers. No GTK."""
import os, re, glob, signal
from gi.repository import GLib
from zb.perf import PERF

APP_ID = 'io.github.zenbench'
HELPER = '/usr/local/lib/zenbench/zenbench-helper'
HOME = GLib.get_home_dir()
SYS = os.environ.get('ZENBENCH_ROOT', '')            # test prefix only
RESULTS = os.path.join(HOME, 'zenbench-results.txt')
CFG_DIR = os.path.join(GLib.get_user_config_dir(), 'zenbench')
CFG_FILE = os.path.join(CFG_DIR, 'config.json')
RESULTS_DB = os.path.join(CFG_DIR, 'results.jsonl')     # structured copy of every result (Compare tab)
DB_FILE = os.path.join(CFG_DIR, 'zenbench.db')          # ZenBench 2 database (sessions, samples, events)
PAGE_ORDER = ['log', 'sess', 'bench', 'cmp', 'lab', 'sens', 'ctl', 'ai', 'mem']
NOISE_PTS = 100
MEM_LIMITED_PSI = 10.0        # % (memory pressure "some", 10 s avg) at or above this during a run -> memory-limited
MEM_LIMITED_SWAPIN_MB = 64    # or this much swapped back in during a run
LIMITS = ['EC-PROCHOT', 'THERMAL', 'VR-HOT', 'VR-TDC', 'OTHER/IccMax', 'PL1', 'PL2', 'MAX-TURBO']
LIMIT_CLASS = {'EC-PROCHOT': 'b-red', 'THERMAL': 'b-red', 'VR-HOT': 'b-purple', 'VR-TDC': 'b-purple',
               'OTHER/IccMax': 'b-purple', 'PL1': 'b-amber', 'PL2': 'b-amber', 'MAX-TURBO': 'b-blue'}
TEST_STRESS_SECS = os.environ.get('ZENBENCH_STRESS_SECS')     # tests only: overrides the stress duration

ANSI = re.compile(r'\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(\x07|\x1b\\)|\x1b[()][A-Z0-9]|\r')


def rd(path):
    PERF['file_reads'] += 1
    try:
        with open(SYS + path) as f:
            return f.read().strip()
    except OSError:
        return None


def rdi(path):
    v = rd(path)
    try:
        return int(v) if v is not None else None
    except ValueError:
        return None


def na(v, fmt='{}', unit=''):
    if v is None:
        return 'n/a'
    try:
        return fmt.format(v) + unit
    except (ValueError, TypeError):
        return 'n/a'


def kill_tree(pid, sig):
    """send sig to pid and all its descendants"""
    kids = {}
    for st in glob.glob('/proc/[0-9]*/stat'):
        try:
            with open(st) as f:
                s = f.read()
            p = s[s.rindex(')') + 2:].split()
            kids.setdefault(int(p[1]), []).append(int(st.split('/')[2]))
        except (OSError, ValueError, IndexError):
            pass
    todo, seen = [pid], []
    while todo:
        p = todo.pop()
        seen.append(p)
        todo.extend(kids.get(p, []))
    for p in seen:
        try:
            os.kill(p, sig)
        except OSError:
            pass

