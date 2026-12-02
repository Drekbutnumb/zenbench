"""Main window."""
import os, sys, re, json, csv, time, glob, shlex, signal, shutil, statistics
from collections import deque  # noqa: F401
from zb.ui import HAVE_CAIRO
from gi.repository import Gtk, Adw, Gio, GLib, Gdk, Vte, Pango
from zb.core.common import *  # noqa: F401,F403
from zb.core.config import *  # noqa: F401,F403
from zb.core.benchdefs import *  # noqa: F401,F403
from zb.core.parsers import *  # noqa: F401,F403
from zb.core.helper_client import HelperClient
from zb.ui.style import CSS
from zb.ui.graph import Graph, MemGraph
from zb.ui.widgets import group, kv_grid
from zb.perf import PERF, FastFile, install_label_hook, self_usage
import hashlib
from zb.core.store import Store
from zb.core.recorder import Recorder
from zb.core.config import Settings
from zb.ui.pages.sessions import SessionsPage, setup_dropdown, current_setup, new_setup_dialog
from zb.ui.pages.history import HistoryPage
from zb.ui.pages.control import ControlPage
from zb.ui.pages.ai import AiPage
from zb.ui.pages.sensors import SensorsPage
from zb.core.sensor_hub import SensorHub
from zb.ui.strip import Strip
from zb.ui.vitals import Vitals
from zb.ui import shell
from zb.ui.shell import Fold, SIDEBAR_ORDER
from zb.core.alerts import Alerts
from zb.core.zencool import ZenCool, MODES as ZC_MODES
from zb.core.zencool_rule import HeavyRule
from zb.ui import shell2, fmt
from zb.ui.shell2 import NavRail, group_box, seg, unparent
from zb.core.controllers import Controllers, Rules, FanPolicy, DEFAULT_SCENES, DEFAULT_RULES, DEFAULT_POLICY, describe

install_label_hook(Gtk)


PRESET_PL = {'90_75': (75, 90), '80_75': (75, 80), '90_65': (65, 90), '90_55': (55, 90), '90_45': (45, 90),
             '75_75': (75, 75), '65_65': (65, 65), '55_55': (55, 55), '45_45': (45, 45), '35_35': (35, 35),
             '90_75_t56': (75, 90), '90_75_t28': (75, 90)}


def preset_label(name):
    """sustained / burst, e.g. '75 / 90 W' (keys stay PL2_PL1)"""
    if name in PRESET_PL:
        a, b = PRESET_PL[name]
        tau = {'90_75_t56': ' · 56 s', '90_75_t28': ' · 28 s'}.get(name, '')
        return f'{a} / {b} W{tau}'
    return name


ERRMAP = [('charger is offline', 'the charger is unplugged (up to 25 / 35 W on battery)'),
          ('busy', 'the helper is busy; try again'), ('TCC offset is locked', 'locked by the BIOS'),
          ('not present', 'this kernel doesn\'t offer it'), ('owned by AI', 'managed by AI auto'),
          ('value not allowed', 'ZenBench sent something the helper doesn\'t accept. This is a bug.'),
          ('unknown profile', 'ZenBench sent something the helper doesn\'t accept. This is a bug.'),
          ('command not allowed', 'the installed helper is older than the app: run install.sh'),
          ('EC 0x37', 'the fan controller gave an unexpected answer; nothing was changed'),
          ('script timed out', 'your script didn\'t finish in 60 s'), ('cannot run script', 'your script couldn\'t be started'),
          ('helper not running', 'the helper isn\'t running')]


def reason(err):
    e = str(err or '')
    for k, v in ERRMAP:
        if k in e:
            return v
    if 'script exited with code' in e:
        return 'your script failed (code ' + e.rsplit(' ', 1)[-1] + ')'
    return e.replace('refused: ', '') or 'failed'


class Win(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title='ZenBench')
        self.set_default_size(1420, 860)
        shell2.load_assets()
        self.add_css_class('zb')
        self.theme_listeners = []
        self.theme = shell2.Theme(self)
        self.helper = HelperClient(self.on_helper_state)
        self.last = None              # latest processed sample
        self.prev_e = None            # (t, energy)
        self.log = None               # dict when logging
        self.bench = None             # dict when a benchmark runs
        self.closing = False
        self.power = None             # helper power_state (zones, override, ac)
        self.sample_sent = None       # monotonic time of the unanswered read_sample, if any
        self.mem_prev = None          # (t, vmstat counters) for rates
        self.oom0 = None              # kernel oom_kill counter at app start
        self.memtop_sent = None
        self.memtop_t = 0.0
        self.oomd_events = []
        self.app_start = time.strftime('%Y-%m-%d %H:%M:%S')
        self.pw_busy = False          # a power_profile request is in flight
        self.pw_msg = ''              # last action / error text
        self.hold_last = 0.0          # monotonic time of last hold re-apply
        self.hold_count = 0
        self.hold_fail = 0            # consecutive re-applies that did not stick
        self.hold_when = None
        # ---- data (Phase 1)
        self.settings = Settings(schedule=GLib.timeout_add)
        self.store = Store(DB_FILE)
        self.store.import_results_jsonl(RESULTS_DB)    # old results (idempotent; new lines only)
        self.recorder = Recorder(self.store, commit_s=self.settings.get('recording.commit_s'))
        self.setup_dds, self.setup_ids = [], [None]
        self.history = None
        self.sessions_page = None
        self.last_bench_sid = None
        self.helper_was_ready = False
        self.folds = {}
        # ---- controllers (Phase 4): one engine for buttons, scenes, rules, fan policy, undo
        self.ctrl = Controllers(self.actuate, self.ctrl_current,
                                on_event=lambda k, sev, t, d=None: self.recorder.event(k, sev, t, d))
        self.fan_mode_ui = {'fan1': None, 'fan2': None}
        self.policy = FanPolicy(self.settings.get('fans.policy') or DEFAULT_POLICY,
                                lambda fan, mode: self.fan(f'{fan}_{mode}', source='policy'))
        self.rules = Rules(self.ctrl, self.settings.get('rules') or [dict(r) for r in DEFAULT_RULES],
                           notify=lambda r, on: self.notify({'id': 'rule_' + r['id'], 'severity': 0,
                                                             'text': f"Rule {'on' if on else 'off'}: {r['name']}"}))

        # ---- header
        hb = Adw.HeaderBar()
        self.stack = Adw.ViewStack()
        for prop in ('vhomogeneous', 'hhomogeneous'):        # size to the visible page, not the largest one
            try:
                self.stack.set_property(prop, False)
            except TypeError:
                pass
        hb.add_css_class('zb-header')
        hb.set_title_widget(Gtk.Box())
        self.int_dd = Gtk.DropDown.new_from_strings(['Every 1 s', 'Every 2 s', 'Every 5 s', 'Auto'])
        self.int_dd.set_tooltip_text('Sample rate. Auto = 1 s while you look at ZenBench, log or benchmark; '
                                     '5 s and a lighter read when it is hidden.')
        hb.pack_end(self.int_dd)
        self.oh_lbl = Gtk.Label(label='ZB …')
        self.oh_lbl.add_css_class('k')
        self.oh_lbl.set_tooltip_text("ZenBench's own cost: CPU % of one core (window + root helper) and memory")
        hb.pack_end(shell.header_menu(self))

        # ---- sidebar
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        side.add_css_class('side')
        self.hbar = Gtk.Box(spacing=6)
        self.hlabel = Gtk.Label(xalign=0, hexpand=True, wrap=True)
        self.hbtn = Gtk.Button(label='Start helper')
        self.hbtn.connect('clicked', lambda *_: self.helper.start())
        self.hbar.append(self.hlabel)
        self.hbar.append(self.hbtn)
        side.append(self.hbar)

        g = self.fold('live', 'Live readings')
        row = Gtk.Box(spacing=10, homogeneous=True)
        self.big = {}
        for k, t in (('w', 'PACKAGE'), ('tc', 'CPU (EC)'), ('tb', 'BOARD (EC)')):
            b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            lt = Gtk.Label(label=t, xalign=0)
            lt.add_css_class('gtitle')
            lv = Gtk.Label(label='n/a', xalign=0)
            lv.add_css_class('big')
            b.append(lt)
            b.append(lv)
            row.append(b)
            self.big[k] = lv
        g.append(row)
        self.live = kv_grid(g, [('peff', 'P effective  med / max'), ('pact', 'P active     med / max'),
                                ('pmhz', 'P requested (scaling_cur_freq)'),
                                ('eeff', 'E effective  med / max'), ('eact', 'E active     med / max'),
                                ('emhz', 'E requested (scaling_cur_freq)'),
                                ('vid', 'Core voltage (VID, MSR 0x198)'), ('amps', 'Est. current (pkg W / V)'),
                                ('bat', 'Battery'), ('rpm', 'Fans  F1 / F2')])
        self.assist = Gtk.Label(xalign=0, wrap=True, visible=False, max_width_chars=40)
        self.assist.add_css_class('warnbar')
        g.append(self.assist)

        g = self.fold('memory', 'Memory')
        row = Gtk.Box(spacing=10, homogeneous=True)
        self.membig = {}
        for k, t in (('used', 'USED'), ('avail', 'AVAILABLE'), ('pct', 'OF TOTAL')):
            b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            lt = Gtk.Label(label=t, xalign=0)
            lt.add_css_class('gtitle')
            lv = Gtk.Label(label='n/a', xalign=0)
            lv.add_css_class('membig')
            b.append(lt)
            b.append(lv)
            row.append(b)
            self.membig[k] = lv
        g.append(row)
        self.mem_bar = Gtk.LevelBar(min_value=0, max_value=1)
        self.mem_bar.add_css_class('mem')
        for n in ('low', 'high', 'full'):
            self.mem_bar.remove_offset_value(n)
        g.append(self.mem_bar)
        self.memv = kv_grid(g, [('cache', 'Page cache (freeable)'), ('swap', 'Swap used'), ('swapio', 'Swap in / out'),
                                ('psi', 'Pressure some / full (10 s)'), ('majflt', 'Major page faults'),
                                ('commit', 'Committed (promised)'), ('oom', 'OOM kills (this session)')])
        self.mem_warn = Gtk.Label(xalign=0, wrap=True, visible=False, max_width_chars=40)
        self.mem_warn.add_css_class('warnbar')
        g.append(self.mem_warn)

        g = self.fold('limits', 'Limit reasons')
        fb = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=4, column_spacing=4, row_spacing=4)
        self.badges = {}
        for n in LIMITS:
            lab = Gtk.Label(label=n)
            lab.add_css_class('badge')
            lab.add_css_class(LIMIT_CLASS[n])
            fb.append(lab)
            self.badges[n] = lab
        g.append(fb)

        g = self.fold('power', 'Power limits')
        r = Gtk.Box(spacing=4, homogeneous=True)
        self.pw_btns = {}
        for name, label in (('script', 'Script (default)'), ('90_75', '90 / 75'), ('80_75', '80 / 75')):
            b = Gtk.Button(label=label)
            b.connect('clicked', lambda _b, n=name: self.set_profile(n, 'button'))
            b.add_css_class('seg')
            b.add_css_class('seg-auto')
            r.append(b)
            self.pw_btns[name] = b
        self.pw_btns['90_75'].set_tooltip_text('PL1 75 W, PL2 90 W, tau 448 s (charger only, this boot only)')
        self.pw_btns['80_75'].set_tooltip_text('PL1 75 W, PL2 80 W, tau 448 s (charger only, this boot only)')
        self.pw_btns['script'].set_tooltip_text('Run /usr/local/bin/power-profile-auto again and clear any override')
        g.append(r)
        self.hold_chk = Gtk.CheckButton(label='Hold override while ZenBench is open', active=True)
        self.hold_chk.connect('toggled', lambda *_: setattr(self, 'hold_fail', 0))
        g.append(self.hold_chk)
        self.pw_active = Gtk.Label(xalign=0, wrap=True, max_width_chars=40, wrap_mode=Pango.WrapMode.WORD_CHAR)
        self.pw_active.add_css_class('v')
        g.append(self.pw_active)
        self.pw_zones = Gtk.Label(xalign=0)
        self.pw_zones.add_css_class('table')
        g.append(self.pw_zones)
        self.pw_warn = Gtk.Label(xalign=0, wrap=True, visible=False, max_width_chars=40, wrap_mode=Pango.WrapMode.WORD_CHAR)
        self.pw_warn.add_css_class('warnbar')
        g.append(self.pw_warn)
        self.pw_info = Gtk.Label(xalign=0, wrap=True, max_width_chars=40, wrap_mode=Pango.WrapMode.WORD_CHAR)
        self.pw_info.add_css_class('k')
        g.append(self.pw_info)

        g = self.fold('status', 'Status')
        self.st = kv_grid(g, [('prof', 'Power profile'), ('thermald', 'thermald'), ('ac', 'AC adapter'),
                              ('batp', 'Battery'), ('fan', 'Fan mode')])
        r = Gtk.Box(spacing=6)
        lab = Gtk.Label(label='Charge limit', xalign=0, hexpand=True)
        lab.add_css_class('k')
        r.append(lab)
        self.chg_btns = {}
        for v in (80, 100):
            b = Gtk.ToggleButton(label=f'{v} %')
            b.connect('toggled', self.on_charge_toggle, v)
            r.append(b)
            self.chg_btns[v] = b
        self.chg_btns[100].set_group(self.chg_btns[80])
        self.chg_lbl = Gtk.Label(xalign=1)
        self.chg_lbl.add_css_class('v')
        r.append(self.chg_lbl)
        g.append(r)
        self.chg_sync = False

        g = self.fold('zencool', 'ZenCool')
        self.zc_state_lbl = Gtk.Label(xalign=0, wrap=True, label='ZenCool: starting…')
        self.zc_state_lbl.add_css_class('v')
        g.append(self.zc_state_lbl)
        r = Gtk.Box(spacing=4, homogeneous=True)
        self.zc_btns = {}
        for m, lab in (('AUTO', 'Auto'), ('QUIET', 'Quiet'), ('MAX', 'Max'), ('FIX', 'Fixed')):
            b = Gtk.Button(label=lab)
            b.add_css_class('seg')
            b.add_css_class('seg-auto')
            b.connect('clicked', lambda _b, m=m: self.zc_mode(m))
            r.append(b)
            self.zc_btns[m] = b
        g.append(r)
        fr = Gtk.Box(spacing=6)
        self.zc_fix = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 5)
        self.zc_fix.set_hexpand(True)
        self.zc_fix.set_value((self.settings.get('zencool.last') or {}).get('fix', 50))
        self.zc_fix.connect('value-changed', lambda *_: self.zc_fix_changed())
        self.zc_fix_lbl = Gtk.Label(label='', width_chars=5)
        self.zc_fix_lbl.add_css_class('v')
        fr.append(self.zc_fix)
        fr.append(self.zc_fix_lbl)
        self.zc_fix_row = fr
        g.append(fr)
        self.zc_probe_lbl = Gtk.Label(xalign=0, wrap=True)
        self.zc_probe_lbl.add_css_class('k')
        g.append(self.zc_probe_lbl)
        self.zc_heavy_lbl = Gtk.Label(xalign=0, wrap=True, visible=False)
        self.zc_heavy_lbl.add_css_class('okbar')
        g.append(self.zc_heavy_lbl)
        self.zc_alarm_lbl = Gtk.Label(xalign=0, wrap=True, visible=False)
        self.zc_alarm_lbl.add_css_class('warnbar')
        g.append(self.zc_alarm_lbl)

        g = self.fold('fans', 'Fans')
        fg = Gtk.Grid(column_spacing=6, row_spacing=4)
        self.fan_btns = {}
        for row, (tag, label) in enumerate((('fan', 'Both'), ('fan1', 'Fan 1'), ('fan2', 'Fan 2'))):
            lab = Gtk.Label(label=label, xalign=0, width_chars=6)
            lab.add_css_class('k')
            fg.attach(lab, 0, row, 1, 1)
            bf = Gtk.Button(label='Full speed', hexpand=True)
            bf.add_css_class('seg')
            bf.add_css_class('seg-full')
            bf.connect('clicked', lambda _b, t=tag: self.fan(f'{t}_full'))
            ba = Gtk.Button(label='Auto', hexpand=True)
            ba.add_css_class('seg')
            ba.add_css_class('seg-auto')
            ba.connect('clicked', lambda _b, t=tag: self.fan(f'{t}_auto'))
            fg.attach(bf, 1, row, 1, 1)
            fg.attach(ba, 2, row, 1, 1)
            self.fan_btns[tag] = (bf, ba)
        self.fan_full_btn, self.fan_auto_btn = self.fan_btns['fan']
        g.append(fg)
        self.fan_lbl = Gtk.Label(label='Fan: n/a', xalign=0)
        self.fan_lbl.add_css_class('v')
        g.append(self.fan_lbl)

        g = self.fold('logger', 'CSV logger')
        r = Gtk.Box(spacing=6, homogeneous=True)
        self.log_start = Gtk.Button(label='Start logging')
        self.log_start.add_css_class('suggested-action')
        self.log_start.connect('clicked', lambda *_: self.start_log())
        self.log_stop = Gtk.Button(label='Stop logging', sensitive=False)
        self.log_stop.connect('clicked', lambda *_: self.stop_log())
        r.append(self.log_start)
        r.append(self.log_stop)
        g.append(r)
        self.log_lbl = Gtk.Label(label='Not logging', xalign=0, wrap=True, wrap_mode=Pango.WrapMode.CHAR)
        self.log_lbl.add_css_class('k')
        g.append(self.log_lbl)

        g = self.fold('session', 'Session')
        self.side_sess_name = Gtk.Entry(placeholder_text='Session name')
        g.append(self.side_sess_name)
        r = Gtk.Box(spacing=4)
        self.side_sess_btn = Gtk.Button(label='Start session', hexpand=True)
        self.side_sess_btn.add_css_class('suggested-action')
        self.side_sess_btn.connect('clicked', lambda *_: self.side_session_toggle())
        r.append(self.side_sess_btn)
        self.side_mark = Gtk.Entry(placeholder_text='marker', width_chars=10)
        self.side_mark.connect('activate', lambda e: (self.recorder.marker(e.get_text() or 'marker'), e.set_text('')))
        r.append(self.side_mark)
        mb = Gtk.Button(label='Mark')
        mb.connect('clicked', lambda *_: (self.recorder.marker(self.side_mark.get_text() or 'marker'), self.side_mark.set_text('')))
        r.append(mb)
        g.append(r)
        self.side_events = Gtk.Label(xalign=0, wrap=True, max_width_chars=44, label='')
        self.side_events.add_css_class('k')
        g.append(self.side_events)
        self.side = side
        self.sidebar_extra = {}                        # later phases add folds: key -> Fold
        sside = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_width=True)
        sside.set_child(side)
        sside.set_size_request(370, -1)
        self.sside = sside

        # ---- benchmark page
        bp = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=10, margin_bottom=10,
                     margin_start=10, margin_end=10)
        self.cfg = load_cfg()
        r = Gtk.Box(spacing=6)
        self.bbtns = {}
        for k, label in (('cb3', 'Cinebench 3 min'), ('cb10', 'CB 10 min'), ('7zip', '7-Zip'),
                         ('geekbench', 'Geekbench'), ('blender', 'Blender')):
            btn = Gtk.Button(label=label)
            btn.connect('clicked', lambda _b, k=k: self.run_bench(k))
            r.append(btn)
            self.bbtns[k] = btn
        self.bbtns['cb3'].add_css_class('suggested-action')
        r.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL))
        self.stress_dd = Gtk.DropDown.new_from_strings(['3 min', '15 min', 'Custom'])
        self.stress_spin = Gtk.SpinButton.new_with_range(1, 240, 1)
        self.stress_spin.set_value(10)
        self.stress_spin.set_tooltip_text('minutes')
        self.stress_spin.set_visible(False)
        self.stress_dd.connect('notify::selected', lambda *_: self.stress_spin.set_visible(self.stress_dd.get_selected() == 2))
        btn = Gtk.Button(label='Stress')
        btn.connect('clicked', lambda *_: self.run_bench('stress'))
        self.bbtns['stress'] = btn
        for wdg in (btn, self.stress_dd, self.stress_spin):
            r.append(wdg)
        self.fan_chk = Gtk.CheckButton(label='Fan full', margin_start=6,
                                       tooltip_text='Fan full speed during the benchmark (always back to Auto after)')
        r.append(self.fan_chk)
        bp.append(r)
        r = Gtk.Box(spacing=6)
        r.append(Gtk.Label(label='Label'))
        self.run_label = Gtk.Entry(placeholder_text='ll120-80w', width_chars=12)
        r.append(self.run_label)
        r.append(Gtk.Label(label='Notes'))
        self.run_notes = Gtk.Entry(placeholder_text='pad on separate charger', hexpand=True, width_chars=10)
        r.append(self.run_notes)
        r.append(Gtk.Label(label='Setup'))
        r.append(setup_dropdown(self))
        nsb = Gtk.Button(icon_name='list-add-symbolic', tooltip_text='New setup…')
        nsb.connect('clicked', lambda *_: new_setup_dialog(self))
        r.append(nsb)
        pbtn = Gtk.Button(icon_name='folder-symbolic', tooltip_text='Benchmark paths')
        pbtn.connect('clicked', lambda *_: self.paths_dialog())
        r.append(pbtn)
        self.cancel_btn = Gtk.Button(label='Cancel', sensitive=False)
        self.cancel_btn.add_css_class('destructive-action')
        self.cancel_btn.connect('clicked', lambda *_: self.cancel_bench())
        r.append(self.cancel_btn)
        self.copy_btn = Gtk.Button(label='Copy output', tooltip_text='Copy the whole benchmark output (Ctrl+Shift+A selects all, Ctrl+Shift+C copies selection)')
        self.copy_btn.connect('clicked', lambda *_: self.copy_output())
        r.append(self.copy_btn)
        bp.append(r)
        self.result = Gtk.Label(label='Pick a benchmark.', xalign=0, wrap=True, selectable=True)
        self.result.add_css_class('result')
        bp.append(self.result)
        self.term = Vte.Terminal(vexpand=True, hexpand=True)
        try:
            _bg, _fg = Gdk.RGBA(), Gdk.RGBA()
            _bg.parse('#0f1318'); _fg.parse('#d5dde8')
            self.term.set_color_background(_bg)
            self.term.set_color_foreground(_fg)
        except Exception:
            pass
        self.term.set_scrollback_lines(20000)
        self.term.set_font(Pango.FontDescription.from_string('Monospace 10'))
        self.term.connect('child-exited', self.on_bench_exit)
        self.last_log = None
        # copy support: Ctrl+Shift+C / Ctrl+Shift+A / right-click menu
        keys = Gtk.EventControllerKey()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect('key-pressed', self.on_term_key)
        self.term.add_controller(keys)
        ag = Gio.SimpleActionGroup()
        for name, cb in (('copy', lambda *_: self.copy_selection()), ('selectall', lambda *_: self.term.select_all()),
                         ('copyall', lambda *_: self.copy_output())):
            a = Gio.SimpleAction.new(name, None)
            a.connect('activate', cb)
            ag.add_action(a)
        self.term.insert_action_group('term', ag)
        menu = Gio.Menu()
        menu.append('Copy selection   (Ctrl+Shift+C)', 'term.copy')
        menu.append('Select all   (Ctrl+Shift+A)', 'term.selectall')
        menu.append('Copy all output', 'term.copyall')
        self.term_menu = Gtk.PopoverMenu(menu_model=menu, has_arrow=False)
        self.term_menu.set_parent(self.term)
        rc = Gtk.GestureClick(button=3)
        rc.connect('pressed', self.on_term_rclick)
        self.term.add_controller(rc)
        frame = Gtk.Frame()
        frame.set_child(self.term)
        bp.append(frame)
        pages = {'bench': (bp, 'Benchmarks', 'media-playback-start-symbolic')}

        # ---- logger page
        lp = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=10, margin_bottom=10,
                     margin_start=10, margin_end=10)
        self.graph = Graph()
        r = Gtk.Box(spacing=8)
        self.png_btn = Gtk.Button(icon_name='zb-image-symbolic', tooltip_text='Save the graph as an image')
        self.png_btn.connect('clicked', lambda *_: self.save_graph())
        self.png_lbl = Gtk.Label(xalign=0, selectable=True, visible=False)      # keeps the path (toast shows it)
        self.gwin_dd = Gtk.DropDown.new_from_strings(['5 min', '15 min', '60 min'])
        self.gwin_dd.set_tooltip_text('Time shown')
        gw = self.settings.get('ui.graph_window_min')
        self.gwin_dd.set_selected({5: 0, 15: 1, 60: 2}.get(gw, 0))
        self.gwin_dd.connect('notify::selected', lambda *_: self.on_graph_window())
        r.append(self.gwin_dd)
        self.series_btns = {}

        from zb.ui.graph import PANES
        shown = self.settings.get('ui.graph_panes')
        for k, lab, *_ in PANES:
            b = Gtk.ToggleButton(label=lab, active=k in shown)
            b.add_css_class('series')
            b.connect('toggled', lambda *_: self.on_series())
            r.append(b)
            self.series_btns[k] = b
        r.append(Gtk.Box(hexpand=True))
        rb = Gtk.Button(icon_name='zb-reset-symbolic', tooltip_text='Reset min / max / avg')
        rb.connect('clicked', lambda *_: self.reset_minmax())
        r.append(rb)
        r.append(self.png_btn)
        r.append(self.png_lbl)
        lp.append(r)
        gf = Gtk.Box()
        gf.add_css_class('zb-card')
        gf.add_css_class('zb-graphcard')
        gf.append(self.graph)
        lp.append(gf)
        self.mm_lbl = Gtk.Label(xalign=0, label='')       # plain-text copy (tests, clipboard)
        self.mm_grid = Gtk.Grid(column_spacing=22, row_spacing=4, margin_top=4)
        self.mm_grid.add_css_class('mmgrid')
        self.mm_cells = {}
        for off in (0, 6):
            for c, h in enumerate(('', 'now', 'min', 'avg', 'max')):
                lab = Gtk.Label(label=h, xalign=1 if c else 0)
                lab.add_css_class('mmh')
                self.mm_grid.attach(lab, off + c, 0, 1, 1)
        self.mm_grid.attach(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL, margin_start=6, margin_end=6), 5, 0, 1, 5)
        for i, (k, title, _f) in enumerate(self.MM_KEYS):
            off, r = (0, i + 1) if i < 4 else (6, i - 3)
            lab = Gtk.Label(label=title, xalign=0)
            lab.add_css_class('mmk')
            lab.add_css_class(f'mm-{k}')
            self.mm_grid.attach(lab, off, r, 1, 1)
            self.mm_cells[k] = []
            for c in range(1, 5):
                v = Gtk.Label(label='–', xalign=1, width_chars=6)
                v.add_css_class('mmv')
                self.mm_grid.attach(v, off + c, r, 1, 1)
                self.mm_cells[k].append(v)
        self.reset_minmax()
        self.table = Gtk.Label(xalign=0, yalign=0, label='Start logging to fill the table.')
        self.table.add_css_class('table')
        ts = Gtk.ScrolledWindow(min_content_height=150, vexpand=False)
        ts.set_child(self.table)
        lstk = Gtk.Stack(vhomogeneous=False)
        lstk.add_titled(self.mm_grid, 'stats', 'Statistics')
        lstk.add_titled(ts, 'samples', 'Samples')
        lsw = Gtk.StackSwitcher(stack=lstk, halign=Gtk.Align.START)
        lsw.add_css_class('zb-seg')
        lp.append(lsw)
        lp.append(lstk)
        pages['log'] = (lp, 'Live', 'utilities-system-monitor-symbolic')

        # ---- compare page
        cp = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=10, margin_bottom=10,
                     margin_start=10, margin_end=10)
        r = Gtk.Box(spacing=8)
        r.append(Gtk.Label(label='Benchmark'))
        self.cmp_kind = Gtk.DropDown.new_from_strings(['-'])
        self.cmp_kind.connect('notify::selected', lambda *_: self.refresh_compare(keep_kind=True))
        r.append(self.cmp_kind)
        r.append(Gtk.Label(label='Baseline'))
        self.cmp_base = Gtk.DropDown.new_from_strings(['-'])
        self.cmp_base.connect('notify::selected', lambda *_: self.draw_compare())
        r.append(self.cmp_base)
        self.cmp_valid = Gtk.CheckButton(label='Hide invalid')
        self.cmp_valid.connect('toggled', lambda *_: self.refresh_compare(keep_kind=True))
        r.append(self.cmp_valid)
        cp.append(r)
        self.cmp_note = Gtk.Label(xalign=0, wrap=True)
        self.cmp_note.add_css_class('k')
        cp.append(self.cmp_note)
        self.cmp_grid = Gtk.Grid(column_spacing=0, row_spacing=0)
        cs = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
        cs.set_child(self.cmp_grid)
        cp.append(cs)
        self.history = HistoryPage(self, cp)
        pages['cmp'] = (self.history.widget, 'History', 'view-list-symbolic')

        # ---- memory page
        mp = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=10, margin_bottom=10,
                     margin_start=10, margin_end=10)
        self.mem_hw_lbl = Gtk.Label(xalign=0, wrap=True)
        self.mem_hw_lbl.add_css_class('v')
        mp.append(self.mem_hw_lbl)
        self.memgraph = MemGraph()
        gf2 = Gtk.Frame()
        gf2.set_child(self.memgraph)
        mp.append(gf2)
        hdr = Gtk.Label(label='TOP APPS BY REAL MEMORY (PSS = fair share of shared memory, refreshed every 5 s)', xalign=0)
        hdr.add_css_class('gtitle')
        mp.append(hdr)
        self.memtop_grid = Gtk.Grid()
        mp.append(self.memtop_grid)
        self.mem_gpu_lbl = Gtk.Label(xalign=0, wrap=True)
        self.mem_gpu_lbl.add_css_class('k')
        mp.append(self.mem_gpu_lbl)
        self.mem_oom_lbl = Gtk.Label(xalign=0, wrap=True, selectable=True)
        self.mem_oom_lbl.add_css_class('table')
        mp.append(self.mem_oom_lbl)
        msw = Gtk.ScrolledWindow(vexpand=True)
        msw.set_child(mp)
        pages['mem'] = (msw, 'Memory', 'drive-harddisk-symbolic')
        self.sessions_page = SessionsPage(self)
        pages['sess'] = (self.sessions_page.widget, 'Sessions', 'media-record-symbolic')
        self.control_page = ControlPage(self)
        pages['ctl'] = (self.control_page.widget, 'Control', 'zb-control-symbolic')
        self.ai_mode = 'manual'
        self.ai_status = None
        self.ai_page = AiPage(self)
        pages['ai'] = (self.ai_page.widget, 'AI', 'zb-ai-symbolic')
        self.lab_page = None
        self.lab_holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        pages['lab'] = (self.lab_holder, 'Mod Lab', 'zb-lab-symbolic')
        self.sensors = SensorHub()
        self.sens_pending = None
        self.sensors_page = SensorsPage(self)
        pages['sens'] = (self.sensors_page.widget, 'Sensors', 'zb-sensors-symbolic')
        self.pages = pages
        for name in shell2.PAGE_ORDER + [n for n in pages if n not in shell2.PAGE_ORDER]:
            if name in pages:
                w_, title, icon = pages[name]
                self.stack.add_titled_with_icon(w_, name, title, icon)
        self.cmp_kinds, self.cmp_rows = [], []
        self.refresh_compare()

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.append(hb)
        self.strip = Strip(self)
        st = self.strip
        for wdg in (st.rec, st.items['preset'], st.items['bat'], st.pins):
            st.box.remove(wdg)
            hb.pack_start(wdg)
        for wdg in (st.bell,):
            st.box.remove(wdg)
        hb.pack_end(self.oh_lbl)
        hb.pack_end(st.bell)
        self.oh_lbl.add_css_class('chip')
        self.oh_lbl.add_css_class('zb-muted')
        st.rec.add_css_class('zb-chip')
        st.rec.set_label('Record')
        for k in ('preset', 'bat'):
            st.items[k].add_css_class('zb-chip')
        self.vitals = Vitals(self)
        box.append(self.vitals.box)
        body = Gtk.Box()
        self.nav = NavRail(self)
        body.append(self.nav.box)
        self.split = Adw.OverlaySplitView(min_sidebar_width=328, max_sidebar_width=328, sidebar_width_fraction=0.25,
                                          vexpand=True, hexpand=True)
        self.build_dock()
        self.split.set_sidebar(self.dock_scroll)
        self.split.set_content(self.stack)
        self.split.set_show_sidebar(self.settings.get('ui.sidebar_visible'))
        body.append(self.split)
        box.append(body)
        try:
            bp = Adw.Breakpoint.new(Adw.BreakpointCondition.parse('max-width: 1100sp'))
            bp.add_setter(self.split, 'collapsed', True)
            bp.connect('apply', lambda *_: (self.add_css_class('narrow'), self.split.set_show_sidebar(False)))
            bp.connect('unapply', lambda *_: (self.remove_css_class('narrow'),
                                              self.split.set_show_sidebar(self.settings.get('ui.sidebar_visible'))))
            self.add_breakpoint(bp)
        except (AttributeError, TypeError, GLib.Error):
            pass
        self.toasts = Adw.ToastOverlay()
        self.toasts.set_child(box)
        self.set_content(self.toasts)
        shell.install_shortcuts(self)
        shell.apply_theme(self.settings)
        self.alerts = Alerts()
        self.recorder.listeners.append(self.on_event)
        GLib.timeout_add_seconds(60, self.maintenance)
        if self.store.fallback:
            GLib.idle_add(lambda: (self.toast(self.store.fallback), False)[1])
        self.connect('close-request', self.on_close)

        self.on_helper_state()
        self.helper.start()
        self.zencool = ZenCool(self.settings, on_change=self.zc_changed,
                               on_event=lambda k, sev, t, d=None: self.recorder.event(k, sev, t, d))
        self.zc_rule = HeavyRule(self.settings.get('zencool.heavy_w'))
        self.zencool.listeners.append(lambda m: self.ui_visible() and self.zc_changed())
        self.zc_heavy = False
        self.zc_fix_src = None
        self.zencool.start()
        self.zc_changed()
        iv = self.cfg.get('interval')
        self.interval = {'1': 1, '2': 2, '5': 5}.get(iv, 0)                # 0 = Auto
        self.int_dd.set_selected([1, 2, 5, 0].index(self.interval))
        self.int_dd.connect('notify::selected', self.on_interval)
        self.sample_src = None
        self.next_status = 0.0
        self.oh_prev = None
        self.zb_brain = False
        self.tab_save_src = None
        self.arm_sample(1000)
        self.on_graph_window()
        self.graph.panes = list(self.settings.get('ui.graph_panes'))
        self.connect('map', self.wake_sample)
        tab = os.environ.get('ZENBENCH_START_TAB') or self.cfg.get('tab')
        if tab in self.pages:
            self.stack.set_visible_child_name(tab)
        self.stack.connect('notify::visible-child', self.on_tab)
        GLib.idle_add(lambda: (self.on_tab(), False)[1])     # the start page gets its first-show work too

        def first_run():
            from zb.ui import onboarding
            onboarding.maybe_show(self)
            return False
        GLib.timeout_add(400, first_run)
        self.ppd = None
        GLib.idle_add(self.init_ppd)
        self.tick_status()

    # ---------------- helper state
    def on_helper_state(self):
        h = self.helper
        ok = h.ready
        self.hlabel.set_text('Helper running' if ok else
                             ('The helper isn\'t running. Temperatures, fans and limits are unavailable.'
                              if h.state != 'waiting for password...' else 'Waiting for your password…'))
        self.hbar.set_css_classes(['okbar'] if ok else ['warnbar'])
        self.hbar.set_visible(not ok)                  # running = nothing to say; problems also go to the warning lane
        self.hbtn.set_visible(not ok and h.proc is None)
        for bf, ba in self.fan_btns.values():
            bf.set_sensitive(ok)
            ba.set_sensitive(ok)
        for b in self.pw_btns.values():
            b.set_sensitive(ok)
        if not ok:
            self.power = None
            self.update_power_ui()
        elif not getattr(self, 'hw_info', None):
            self.helper.request('info', self.on_info)
        if hasattr(self, 'vitals'):
            self.vitals.update_lane()

    def on_info(self, msg):
        if msg and msg.get('ok'):
            self.hw_info = msg
            self.helper.request('brain_get', self.on_brain)
            tj, off = msg.get('tjmax'), msg.get('tcc_offset')
            self.trip_c = (tj - (off or 0)) if tj else None

    def sens_tick(self, force=False):
        """Sensors: read only open categories while the page is shown, and pinned sensors while the window is shown.
        Nothing at all otherwise (0 read_sensors)."""
        vis = self.ui_visible()
        page = vis and self.stack.get_visible_child_name() == 'sens'
        pins = (self.settings.get('sensors.pinned') or [])[:4] if vis else []
        cats = list(self.sensors_page.open_cats()) if page else []
        for c in self.sensors.cats_for_ids(pins):
            if c not in cats:
                cats.append(c)
        if not cats:
            return
        now = time.monotonic()
        due = cats if force else self.sensors.due(cats, now)
        if not due:
            return
        if self.sens_pending and now - self.sens_pending < 10:
            return
        groups = self.sensors.groups_for(due)
        s = self.last or {}

        def done(m):
            self.sens_pending = None
            g = (m or {}).get('groups') if m and m.get('ok') else {}
            try:
                self.sensors.update(due, s, g, self.power)
            except Exception as e:
                self.log_error('sensors', e)
            if page and self.stack.get_visible_child_name() == 'sens':
                self.sensors_page.refresh()
        if groups and self.helper.ready:
            self.sens_pending = now
            PERF['read_sensors'] = PERF.get('read_sensors', 0) + 1
            self.helper.request('read_sensors', done, groups=groups)
        else:
            done(None)

    def on_brain(self, m):
        if m and m.get('ok'):
            self.ai_mode = (m.get('config') or {}).get('mode', 'manual')
            self.ai_page.refresh_mode()

    def ai_chip_text(self):
        if getattr(self, 'exploring', False):
            return 'AI calibrating'
        o = (self.power or {}).get('override')
        if self.ai_mode == 'manual' or not self.ai_status:
            if o:
                t = o.get('target') or {}
                return fmt.limits(t.get('pl1'), t.get('pl2')) + (' · hold' if self.hold_chk.get_active() else '')
            z = ((self.power or {}).get('zones') or {}).get('mmio') or {}
            return 'Script · ' + fmt.limits(z.get('pl1'), z.get('pl2'))
        st = self.ai_status
        job = {'sustained_multi': 'steady all-core', 'sustained_few': 'steady few-core', 'bursty': 'bursts', 'idle': 'idle',
               'light': 'light'}.get((st.get('job') or [None])[0], 'learning')
        if st.get('state') in ('failsafe', 'contested'):
            return 'AI stopped'
        if st.get('state') == 'standby_battery':
            return 'AI standby (battery)'
        if self.ai_mode == 'ai':
            return f"AI auto · {job} · " + ('profile' if (st.get('active') or [''])[0] == 'profile' else 'your script')
        return f'AI · {job} · ' + ('applied by you' if o else 'your script')

    @property
    def ai_auto_chip(self):
        st = self.ai_status or {}
        if self.ai_mode == 'ai' and (st.get('why') or [None])[0] == 'wait_steady' and st.get('left'):
            return f"AI: switching in {fmt.duration(st['left'])}"
        return None

    def run_learn(self, minutes):
        """observe-only learning run: steady built-in load; the AI learns while it runs"""
        if self.bench:
            self.toast('A benchmark is running.')
            return
        self.run_bench('learn', secs=minutes * 60)

    def active_alerts(self):
        A = getattr(self, 'alerts', None)
        if not A:
            return []
        on = {k for k, st in A.state.items() if st['fired'] and st['cleared'] is None}
        seen, out = set(), []
        for a in A.history[::-1]:
            if a['id'] in on and a['id'] not in seen:
                seen.add(a['id'])
                out.append(a)
        return out

    # ---------------- sampling (1 s)
    # ---------------- the one tick: sample, status, overhead
    def busy(self):
        """something is being recorded or measured -> full detail, 1 s"""
        return bool(self.log or self.bench or (self.lab_page and self.lab_page.busy()) or getattr(self, 'exploring', False))

    def sample_period(self):
        if self.interval:
            return self.interval
        return 1 if (self.busy() or self.ui_visible()) else 5

    def wake_sample(self, *_):
        """Auto rate: something started (log, bench, window shown) -> sample soon instead of in 5 s"""
        if not self.interval and not self.closing:
            self.arm_sample(300)

    def arm_sample(self, ms):
        if self.sample_src:
            GLib.source_remove(self.sample_src)
        self.sample_src = GLib.timeout_add(ms, self.tick_sample)

    def tick_sample(self):
        self.sample_src = None
        if self.closing:
            return False
        PERF['ticks'] += 1
        self.arm_sample(int(self.sample_period() * 1000))
        vis = self.ui_visible()
        now = time.monotonic()
        if vis and now >= self.next_status:
            self.next_status = now + 2.0
            self.tick_status()
        if PERF['ticks'] % 5 == 0:
            self.check_foreign()
            if vis:
                self.update_overhead()
        if self.sample_sent is not None and self.helper.ready:
            waited = now - self.sample_sent
            if waited < 15:
                if waited > 3:
                    self.hlabel.set_text(f'The helper is slow to answer ({waited:.0f} s).')
                return False                       # previous read_sample still unanswered: don't pile up
            self.hlabel.set_text('The helper hasn\'t answered for 15 s. Trying again.')
        self.sample_sent = now
        PERF['helper_requests'] += 1
        self.sample_level = 'full' if (vis or self.busy()) else 'min'
        extra = {}
        if getattr(self, 'ai_mode', 'manual') != 'manual':
            extra['ai'] = 'full' if (vis and self.stack.get_visible_child_name() == 'ai') else 'min'
        zc = (self.last or {}).get('zc') or {}
        if zc.get('connected') and zc.get('duty') is not None:
            extra['zc'] = {'duty': zc['duty']}
        self.helper.request('read_sample', self.on_sample, level=self.sample_level, **extra)
        return False

    def update_overhead(self):
        cpu, rss = self_usage()
        hcpu, hrss = self_usage(self.helper.pid) if self.helper.pid else (None, None)
        now = time.monotonic()
        tot = (cpu or 0) + (hcpu or 0)
        if self.oh_prev:
            dt = now - self.oh_prev[0]
            pct = 100.0 * (tot - self.oh_prev[1]) / dt if dt > 0 else 0
            self.oh_lbl.set_text(f'ZB {pct:.1f}% · {(rss or 0) + (hrss or 0):.0f} MB')
        self.oh_prev = (now, tot)

    def check_foreign(self):
        """another power-limit controller (zenbrain) is running -> warn and pause Hold"""
        try:
            age = time.time() - os.stat('/run/zenbrain/status.json').st_mtime
        except OSError:
            age = None
        self.zb_brain = age is not None and age < 10

    def fast_reads(self, full):
        """one pass over the per-CPU frequency files (kept open) + battery. Hidden & idle: battery only."""
        if not hasattr(self, '_ff'):
            def cpus(t):
                out = []
                for part in (rd(f'/sys/devices/{t}/cpus') or '').split(','):
                    if '-' in part:
                        a, b = part.split('-')
                        out += range(int(a), int(b) + 1)
                    elif part.strip().isdigit():
                        out.append(int(part))
                return set(out)
            self._pcpus, self._ecpus = cpus('cpu_core'), cpus('cpu_atom')
            self._ff = {}
            for f in glob.glob(SYS + '/sys/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_cur_freq'):
                c = int(re.search(r'/cpu(\d+)/cpufreq', f).group(1))
                self._ff[c] = FastFile(f)
            bats = sorted(glob.glob(SYS + '/sys/class/power_supply/BAT*'))
            self._bat = {k: FastFile(f'{bats[0]}/{k}') for k in ('status', 'capacity', 'power_now',
                                                                  'voltage_now', 'current_now')} if bats else None
        mhz = pm = em = None
        if full:
            pv, ev = [], []
            for c, ff in self._ff.items():
                t = ff.read(32)
                try:
                    v = int(t) / 1000.0
                except (TypeError, ValueError):
                    continue
                mhz = v if mhz is None or v > mhz else mhz
                (pv if c in self._pcpus else ev if c in self._ecpus else []).append(v)
            pm = statistics.median(pv) if pv else None
            em = statistics.median(ev) if ev else None
        bst = bw = bpct = None
        if self._bat:
            def gi(k):
                try:
                    return int(self._bat[k].read(32))
                except (TypeError, ValueError):
                    return None
            bst = (self._bat['status'].read(32) or '').strip() or None
            bpct = gi('capacity')
            p = gi('power_now')
            if p is None:
                v, c = gi('voltage_now'), gi('current_now')
                p = abs(v * c) // 1000000 if v is not None and c is not None else None
            bw = abs(p) / 1e6 if p is not None else None
        return mhz, pm, em, bst, bw, bpct

    def pe_clocks(self):
        """median MHz of P-cores (cpu_core) and E-cores (cpu_atom)"""
        if not hasattr(self, '_pe'):
            def cpus(t):
                out = []
                for part in (rd(f'/sys/devices/{t}/cpus') or '').split(','):
                    if '-' in part:
                        a, b = part.split('-')
                        out += range(int(a), int(b) + 1)
                    elif part.strip().isdigit():
                        out.append(int(part))
                return out
            self._pe = (cpus('cpu_core'), cpus('cpu_atom'))
        res = []
        for lst in self._pe:
            v = [x / 1000.0 for x in (rdi(f'/sys/devices/system/cpu/cpu{c}/cpufreq/scaling_cur_freq') for c in lst) if x]
            res.append(statistics.median(v) if v else None)
        return res

    def user_reads(self):
        mhz = None
        for f in glob.glob(SYS + '/sys/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_cur_freq'):
            try:
                with open(f) as fh:
                    v = int(fh.read()) / 1000.0
                mhz = v if mhz is None or v > mhz else mhz
            except (OSError, ValueError):
                pass
        bst = bw = bpct = None
        for b in sorted(glob.glob(SYS + '/sys/class/power_supply/BAT*')):
            b = b[len(SYS):]
            bst = rd(b + '/status')
            bpct = rdi(b + '/capacity')
            p = rdi(b + '/power_now')
            if p is None:
                v, c = rdi(b + '/voltage_now'), rdi(b + '/current_now')
                p = abs(v * c) // 1000000 if v is not None and c is not None else None
            bw = abs(p) / 1e6 if p is not None else None
            break
        return mhz, bst, bw, bpct

    def on_sample(self, msg):
        self.sample_sent = None
        if self.helper.ready and self.hlabel.get_text().startswith('The helper is slow'):
            self.on_helper_state()
        d = (msg or {}).get('data') if msg and msg.get('ok') else None
        if d and d.get('ai'):
            self.ai_status = d['ai']
            self.ai_mode = d['ai'].get('mode', self.ai_mode)
        if d is not None:
            ex = (d.get('ai') or {}).get('explore')
            try:
                self.ai_page.calib.tick(ex)
                if self.ui_visible() and self.stack.get_visible_child_name() == 'ai':
                    self.ai_page.calib.update(ex)
            except Exception as e_:
                self.log_error('calibration', e_)
            exploring = bool(ex and ex.get('state') in ('soak', 'test', 'recharge'))
            if exploring != getattr(self, 'exploring', False):
                self.nav.dot('ai', 'accent' if exploring else None)
            self.exploring = exploring
        full = getattr(self, 'sample_level', 'full') == 'full'
        mhz, pm, em, bst, bw, bpct = self.fast_reads(full)
        mem = self.read_mem(full)
        s = {'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'w': None, 'mhz': mhz, 'tc': None, 'tb': None,
             'p_mhz': pm, 'e_mhz': em, 'vcore': None, 'amps': None, 'assist': None, 'mem': mem,
             'bst': bst, 'bw': bw, 'bpct': bpct, 'rpm': None, 'fan': None, 'limits': None, 'raw': None,
             'f2rpm': None, 'f2mode': None, 'peff': None, 'pefx': None, 'pact': None, 'pacx': None,
             'eeff': None, 'eefx': None, 'eact': None, 'eacx': None,
             'pl1': None, 'pl2': None, 'tau': None}
        if d:
            e, t = d.get('energy_uj'), d.get('t')
            if e is not None and t is not None:
                if self.prev_e:
                    dt = t - self.prev_e[0]
                    de = e - self.prev_e[1]
                    if de < 0:
                        rng = d.get('energy_range_uj')
                        de += (rng + 1) if rng else (1 << 40)
                    if dt > 0.2:
                        s['w'] = de / dt / 1e6
                self.prev_e = (t, e)
            ck = d.get('clk') or {}
            s.update(f2rpm=d.get('fan2_rpm'), f2mode=d.get('fan2_mode'),
                     peff=ck.get('p_eff_med'), pefx=ck.get('p_eff_max'), pact=ck.get('p_act_med'), pacx=ck.get('p_act_max'),
                     eeff=ck.get('e_eff_med'), eefx=ck.get('e_eff_max'), eact=ck.get('e_act_med'), eacx=ck.get('e_act_max'))
            f1 = d.get('fan1_rpm_ec')
            s.update(tc=d.get('cpu_temp'), tb=d.get('board_temp'), rpm=f1 if f1 is not None else d.get('fan_rpm'),
                     fan=d.get('pwm1_enable'),
                     limits=d.get('limits'), raw=d.get('msr_64f'), pl1=d.get('pl1_w'), pl2=d.get('pl2_w'),
                     tau=d.get('tau_s'))
            self.power = d.get('power')
            s['vcore'] = d.get('vcore')
            if s['vcore'] and s['w'] is not None:
                s['amps'] = s['w'] / s['vcore']
        else:
            self.prev_e = None
            self.power = None
        s['zones'] = (self.power or {}).get('zones')
        s['override'] = ((self.power or {}).get('override') or {}).get('label')
        if getattr(self, 'zencool', None):
            s['zc'] = self.zencool.snapshot()
            self.zc_sample(s)
        self.last = s
        self.power_logic()
        ac = (self.power or {}).get('ac_online')
        if ac is None:
            ac = self.ac_online()
        if ac and s['bst'] == 'Discharging':
            s['assist'] = s['bw']
        self.recorder.push(s, ac, helper_ok=self.helper.ready)
        zc_ = s.get('zc') or {}
        zt = [x for x in (zc_.get('t') or []) if isinstance(x, (int, float))]
        self.graph.push(s['w'], s['tc'], s['tb'], s['vcore'], s['p_mhz'], em=s.get('e_mhz'), f1=s.get('rpm'),
                        f2=s.get('f2rpm'), zr=zc_.get('rpm') if zc_.get('connected') else None, zt=max(zt) if zt else None,
                        ram=(mem or {}).get('used'))                       # data always kept, drawn only if shown
        z_ = (s.get('zones') or {}).get('mmio') or {}
        tcc_ = (self.power or {}).get('tcc') or {}
        self.graph.refs = {'pl1': z_.get('pl1'), 'pl2': z_.get('pl2'), 'ram_total': (mem or {}).get('total'),
                           'trip': (tcc_['tjmax'] - (tcc_.get('offset') or 0)) if tcc_.get('tjmax') else None}
        self.memgraph.push(mem)
        if self.log:
            self.log_row(s)
        if self.bench:
            self.bench['samples'].append(s)
        if self.helper.ready and self.stack.get_visible_child_name() == 'mem' and self.ui_visible() and \
                time.monotonic() - self.memtop_t >= 5 and self.memtop_sent is None:
            self.memtop_t = self.memtop_sent = time.monotonic()      # per-app scan only while the Memory tab is open
            self.helper.request('mem_top', self.on_memtop)
        elif self.memtop_sent and time.monotonic() - self.memtop_sent > 30:
            self.memtop_sent = None
        self.feed_minmax(s)
        self.feed_alerts(s)
        self.sens_tick()
        if self.lab_page:
            try:
                self.lab_page.tick(s, ac, self.helper.ready)
            except Exception as e:
                self.log_error('lab', e)
        ctx = {'ac': ac, 'bench': bool(self.bench), 'session': bool(self.sessions_page and self.sessions_page.sid),
               'tcc_offset': ((self.power or {}).get('tcc') or {}).get('offset')}
        try:
            self.policy.suspended = bool(self.bench and self.bench.get('fan'))
            self.policy.feed(s, ctx)
            self.rules.feed(s, ctx)
        except Exception as e:                       # automation never breaks the sample
            self.log_error('automation', e)
        if not self.ui_visible():
            return                                     # minimized / hidden: collect + log, skip all redraws
        self.strip.update(s)
        self.vitals.update(s)
        self.update_fold_summaries(s)
        if self.stack.get_visible_child_name() == 'log':
            self.update_minmax_ui()
        if self.sessions_page and self.stack.get_visible_child_name() == 'sess':
            self.sessions_page.refresh()
        if self.stack.get_visible_child_name() == 'ctl':
            self.control_page.refresh()
        if self.stack.get_visible_child_name() == 'ai':
            self.ai_page.refresh()
        self.update_power_ui()
        # live widgets
        self.big['w'].set_text(na(s['w'], '{:.1f}', ' W'))
        self.big['tc'].set_text(na(s['tc'], '{}', ' °C'))
        self.big['tb'].set_text(na(s['tb'], '{}', ' °C'))
        for k in ('tc', 'tb'):
            (self.big[k].add_css_class if (s[k] or 0) >= 90 else self.big[k].remove_css_class)('hot')
        self.live['pmhz'].set_text(na(s['p_mhz'], '{:.0f}', ' MHz'))
        self.live['emhz'].set_text(na(s['e_mhz'], '{:.0f}', ' MHz'))
        for k, a, b in (('peff', 'peff', 'pefx'), ('pact', 'pact', 'pacx'), ('eeff', 'eeff', 'eefx'), ('eact', 'eact', 'eacx')):
            self.live[k].set_text(f"{na(s[a], '{:.0f}')} / {na(s[b], '{:.0f}')} MHz")
        self.live['vid'].set_text(na(s['vcore'], '{:.3f}', ' V'))
        self.live['amps'].set_text(na(s['amps'], '{:.1f}', ' A'))
        if s['assist'] is not None:
            self.assist.set_text(f"The charger can't keep up: the battery is supplying {na(s['bw'], '{:.1f}', ' W')}. "
                                 f"The EC may throttle the CPU.")
            self.assist.set_visible(True)
        else:
            self.assist.set_visible(False)
        self.live['bat'].set_text(f"{s['bst'] or 'n/a'}  {na(s['bw'], '{:.1f}', ' W')}")
        self.live['rpm'].set_text(f"{na(s['rpm'], '{}')} / {na(s['f2rpm'], '{}')} RPM")
        lim = s['limits']
        for n, lab in self.badges.items():
            on = bool(lim and lim.get(n))
            (lab.add_css_class if on else lab.remove_css_class)('on')
            (lab.remove_css_class if lim else lab.add_css_class)('na')
            lab.set_tooltip_text('n/a (helper not running)' if lim is None else ('ACTIVE now' if on else 'inactive'))
        self.update_fan_label(s['fan'], s['f2mode'], s['rpm'], s['f2rpm'])
        self.update_mem_ui(mem)

    def update_fan_label(self, mode, f2mode=None, r1=None, r2=None):
        m1 = {0: 'full', 2: 'auto', 1: 'manual'}.get(mode)
        if m1 and f2mode and m1 == f2mode:
            txt = f'Both {m1}'
        elif m1 or f2mode:
            txt = f"Fan 1 {m1 or '—'}, Fan 2 {f2mode or '—'}"
        else:
            txt = 'Fans unknown'
        pol = [f for f in ('fan1', 'fan2') if self.policy.active.get(f)]
        if pol:
            txt += ' · policy ' + ', '.join(f.replace('fan', 'Fan ') for f in pol)
        self.fan_lbl.set_text(f"{txt} · {fmt.rpm(r1).replace(' rpm', '')} / {fmt.rpm(r2)}")
        if hasattr(self, 'fan_rpm_lbls'):
            self.fan_rpm_lbls['fan1'].set_text(fmt.rpm(r1))
            self.fan_rpm_lbls['fan2'].set_text(fmt.rpm(r2))
            for f in ('fan1', 'fan2'):
                (self.fan_policy_btns[f].add_css_class if self.policy.active.get(f) else
                 self.fan_policy_btns[f].remove_css_class)('on')
        states = {'fan1': m1, 'fan2': f2mode, 'fan': m1 if m1 == f2mode else None}
        for tag, (bf, ba) in self.fan_btns.items():
            st_ = states.get(tag)
            (bf.add_css_class if st_ == 'full' else bf.remove_css_class)('seg-on')
            (ba.add_css_class if st_ == 'auto' else ba.remove_css_class)('seg-on')
        self.st['fan'].set_text(txt)

    # ---------------- status (2 s)
    def ui_visible(self):
        """False while the window is minimized / suspended (nothing on screen to update)"""
        if not self.get_mapped():
            return False
        surf = self.get_surface()
        try:
            st = surf.get_state()
        except AttributeError:
            return True
        for flag in ('MINIMIZED', 'SUSPENDED'):
            f = getattr(Gdk.ToplevelState, flag, None)
            if f is not None and st & f:
                return False
        return True

    def on_interval(self, *_):
        self.interval = [1, 2, 5, 0][self.int_dd.get_selected()]
        self.arm_sample(int(self.sample_period() * 1000))
        self.cfg['interval'] = str(self.interval) if self.interval else 'auto'
        try:
            save_cfg(self.cfg)
            PERF['config_writes'] += 1
        except OSError:
            pass

    def on_tab(self, *_):
        name = self.stack.get_visible_child_name()
        if getattr(self, 'nav', None):
            self.nav.sync(name)
        if name == 'cmp' and self.history and not self.history.loaded:
            self.history.reload()
        if name == 'sess' and self.sessions_page:
            self.sessions_page.refresh(force=True)
        if name == 'ctl':
            self.control_page.on_section()
        if name == 'sens':
            self.sens_tick(force=True)
        if name == 'lab':
            if self.lab_page is None:
                from zb.ui.pages.lab import LabPage
                self.lab_page = LabPage(self)
                self.lab_holder.append(self.lab_page.widget)
            else:
                self.lab_page.refresh_lists()
        if name == 'mem':
            self.memtop_t = 0.0                        # refresh the per-app list right away
        self.cfg['tab'] = name
        if self.tab_save_src:
            GLib.source_remove(self.tab_save_src)

        def save():
            self.tab_save_src = None
            try:
                save_cfg(self.cfg)
                PERF['config_writes'] += 1
            except OSError:
                pass
            return False
        self.tab_save_src = GLib.timeout_add(2000, save)    # many quick switches -> one write

    def init_ppd(self):
        """power-profiles-daemon over D-Bus: the profile is pushed to us, no polling, no subprocess"""
        for name, path in (('org.freedesktop.UPower.PowerProfiles', '/org/freedesktop/UPower/PowerProfiles'),
                           ('net.hadess.PowerProfiles', '/net/hadess/PowerProfiles')):
            try:
                p = Gio.DBusProxy.new_for_bus_sync(Gio.BusType.SYSTEM, Gio.DBusProxyFlags.DO_NOT_AUTO_START, None,
                                                   name, path, name, None)
            except GLib.Error:
                continue
            if p.get_cached_property('ActiveProfile') is not None:
                self.ppd = p
                p.connect('g-properties-changed', lambda *_: self.show_ppd())
                self.show_ppd()
                return False
        return False

    def show_ppd(self):
        v = self.ppd.get_cached_property('ActiveProfile') if self.ppd else None
        self.st['prof'].set_text(v.unpack() if v is not None else 'n/a')

    def tick_status(self):
        """every 2 s, only while visible (called from tick_sample)"""
        if self.closing:
            return False
        self.status_n = getattr(self, 'status_n', 0) + 1
        if not self.ui_visible():
            return False
        ac = self.ac_online()
        lim = None
        for b in sorted(glob.glob(SYS + '/sys/class/power_supply/BAT*')):
            lim = rdi(b[len(SYS):] + '/charge_control_end_threshold')
            break
        self.chg_lbl.set_text(na(lim, '{}', ' %'))
        self.chg_sync = True
        for v, b in self.chg_btns.items():
            b.set_active(lim == v)
            b.set_sensitive(self.helper.ready and lim is not None)
        self.chg_sync = False
        self.st['ac'].set_text('n/a' if ac is None else ('online' if ac else 'offline'))
        L = self.last or {}
        bst, bpct = L.get('bst'), L.get('bpct')
        self.st['batp'].set_text(na(bpct, '{}', ' %') + (f'  ({bst})' if bst else ''))
        n = self.status_n
        if self.ppd is None and n % 15 == 1:           # no D-Bus: fall back to the CLI every 30 s
            self.run_async(['powerprofilesctl', 'get'], lambda out: self.st['prof'].set_text(out or 'n/a'))
        mw = self.mem_warn.get_visible()
        if n % (5 if mw else 30) == 1:                 # systemd-oomd kills: every 60 s, every 10 s under memory warning
            self.run_async(['journalctl', '-u', 'systemd-oomd', '--since', self.app_start, '-o', 'short', '--no-pager', '-q'],
                           self.on_oomd)
        if n % 15 != 1:                                # thermald state: every 30 s
            return False
        cg = '/sys/fs/cgroup/system.slice'
        if os.path.isdir(cg):                          # no process spawn: the service's cgroup tells us
            try:
                with open(cg + '/thermald.service/cgroup.procs') as f:
                    act = bool(f.read().strip())
            except OSError:
                act = False
            self.st['thermald'].set_text('active' if act else 'inactive')
        else:
            self.run_async(['systemctl', 'is-active', 'thermald'], lambda out: self.st['thermald'].set_text(out or 'n/a'))
        return False

    def ac_online(self):
        if not hasattr(self, '_mains'):
            self._mains = [p[len(SYS):] for p in glob.glob(SYS + '/sys/class/power_supply/*')
                           if rd(p[len(SYS):] + '/type') == 'Mains']
        ac = None
        for p in self._mains:
            ac = bool(ac) or rd(p + '/online') == '1'
        return ac

    def on_charge_toggle(self, btn, value):
        if self.chg_sync or not btn.get_active():
            return

        def done(msg):
            self.chg_lbl.set_text(f"{msg['value']} %" if msg and msg.get('ok') else
                                  f"failed: {(msg or {}).get('error') or 'helper not running'}")
            GLib.timeout_add(300, lambda: (self.tick_status(), False)[1])
        self.helper.request('charge_limit', done, value=80 if value == 80 else 100)

    def run_async(self, argv, cb):
        PERF['spawns'] += 1
        if not shutil.which(argv[0]):
            cb(None)
            return
        try:
            p = Gio.Subprocess.new(argv, Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE)
        except GLib.Error:
            cb(None)
            return

        def done(proc, res):
            try:
                _, out, _ = proc.communicate_utf8_finish(res)
                cb((out or '').strip() or None)
            except GLib.Error:
                cb(None)
        p.communicate_utf8_async(None, None, done)

    # ---------------- memory
    def read_mem(self, full=True):
        if not hasattr(self, '_mf'):
            self._mf = {k: FastFile(SYS + f) for k, f in (('mi', '/proc/meminfo'), ('psi', '/proc/pressure/memory'),
                                                         ('vm', '/proc/vmstat'))}
        mi = {}
        for line in (self._mf['mi'].read(8192) or '').splitlines():
            k, _, v = line.partition(':')
            p = v.split()
            if p:
                try:
                    mi[k] = int(p[0]) / 1048576.0           # kB -> GiB
                except ValueError:
                    pass
        if 'MemTotal' not in mi:
            return None
        m = {'total': mi['MemTotal'], 'avail': mi.get('MemAvailable')}
        m['used'] = m['total'] - m['avail'] if m['avail'] is not None else None
        m['cache'] = mi.get('Cached', 0) + mi.get('Buffers', 0)
        m['swap_total'] = mi.get('SwapTotal', 0)
        m['swap_used'] = m['swap_total'] - mi.get('SwapFree', 0)
        m['commit'] = mi.get('Committed_AS')
        m['dirty_mb'] = mi.get('Dirty', 0) * 1024
        for line in (self._mf['psi'].read(512) or '').splitlines():
            p = line.split()
            if p and p[0] in ('some', 'full'):
                try:
                    m['psi_' + p[0]] = float(p[1].split('=')[1])
                except (IndexError, ValueError):
                    pass
        vm = {}
        for line in ((self._mf['vm'].read(16384) or '') if full else '').splitlines():
            k, _, v = line.partition(' ')
            if k in ('pswpin', 'pswpout', 'pgmajfault', 'oom_kill'):
                vm[k] = int(v)
        now = time.monotonic()
        if self.mem_prev and vm:
            dt = now - self.mem_prev[0]
            pv = self.mem_prev[1]
            if dt > 0.2:
                m['swap_in'] = (vm.get('pswpin', 0) - pv.get('pswpin', 0)) * 4096 / 1048576 / dt      # MB/s
                m['swap_out'] = (vm.get('pswpout', 0) - pv.get('pswpout', 0)) * 4096 / 1048576 / dt
                m['majflt'] = (vm.get('pgmajfault', 0) - pv.get('pgmajfault', 0)) / dt
        if vm:
            self.mem_prev = (now, vm)
            if self.oom0 is None and 'oom_kill' in vm:
                self.oom0 = vm['oom_kill']
            m['oom'] = vm.get('oom_kill', 0) - (self.oom0 or 0) if 'oom_kill' in vm else None
        return m

    def update_mem_ui(self, m):
        if not m:
            for l in self.membig.values():
                l.set_text('n/a')
            return
        self.membig['used'].set_text(na(m['used'], '{:.1f}', ' GB'))
        self.membig['avail'].set_text(na(m['avail'], '{:.1f}', ' GB'))
        frac = m['used'] / m['total'] if m['used'] is not None else 0
        self.membig['pct'].set_text(f"{100 * frac:.0f}% /{m['total']:.1f}")
        self.mem_bar.set_value(min(1.0, frac))
        avail_frac = (m['avail'] or 0) / m['total']
        lvl = 'crit' if avail_frac < 0.08 or m.get('psi_full', 0) >= 5 else ('warn' if avail_frac < 0.15 or m.get('psi_some', 0) >= 10 else '')
        for c in ('warn', 'crit'):
            (self.mem_bar.add_css_class if lvl == c else self.mem_bar.remove_css_class)(c)
        for k in ('used', 'avail'):
            (self.membig[k].add_css_class if lvl == 'crit' else self.membig[k].remove_css_class)('hot')
        v = self.memv
        v['cache'].set_text(na(m['cache'], '{:.1f}', ' GB'))
        v['swap'].set_text(f"{m['swap_used']:.2f} / {m['swap_total']:.1f} GB" if m['swap_total'] else 'no swap')
        v['swapio'].set_text(f"{na(m.get('swap_in'), '{:.1f}')} / {na(m.get('swap_out'), '{:.1f}')} MB/s")
        v['psi'].set_text(f"{na(m.get('psi_some'), '{:.1f}')} / {na(m.get('psi_full'), '{:.1f}')} %")
        v['majflt'].set_text(na(m.get('majflt'), '{:.0f}', ' /s'))
        v['commit'].set_text(na(m.get('commit'), '{:.1f}', ' GB'))
        v['oom'].set_text(na(m.get('oom'), '{}') + (f" + {len(self.oomd_events)} oomd" if self.oomd_events else ''))
        warn = []
        if avail_frac < 0.15:
            warn.append(f"Low memory: only {m['avail']:.1f} GB available")
        if (m.get('swap_in') or 0) >= 1:
            warn.append(f"Swapping IN {m['swap_in']:.1f} MB/s - apps are waiting on disk")
        if m.get('psi_some', 0) >= 10:
            warn.append(f"Memory pressure {m['psi_some']:.0f}% - tasks stalled waiting for RAM")
        if (m.get('oom') or 0) > 0 or self.oomd_events:
            warn.append('An app was killed for memory (see Memory tab)')
        self.mem_warn.set_text('\n'.join(warn))
        self.mem_warn.set_visible(bool(warn))

    def on_memtop(self, msg):
        self.memtop_sent = None
        g = self.memtop_grid
        while (c := g.get_first_child()) is not None:
            g.remove(c)
        if not msg or not msg.get('ok'):
            g.attach(Gtk.Label(label='n/a (root helper not running)', xalign=0), 0, 0, 1, 1)
            return
        hw = msg.get('hw')
        m = (self.last or {}).get('mem') or {}
        self.mem_hw_lbl.set_text((f"{hw['total_gb']:.0f} GB {hw['type']} @ {hw['speed']} MT/s, {hw['modules']} channel(s)  ·  "
                                  if hw else '') + f"usable {na(m.get('total'), '{:.1f}', ' GB')}  ·  "
                                 f"{msg.get('nproc')} processes  ·  apps total {msg.get('apps_total_kb', 0) / 1048576:.1f} GB")
        tot = m.get('total') or 1
        for c, h in enumerate(['App', 'Memory (PSS)', '% of RAM', 'In swap', 'Processes', '']):
            lab = Gtk.Label(label=h, xalign=0)
            lab.add_css_class('cmp')
            lab.add_css_class('cmp-h')
            g.attach(lab, c, 0, 1, 1)
        for i, a in enumerate(msg.get('apps') or [], 1):
            gb = a['pss_kb'] / 1048576
            bar = Gtk.LevelBar(min_value=0, max_value=1, value=min(1, gb / tot), hexpand=True, valign=Gtk.Align.CENTER)
            bar.add_css_class('mem')
            for n in ('low', 'high', 'full'):
                bar.remove_offset_value(n)
            bar.set_size_request(220, 8)
            cells = [a['name'], f"{gb:.2f} GB" if gb >= 1 else f"{a['pss_kb'] / 1024:.0f} MB", f"{100 * gb / tot:.1f}%",
                     f"{a['swap_kb'] / 1024:.0f} MB" if a['swap_kb'] else '', str(a['procs'])]
            for c, t in enumerate(cells):
                lab = Gtk.Label(label=t, xalign=0)
                lab.add_css_class('cmp')
                g.attach(lab, c, i, 1, 1)
            g.attach(bar, 5, i, 1, 1)
        gk = msg.get('gpu_kb')
        self.mem_gpu_lbl.set_text('iGPU (Iris Xe) memory - shared with system RAM: ' +
                                  ('n/a (no DRM memory stats from the driver)' if gk is None else
                                   f"{gk / 1024:.0f} MB  (" + ', '.join(f"{n} {kb / 1024:.0f} MB" for n, kb in msg.get('gpu_apps') or []) + ')'))
        self.update_oom_text()

    def on_oomd(self, out):
        ev = [l.strip() for l in (out or '').splitlines() if 'Killed' in l]
        if ev != self.oomd_events:
            self.oomd_events = ev
            self.update_oom_text()

    def update_oom_text(self):
        m = (self.last or {}).get('mem') or {}
        lines = [f"OOM kills this session: kernel {na(m.get('oom'))}, systemd-oomd {len(self.oomd_events)}"]
        lines += ['  ' + e for e in self.oomd_events[-8:]]
        self.mem_oom_lbl.set_text('\n'.join(lines))

    def save_graph(self):
        if not HAVE_CAIRO:
            self.png_lbl.set_text('needs python3-gi-cairo')
            return
        path = os.path.join(HOME, time.strftime('zenbench-graph-%Y%m%d-%H%M%S.png'))
        try:
            self.graph.save_png(path)
            self.png_lbl.set_text(f'Saved {path}')
            self.toast(f'Graph saved: {os.path.basename(path)} in your home folder')
        except Exception as e:
            self.png_lbl.set_text(f'Could not save: {e}')

    # ---------------- power limits
    def set_profile(self, name, why, cb=None):
        """name is 'script' or a preset key; the helper owns the watt table."""
        if self.pw_busy or not self.helper.ready:
            if cb:
                cb({'ok': False, 'error': 'busy' if self.pw_busy else 'helper not running'})
            return
        if name != 'script' and (self.power or {}).get('ac_online') is not True:
            self.pw_msg = 'Not applied: the charger is unplugged.'
            self.update_power_ui()
            if cb:
                cb({'ok': False, 'error': 'charger is offline'})
            return
        if why == 'button':
            before = self.ctrl_current('power')
            if before != name:
                self.ctrl.push_undo('power', before, name, 'user')
            self.ctrl.manual_change('power')
            self.update_undo()
        self.pw_busy = True
        if why == 'button':
            self.hold_count, self.hold_fail, self.hold_when = 0, 0, None
        label = 'your script' if name == 'script' else preset_label(name)
        self.pw_msg = 'Sending…' if why != 'hold' else self.pw_msg
        self.update_power_ui()

        def done(msg):
            self.pw_busy = False
            if msg is None:
                self.pw_msg = 'Not applied: the helper isn\'t running.'
            else:
                if msg.get('power'):
                    self.power = msg['power']
                t = time.strftime('%H:%M:%S')
                if msg.get('ok'):
                    if name == 'script':
                        self.pw_msg = f'Your script ran {t}' + (' (charger unplugged)' if why == 'unplug' else '')
                    elif why == 'hold':
                        self.hold_fail = 0
                    else:
                        self.pw_msg = f'Applied {t}'
                else:
                    err = msg.get('error') or 'failed'
                    if why == 'hold':
                        self.hold_fail += 1
                    self.pw_msg = 'Not applied: ' + reason(err)
            self.update_power_ui()
            if cb:
                cb(msg)
        self.helper.request('power_profile', done, name=name)

    def power_logic(self):
        P = self.power
        if not P or self.pw_busy:
            return
        o = P.get('override')
        if not o:
            return
        if o.get('name') in ('ai', 'explore'):
            return                                             # the AI / calibration owns the limits; the helper re-asserts
        if P.get('ac_online') is False and o.get('ac') is not False:   # charger unplugged -> back to the script
            self.set_profile('script', 'unplug')
            return
        if P.get('ac_online') is True and o.get('ac') is False:        # battery override, charger plugged in
            self.set_profile('script', 'plug')
            return
        if self.zb_brain:
            return                                             # zenbrain owns the limits: no tug of war
        if self.hold_chk.get_active() and not all(o['match'].values()):
            now = time.monotonic()
            if self.hold_fail >= 3:
                return                                         # paused: values do not stick
            if now - self.hold_last >= 5.0:
                self.hold_last = now
                self.hold_count += 1
                self.hold_when = time.strftime('%H:%M:%S')
                if o['name'] == 'custom':
                    t = o.get('target') or {}
                    self.set_power_custom(t.get('pl1'), t.get('pl2'), int(t.get('tau') or 448), 'hold')
                else:
                    self.set_profile(o['name'], 'hold')
        tcc = (P.get('tcc') or {}).get('override')
        if self.hold_chk.get_active() and tcc and not tcc.get('match') and time.monotonic() - getattr(self, 'tcc_hold_t', 0) >= 5:
            self.tcc_hold_t = time.monotonic()
            self.set_tcc(tcc['offset'], 'hold')

    def update_power_ui(self):
        P = self.power
        if not P:
            self.pw_active.set_text('Now: unknown (helper not running)')
            self.pw_zones.set_text('')
            self.pw_warn.set_visible(False)
            self.pw_info.set_text(self.pw_msg)
            return
        o = P.get('override')
        for name_, b_ in self.pw_btns.items():
            on_ = (o and o.get('name') == name_) or (not o and name_ == 'script')
            (b_.add_css_class if on_ else b_.remove_css_class)('seg-on')
        z0 = (P.get('zones') or {}).get('mmio') or {}
        if o:
            since = time.strftime('%H:%M', time.localtime(o['since'])) if o.get('since') else '?'
            ok = all(o['match'].values())
            tg = o.get('target') or {}
            asked = fmt.limits(tg.get('pl1'), tg.get('pl2'))
            who = 'AI · ' if o.get('name') == 'ai' else ''
            if ok:
                self.pw_active.set_text(f"Now: {who}{asked} · since {since}")
            else:
                self.pw_active.set_text(f"Now: {who}{asked} asked, {fmt.limits(z0.get('pl1'), z0.get('pl2'))} in force")
        else:
            tau = z0.get('tau')
            self.pw_active.set_text(f"Now: your script · {fmt.limits(z0.get('pl1'), z0.get('pl2'))}"
                                    + (f" · {tau:.0f} s" if tau else ''))
        z = P.get('zones') or {}

        def zl(name, tag):
            v = z.get(name) or {}
            return (f"{tag:<5} PL1 {na(v.get('pl1'), '{:.0f}', ' W'):>6}  PL2 {na(v.get('pl2'), '{:.0f}', ' W'):>6}"
                    f"  tau {na(v.get('tau'), '{:.0f}', ' s'):>6}")
        self.pw_zones.set_text(zl('mmio', 'MMIO') + '\n' + zl('msr', 'MSR'))
        warn = []
        a, b = z.get('mmio') or {}, z.get('msr') or {}
        diff = [k for k in ('pl1', 'pl2') if a.get(k) is not None and b.get(k) is not None and abs(a[k] - b[k]) > 0.5]
        if diff:
            low = ', '.join(f"{'sustained' if k == 'pl1' else 'burst'} {min(a[k], b[k]):.0f} W" for k in diff)
            warn.append(f'The two limit registers disagree. The lower one applies: {low}.')
        if P.get('ac_online') is False:
            warn.append('On battery: limits above 25 / 35 W aren\'t available.')
        if o and self.hold_fail >= 3:
            warn.append('Hold is paused: the limits were changed back 3 times. Something else is setting them.')
        if self.zb_brain:
            warn.append('zenbrain is setting the power limits. Hold is paused while it runs.')
        if P.get('script_problem'):
            warn.append('Script check: ' + P['script_problem'])
        self.pw_warn.set_text('\n'.join(warn))
        self.pw_warn.set_visible(bool(warn))
        hold = ''
        if o and self.hold_count:
            hold = f'Hold re-applied {self.hold_count} times, last {self.hold_when}'
        elif o and self.hold_chk.get_active():
            hold = 'Hold: on'
        self.pw_info.set_text('\n'.join(x for x in (hold, self.pw_msg) if x))
        ac_ok = P.get('ac_online') is True and self.helper.ready
        for n in ('90_75', '80_75'):
            self.pw_btns[n].set_sensitive(ac_ok)

    # ---------------- fan
    def fan(self, cmd, cb=None, source='user'):
        if source == 'user':
            fans = ('fan1', 'fan2') if cmd.startswith('fan_') else (cmd[:4],)
            for f in fans:
                self.policy.set_active(f, False)                 # a hand press takes the fan out of policy
                self.ctrl.manual_change(f)
                before = self.ctrl_current(f)
                after = cmd.rsplit('_', 1)[1]
                if before and before != after:
                    self.ctrl.push_undo(f, before, after, 'user')
            self.update_undo()

        def done(msg):
            if not msg or not msg.get('ok'):
                n = 'both fans' if cmd.startswith('fan_') else cmd[:4].replace('fan', 'Fan ')
                self.fan_lbl.set_text(f"Couldn't set {n} to {cmd.rsplit('_', 1)[1]}: {reason((msg or {}).get('error') or 'helper not running')}.")
            if cb:
                cb(bool(msg and msg.get('ok')))
        self.helper.request(cmd, done)

    # ---------------- logger
    def start_log(self, switch=True, record=True):
        path = os.path.join(HOME, time.strftime('vrlog-%Y%m%d-%H%M%S.csv'))
        try:
            f = open(path, 'w', newline='')
        except OSError as e:
            self.log_lbl.set_text(f'Cannot open log: {e}')
            return
        w = csv.writer(f)
        w.writerow(['time', 'pkg_w', 'p_mhz_median', 'e_mhz_median', 'max_mhz',
                    'p_eff_med', 'p_eff_max', 'p_act_med', 'p_act_max', 'e_eff_med', 'e_eff_max', 'e_act_med', 'e_act_max', 'vcore_v', 'est_amps', 'cpu_temp_c',
                    'board_temp_c', 'bat_status', 'bat_w', 'battery_assist_w', 'fan1_rpm', 'fan1_mode', 'fan2_rpm', 'fan2_mode']
                   + [n.lower().replace('/', '_').replace('-', '_') for n in LIMITS] + ['msr_64f_hex']
                   + ['pl1_mmio', 'pl2_mmio', 'pl1_msr', 'pl2_msr', 'override']
                   + ['mem_used_gb', 'mem_avail_gb', 'mem_cache_gb', 'swap_used_gb', 'swap_in_mbs', 'swap_out_mbs',
                      'psi_mem_some', 'psi_mem_full', 'major_faults_s', 'committed_gb', 'oom_kills']
                   + ['zc_t0', 'zc_t1', 'zc_t2', 'zc_t3', 'zc_rpm', 'zc_duty', 'zc_mode', 'zc_alarm'])
        self.log = {'path': path, 'f': f, 'w': w, 'rows': [], 't0': time.time(), 'sid': None}
        if record:
            self.log['sid'] = self.recorder.start('log', os.path.basename(path), csv_path=path,
                                                  setup_id=current_setup(self), interval_s=self.sample_period(),
                                                  conditions=self.conditions())
        self.wake_sample()
        self.log_start.set_sensitive(False)
        self.log_stop.set_sensitive(True)
        if switch:
            self.stack.set_visible_child_name('log')
        self.log_lbl.set_text(f'Logging → {path}')

    def log_row(self, s):
        L = self.log

        def c(v, f='{:.2f}'):
            return 'n/a' if v is None else (f.format(v) if isinstance(v, float) else v)
        lim = s['limits']
        z = s.get('zones') or {}

        def zv(zone, k):
            return c(((z.get(zone) or {}).get(k)), '{:.1f}')
        L['w'].writerow([s['time'], c(s['w']), c(s['p_mhz'], '{:.0f}'), c(s['e_mhz'], '{:.0f}'), c(s['mhz'], '{:.0f}')]
                        + [c(s[k], '{:.0f}') for k in ('peff', 'pefx', 'pact', 'pacx', 'eeff', 'eefx', 'eact', 'eacx')] + [
                         c(s['vcore'], '{:.4f}'), c(s['amps'], '{:.1f}'), c(s['tc']), c(s['tb']), c(s['bst']), c(s['bw']),
                         c(s['assist']) if s['assist'] is not None else 0, c(s['rpm']),
                         {0: 'full', 2: 'auto', 1: 'manual'}.get(s['fan'], 'n/a'), c(s['f2rpm']), s['f2mode'] or 'n/a']
                        + ['n/a' if lim is None else int(bool(lim.get(n))) for n in LIMITS]
                        + ['n/a' if s['raw'] is None else f"0x{s['raw']:x}"]
                        + [zv('mmio', 'pl1'), zv('mmio', 'pl2'), zv('msr', 'pl1'), zv('msr', 'pl2'), s.get('override') or 'script']
                        + [c((s.get('mem') or {}).get(k), f) for k, f in (
                            ('used', '{:.3f}'), ('avail', '{:.3f}'), ('cache', '{:.3f}'), ('swap_used', '{:.3f}'),
                            ('swap_in', '{:.2f}'), ('swap_out', '{:.2f}'), ('psi_some', '{:.2f}'), ('psi_full', '{:.2f}'),
                            ('majflt', '{:.0f}'), ('commit', '{:.2f}'), ('oom', '{}'))]
                        + self.zc_csv(s))
        now = time.monotonic()
        if now - L.get('flushed', 0) >= 5:             # one flush per 5 s (a crash loses at most 5 s)
            L['f'].flush()
            L['flushed'] = now
        L['rows'].append(s)
        if not self.ui_visible():
            return
        self.log_lbl.set_text(f"Logging → {L['path']}\n{len(L['rows'])} rows")
        hdr = (f"{'time':<9}{'pkg W':>7}{'Peff':>6}{'Pact':>6}{'Eeff':>6}{'Eact':>6}{'VID':>7}{'CPU°':>6}{'brd°':>6}"
               f"{'F1':>6}{'F2':>6}{'RAM GB':>8}{'swpIn':>6}  {'battery':<18}limits")
        lines = [hdr]
        for r in list(L['rows'])[-14:][::-1]:
            act = ' '.join(n for n in LIMITS if r['limits'] and r['limits'].get(n)) if r['limits'] else 'n/a'
            lines.append(f"{r['time'][11:]:<9}{na(r['w'], '{:.1f}'):>7}{na(r['peff'], '{:.0f}'):>6}{na(r['pact'], '{:.0f}'):>6}"
                         f"{na(r['eeff'], '{:.0f}'):>6}{na(r['eact'], '{:.0f}'):>6}"
                         f"{na(r['vcore'], '{:.3f}'):>7}{na(r['tc']):>6}{na(r['tb']):>6}{na(r['rpm']):>6}{na(r['f2rpm']):>6}"
                         f"{na((r.get('mem') or {}).get('used'), '{:.1f}'):>8}{na((r.get('mem') or {}).get('swap_in'), '{:.1f}'):>6}  "
                         f"{(r['bst'] or 'n/a')[:11] + ' ' + na(r['bw'], '{:.1f}W'):<18}{act}")
        self.table.set_text('\n'.join(lines))

    def stats_text(self, rows):
        def col(k):
            return [r[k] for r in rows if r[k] is not None]
        w, tc, tb = col('w'), col('tc'), col('tb')
        pm, em, vc, am = col('p_mhz'), col('e_mhz'), col('vcore'), col('amps')
        ast = [r['assist'] for r in rows if r.get('assist') is not None]
        known = [r for r in rows if r['limits']]
        med = statistics.median
        lines = [f'Samples        {len(rows)}',
                 f'Package power  avg {na(sum(w) / len(w) if w else None, "{:.1f}", " W")}   max {na(max(w) if w else None, "{:.1f}", " W")}',
                 f'Max CPU temp   {na(max(tc) if tc else None, "{}", " °C")}',
                 f'Max board temp {na(max(tb) if tb else None, "{}", " °C")}',
                 self.clock_stats_text(rows),
                 f'Requested      P median {na(med(pm) if pm else None, "{:.0f}", " MHz")}   E median {na(med(em) if em else None, "{:.0f}", " MHz")}  (scaling_cur_freq)',
                 f'Fans           max F1 {na(max(col("rpm")) if col("rpm") else None)}   F2 {na(max(col("f2rpm")) if col("f2rpm") else None)} rpm',
                 f'Core VID       max {na(max(vc) if vc else None, "{:.3f}", " V")}   est. current max {na(max(am) if am else None, "{:.1f}", " A")}',
                 f'Battery assist {len(ast)} s' + (f' (max {max(ast):.1f} W)' if ast else ''),
                 self.mem_stats_text(rows),
                 'Limits active (% of time):']
        for n in LIMITS:
            p = 100.0 * sum(1 for r in known if r['limits'].get(n)) / len(known) if known else None
            lines.append(f'   {n:<13}{na(p, "{:.1f}", " %")}')
        return '\n'.join(lines)

    @staticmethod
    def clock_stats(rows):
        """medians over the run of the per-sample P/E effective + active medians, and the max seen"""
        out = {}
        for k in ('peff', 'pact', 'eeff', 'eact'):
            v = [r[k] for r in rows if r.get(k) is not None]
            out[k] = statistics.median(v) if v else None
        for k, src in (('pact_max', 'pacx'), ('eact_max', 'eacx')):
            v = [r[src] for r in rows if r.get(src) is not None]
            out[k] = max(v) if v else None
        return out

    def clock_stats_text(self, rows):
        c = self.clock_stats(rows)
        return (f"Clocks (median) P eff {na(c['peff'], '{:.0f}')} / P active {na(c['pact'], '{:.0f}')}   "
                f"E eff {na(c['eeff'], '{:.0f}')} / E active {na(c['eact'], '{:.0f}')} MHz   "
                f"(max active P {na(c['pact_max'], '{:.0f}')} E {na(c['eact_max'], '{:.0f}')})")

    @staticmethod
    def mem_stats(rows):
        ms = [r['mem'] for r in rows if r.get('mem')]
        if not ms:
            return None
        def col(k):
            return [m[k] for m in ms if m.get(k) is not None]
        used, avail, psi, psf = col('used'), col('avail'), col('psi_some'), col('psi_full')
        sin = sum(col('swap_in'))                      # MB/s summed over 1 s samples ~= MB
        st = {'peak_used': max(used) if used else None, 'min_avail': min(avail) if avail else None,
              'psi_max': max(psi) if psi else None, 'psi_full_max': max(psf) if psf else None,
              'swap_in_mb': sin, 'swap_peak': max(col('swap_used')) if col('swap_used') else None,
              'oom': (max(col('oom')) - min(col('oom'))) if col('oom') else None}
        st['limited'] = bool((st['psi_max'] or 0) >= MEM_LIMITED_PSI or sin >= MEM_LIMITED_SWAPIN_MB or (st['oom'] or 0) > 0)
        return st

    def mem_stats_text(self, rows):
        st = self.mem_stats(rows)
        if not st:
            return 'Memory         n/a'
        return (f"RAM            peak used {na(st['peak_used'], '{:.1f}', ' GB')}   min available {na(st['min_avail'], '{:.1f}', ' GB')}\n"
                f"Swap           peak {na(st['swap_peak'], '{:.2f}', ' GB')}   swapped in {st['swap_in_mb']:.0f} MB\n"
                f"Mem pressure   max some {na(st['psi_max'], '{:.1f}', ' %')}   full {na(st['psi_full_max'], '{:.1f}', ' %')}"
                f"   OOM kills {na(st['oom'])}" + ('\n               -> MEMORY-LIMITED' if st['limited'] else ''))

    def stop_log(self, quiet=False):
        L = self.log
        if not L:
            return
        self.log = None
        L['f'].close()
        if L.get('sid'):
            self.recorder.stop(L['sid'])
            if self.history and self.history.loaded:
                self.history.reload()
        self.log_start.set_sensitive(True)
        self.log_stop.set_sensitive(False)
        dur = int(time.time() - L['t0'])
        self.log_rows_cache = L['rows']
        txt = self.stats_text(L['rows'])
        self.log_lbl.set_text(f"Saved {len(L['rows'])} rows → {L['path']}")
        if self.closing or quiet:
            return
        d = Adw.AlertDialog(heading=f'Log summary ({dur // 60} min {dur % 60} s)', body=L['path'])
        lab = Gtk.Label(label=txt, xalign=0, halign=Gtk.Align.CENTER)
        lab.add_css_class('table')
        d.set_extra_child(lab)
        d.add_response('ok', 'OK')
        d.set_close_response('ok')
        d.connect('closed', lambda *_: setattr(self, 'dialog', None))
        self.dialog = d
        d.present(self)

    # ---------------- benchmarks
    # ---------------- console copy
    def on_term_key(self, ctl, keyval, code, state):
        mods = state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK)
        if mods == (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK):
            k = Gdk.keyval_to_lower(keyval)
            if k == Gdk.KEY_c:
                self.copy_selection()
                return True
            if k == Gdk.KEY_a:
                self.term.select_all()
                return True
        return False

    def on_term_rclick(self, g, n, x, y):
        r = Gdk.Rectangle()
        r.x, r.y, r.width, r.height = int(x), int(y), 1, 1
        self.term_menu.set_pointing_to(r)
        self.term_menu.popup()

    def copy_selection(self):
        if self.term.get_has_selection():
            self.term.copy_clipboard_format(Vte.Format.TEXT)
            self.toast('Selection copied')
        else:
            self.toast('Nothing selected')

    def copy_output(self):
        txt = self.read_log(self.last_log) if self.last_log else ''
        if not txt.strip():
            try:
                txt = self.term.get_text_format(Vte.Format.TEXT) or ''
            except (AttributeError, TypeError):
                txt = ''
        if not txt.strip():
            self.toast('No output yet')
            return
        txt = '\n'.join(l for l in txt.splitlines() if not l.startswith(('Script started on', 'Script done on')))
        Gdk.Display.get_default().get_clipboard().set(txt.strip() + '\n')
        self.toast(f'Copied {len(txt.splitlines())} lines')

    def toast(self, msg, timeout=3):
        self.last_toast = msg
        if msg.startswith('Copied') and hasattr(self, 'copy_btn'):
            self.copy_btn.set_label(msg)
            GLib.timeout_add(1800, lambda: (self.copy_btn.set_label('Copy output'), False)[1])
        if getattr(self, 'toasts', None):
            t = Adw.Toast(title=GLib.markup_escape_text(msg), timeout=timeout)
            self.toasts.add_toast(t)

    def stress_secs(self):
        sel = self.stress_dd.get_selected()
        return {0: 180, 1: 900}.get(sel, int(self.stress_spin.get_value()) * 60)

    def pl_snapshot(self):
        z = (self.power or {}).get('zones') or {}
        return {k: {'pl1': (v or {}).get('pl1'), 'pl2': (v or {}).get('pl2')} for k, v in z.items()} if z else None

    def run_bench(self, key, secs=None):
        if self.bench:
            return
        b = bench_def(key, self.cfg, secs or self.stress_secs())
        miss = missing_exe(b['need'])
        if miss:
            self.result.set_text(f"{b['name']}: not found / not executable: {miss}\n"
                                 f"Set the folder with the folder button (paths are saved in {CFG_FILE}).")
            return
        logp = os.path.join(GLib.get_user_runtime_dir() or '/tmp', f'zenbench-{key}.log')
        try:
            os.unlink(logp)
        except OSError:
            pass
        self.last_log = logp
        self.last_bench_key = key
        self.bench = {'key': key, 'b': b, 'log': logp, 'pos': 0, 'pid': None, 'fan': False, 'samples': [],
                      't0': time.time(), 'cancelled': False, 'label': self.run_label.get_text().strip(),
                      'notes': self.run_notes.get_text().strip(), 'pl_start': self.pl_snapshot(),
                      'override': ((self.power or {}).get('override') or {}).get('label'), 'dmesg': None}
        self.bench['sid'] = self.recorder.start('bench', b['name'], bench_key=key, bench_kind=b['kind'],
                                                bench_name=b['name'], label=self.bench['label'], notes=self.bench['notes'],
                                                setup_id=current_setup(self), interval_s=self.sample_period(),
                                                conditions=self.conditions())
        self.wake_sample()
        self.helper.request('dmesg_mark', lambda m: self.bench and self.bench.update(dmesg=bool(m and m.get('ok'))))
        for btn in self.bbtns.values():
            btn.set_sensitive(False)
        self.cancel_btn.set_sensitive(True)
        self.fan_chk.set_sensitive(False)
        self.stack.set_visible_child_name('bench')
        self.term.reset(True, True)
        self.result.set_text(f"{b['name']}: running...")
        if self.fan_chk.get_active():
            def after(ok):
                if not self.bench:          # cancelled while waiting
                    self.fan('fan_auto')
                    return
                self.bench['fan'] = True    # always restore, even if the switch failed
                if not ok:
                    self.result.set_text(f"{b['name']}: running (WARNING: fan full speed failed)")
                self.spawn()
            self.fan('fan_full', after)
        else:
            self.spawn()

    def spawn(self):
        B = self.bench
        argv = ['/usr/bin/script', '-qfec', B['b']['cmd'], B['log']]

        def spawned(term, pid, err, *_):
            if not self.bench:
                return
            if pid is None or pid < 0 or err:
                self.finish(None, f'could not start: {err.message if err else "?"}')
                return
            self.bench['pid'] = pid
            GLib.timeout_add(500, self.watch_log)
        self.term.spawn_async(Vte.PtyFlags.DEFAULT, B['b']['cwd'], argv, None, GLib.SpawnFlags.DEFAULT,
                              None, None, -1, None, spawned)

    @staticmethod
    def read_log(path):
        try:
            with open(path, 'rb') as f:
                return ANSI.sub('', f.read().decode('utf-8', 'replace'))
        except OSError:
            return ''

    def watch_log(self):
        B = self.bench
        if not B or B['pid'] is None:
            return False
        txt = self.read_log(B['log'])
        new = txt[B['pos']:]
        for pat, reply in B['b']['answers']:
            m = re.search(pat, new, re.I)
            if m:
                self.term.feed_child(reply.encode())
                B['pos'] += m.end()
                new = txt[B['pos']:]
        el = int(time.time() - B['t0'])
        if not B['cancelled']:
            fan = '  ·  fan FULL' if B['fan'] else ''
            self.result.set_text(f"{B['b']['name']}: running  {el // 60}:{el % 60:02d}{fan}")
        return True

    def cancel_bench(self):
        B = self.bench
        if not B:
            return
        B['cancelled'] = True
        self.result.set_text(f"{B['b']['name']}: cancelling...")
        if B['pid']:
            pid = B['pid']
            kill_tree(pid, signal.SIGINT)
            GLib.timeout_add(3000, lambda: (self.bench and self.bench['pid'] == pid and kill_tree(pid, signal.SIGTERM), False)[1])
            GLib.timeout_add(6000, lambda: (self.bench and self.bench['pid'] == pid and kill_tree(pid, signal.SIGKILL), False)[1])
        else:
            self.finish(None, 'cancelled')

    def on_bench_exit(self, term, status):
        if self.bench and self.bench['pid'] is not None:
            code = os.waitstatus_to_exitcode(status) if hasattr(os, 'waitstatus_to_exitcode') else status
            self.finish(code)

    def finish(self, code, note=None):
        B = self.bench
        if not B:
            return
        self.bench = None
        if B['fan']:
            self.fan('fan_auto')                       # ALWAYS back to auto
        for btn in self.bbtns.values():
            btn.set_sensitive(True)
        self.cancel_btn.set_sensitive(False)
        self.fan_chk.set_sensitive(True)
        B['code'], B['note'], B['el'] = code, note, int(time.time() - B['t0'])
        B['parsed'] = parse_result(B['b']['kind'], self.read_log(B['log']))
        B['pl_end'] = self.pl_snapshot()
        if B['dmesg'] and not B['cancelled'] and not note:
            self.result.set_text(f"{B['b']['name']}: checking kernel log for hardware errors...")
            self.helper.request('dmesg_check', lambda m: self.finalize(B, m))
        else:
            self.finalize(B, None)

    def finalize(self, B, dm):
        P = B['parsed']
        el = B['el']
        rows = B['samples']

        def col(k):
            return [r[k] for r in rows if r.get(k) is not None]
        w, tc, pm, em = col('w'), col('tc'), col('p_mhz'), col('e_mhz')
        f1r, f2r = col('rpm'), col('f2rpm')
        ck = self.clock_stats(rows)
        known = [r for r in rows if r['limits']]

        def pct(n):
            return 100.0 * sum(1 for r in known if r['limits'].get(n)) / len(known) if known else None
        if dm is None:
            valid, errs = None, []
        elif not dm.get('ok'):
            valid, errs = None, [dm.get('error') or 'kernel log check failed']
        else:
            errs = dm.get('errors') or []
            valid = not errs
        name = B['b']['name']
        if B['note']:
            head = f"{name}: {B['note']}"
        elif B['cancelled']:
            head = f"{name}: cancelled after {el // 60}:{el % 60:02d}"
        elif P.get('text'):
            head = f"{name}: {P['text']}"
        else:
            head = f"{name}: finished (exit {B['code']}) - no score found in output"
        if valid is False:
            head = 'INVALID (hardware error in kernel log)  ' + head

        def plz(snap):
            if not snap:
                return 'PL n/a'
            return '  '.join(f"{k.upper()} {na((v or {}).get('pl1'), '{:.0f}')}/{na((v or {}).get('pl2'), '{:.0f}')} W"
                             for k, v in snap.items())
        pl_txt = plz(B['pl_end'])
        pl_changed = B['pl_start'] and B['pl_end'] and B['pl_start'] != B['pl_end']
        lim = {n: pct(n) for n in LIMITS}
        sub = (f"{el // 60}:{el % 60:02d}  ·  pkg avg {na(sum(w) / len(w) if w else None, '{:.1f}', ' W')} "
               f"max {na(max(w) if w else None, '{:.1f}', ' W')}  ·  CPU max {na(max(tc) if tc else None, '{}', ' °C')}  ·  "
               f"P eff {na(ck['peff'], '{:.0f}')} / act {na(ck['pact'], '{:.0f}')}  ·  E eff {na(ck['eeff'], '{:.0f}')} / act {na(ck['eact'], '{:.0f}')} MHz"
               f"  ·  fans max F1 {na(max(f1r) if f1r else None)} / F2 {na(max(f2r) if f2r else None)} rpm\n"
               + '  '.join(f"{n} {na(lim[n], '{:.0f}', '%')}" for n in LIMITS if n in ('PL1', 'PL2', 'THERMAL', 'EC-PROCHOT', 'MAX-TURBO'))
               + f"  ·  {pl_txt}" + ('  (PL CHANGED during run)' if pl_changed else '')
               + (f"  ·  override {B['override']}" if B['override'] else '')
               + ('  ·  fan was FULL' if B['fan'] else '')
               + {True: '  ·  dmesg clean', False: '', None: '  ·  dmesg not checked'}[valid])
        ms = self.mem_stats(rows)
        if ms:
            sub += (f"\nRAM peak {na(ms['peak_used'], '{:.1f}', ' GB')}  min avail {na(ms['min_avail'], '{:.1f}', ' GB')}  "
                    f"pressure max {na(ms['psi_max'], '{:.0f}', '%')}  swapped in {ms['swap_in_mb']:.0f} MB"
                    + ('  ·  MEMORY-LIMITED (pressure/swap during run)' if ms['limited'] else ''))
        if errs and valid is False:
            sub += '\n' + '\n'.join('  ' + e for e in errs[:4])
        tag = (f"[{B['label']}] " if B['label'] else '')
        self.result.set_text(tag + head + '\n' + sub)
        (self.result.add_css_class if valid is False else self.result.remove_css_class)('invalid')
        stamp = time.strftime('%Y-%m-%d %H:%M')
        try:
            with open(RESULTS, 'a') as f:
                f.write(f"{stamp}  {tag}{head}  |  {sub.replace(chr(10), '  |  ')}"
                        + (f"  |  notes: {B['notes']}" if B['notes'] else '') + '\n')
        except OSError:
            pass
        rec = {'time': stamp, 'bench': B['b']['kind'], 'key': B['key'], 'name': name, 'label': B['label'],
               'notes': B['notes'], 'score': P.get('score'), 'unit': P.get('unit'), 'score_text': P.get('text'),
               'passes': P.get('passes'), 'warmup': P.get('warmup'), 'seconds': el,
               'avg_w': sum(w) / len(w) if w else None, 'max_w': max(w) if w else None,
               'max_temp': max(tc) if tc else None, 'p_mhz': statistics.median(pm) if pm else None,
               'e_mhz': statistics.median(em) if em else None, 'limits_pct': lim, 'pl': B['pl_end'],
               'p_eff': ck['peff'], 'p_act': ck['pact'], 'e_eff': ck['eeff'], 'e_act': ck['eact'],
               'fan1_max': max(f1r) if f1r else None, 'fan2_max': max(f2r) if f2r else None,
               'pl_changed': bool(pl_changed), 'override': B['override'], 'fan_full': B['fan'],
               'valid': valid, 'hw_errors': errs, 'cancelled': B['cancelled'] or bool(B['note']),
               'mem_peak_gb': (ms or {}).get('peak_used'), 'mem_min_avail_gb': (ms or {}).get('min_avail'),
               'mem_psi_max': (ms or {}).get('psi_max'), 'swap_in_mb': (ms or {}).get('swap_in_mb'),
               'mem_limited': bool((ms or {}).get('limited'))}
        line = json.dumps(rec)
        try:
            os.makedirs(CFG_DIR, exist_ok=True)
            with open(RESULTS_DB, 'a') as f:
                f.write(line + '\n')
        except OSError:
            pass
        sid = B.get('sid')
        if sid:
            self.recorder.stop(sid, score=P.get('score'), unit=P.get('unit'), score_text=P.get('text'),
                               passes=P.get('passes'), warmup=P.get('warmup'), exit_code=B.get('code'),
                               cancelled=int(bool(rec['cancelled'])), valid=None if valid is None else int(bool(valid)),
                               hw_errors=errs, legacy=line, legacy_hash=hashlib.sha1(line.encode()).hexdigest())
            dl = self.delta_line(sid)
            if dl:
                self.result.set_text(self.result.get_text() + '\n' + dl)
        self.last_bench_sid = sid
        self.refresh_compare(keep_kind=True)
        if self.history and self.history.loaded:
            self.history.reload()

    # ---------------- compare
    def load_results(self):
        out = []
        try:
            with open(RESULTS_DB) as f:
                for line in f:
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        pass
        except OSError:
            pass
        return out

    def refresh_compare(self, keep_kind=False):
        allr = [r for r in self.load_results() if r.get('score') is not None or not self.cmp_valid.get_active()]
        if self.cmp_valid.get_active():
            allr = [r for r in allr if r.get('valid') is not False and not r.get('cancelled')]
        kinds = []
        for r in allr:
            if r['name'] not in kinds:
                kinds.append(r['name'])
        cur = self.cmp_kinds[self.cmp_kind.get_selected()] if (keep_kind and self.cmp_kinds and
                                                                 self.cmp_kind.get_selected() < len(self.cmp_kinds)) else None
        if kinds != self.cmp_kinds:
            self.cmp_kinds = kinds
            self.cmp_kind.set_model(Gtk.StringList.new(kinds or ['(no results yet)']))
        if cur in kinds:
            if self.cmp_kind.get_selected() != kinds.index(cur):
                self.cmp_kind.set_selected(kinds.index(cur))
                return
        kind = kinds[self.cmp_kind.get_selected()] if kinds and self.cmp_kind.get_selected() < len(kinds) else None
        rows = [r for r in allr if r['name'] == kind]
        old = self.cmp_rows[self.cmp_base.get_selected()] if self.cmp_rows and self.cmp_base.get_selected() < len(self.cmp_rows) else None
        self.cmp_rows = rows
        self.cmp_base.set_model(Gtk.StringList.new(
            [f"{r['time']}  {r.get('label') or '(no label)'}  {na(r.get('score'), '{:.0f}')}" for r in rows] or ['-']))
        if old in rows:
            self.cmp_base.set_selected(rows.index(old))
        self.draw_compare()
        if self.history:
            self.history.update_trend(kind)

    def draw_compare(self):
        g = self.cmp_grid
        while (c := g.get_first_child()) is not None:
            g.remove(c)
        rows = self.cmp_rows
        if not rows:
            self.cmp_note.set_text('No results yet. Every finished benchmark is added here.')
            return
        bi = self.cmp_base.get_selected()
        base = rows[bi] if bi < len(rows) else rows[0]
        bs = base.get('score')
        unit = base.get('unit') or ''
        self.cmp_note.set_text(f"Baseline: {base['time']} {base.get('label') or '(no label)'} = {na(bs, '{:.0f}')} {unit}.  "
                               f"|Δ| < {NOISE_PTS} = noise (grey).  Score = median of passes after the warm-up for Cinebench.")
        heads = ['Date', 'Label', 'Score', 'Δ', 'Δ %', 'Warm-up', 'Avg W', 'P eff/act', 'E eff/act', 'PL1%', 'PL2%',
                 'THERM%', 'PROCHOT%', 'TURBO%', 'PL1/PL2 (MMIO · MSR)', 'Status', 'RAM peak', 'Notes']
        for c, h in enumerate(heads):
            lab = Gtk.Label(label=h, xalign=0)
            lab.add_css_class('cmp')
            lab.add_css_class('cmp-h')
            g.attach(lab, c, 0, 1, 1)
        for i, r in enumerate(rows, 1):
            sc = r.get('score')
            d = sc - bs if sc is not None and bs is not None else None
            lp = r.get('limits_pct') or {}
            pl = r.get('pl') or {}

            def z(k):
                v = pl.get(k) or {}
                return f"{na(v.get('pl1'), '{:.0f}')}/{na(v.get('pl2'), '{:.0f}')}"
            if r.get('valid') is False:
                status = 'INVALID'
            elif r.get('cancelled'):
                status = 'cancelled'
            else:
                status = {True: 'ok', None: 'not checked'}.get(r.get('valid'), '?')
            if r.get('pl_changed'):
                status += ' PLΔ'
            if r.get('mem_limited'):
                status += ' MEM-LIMITED'
            cells = [r['time'], r.get('label') or '', na(sc, '{:.0f}'),
                     '' if r is base else na(d, '{:+.0f}'),
                     '' if r is base or not bs else na(100.0 * d / bs if d is not None else None, '{:+.1f}%'),
                     na(r.get('warmup'), '{:.0f}') if r.get('warmup') is not None else '',
                     na(r.get('avg_w'), '{:.1f}'), f"{na(r.get('p_eff'), '{:.0f}')}/{na(r.get('p_act'), '{:.0f}')}",
                     f"{na(r.get('e_eff'), '{:.0f}')}/{na(r.get('e_act'), '{:.0f}')}",
                     na(lp.get('PL1'), '{:.0f}'), na(lp.get('PL2'), '{:.0f}'), na(lp.get('THERMAL'), '{:.0f}'),
                     na(lp.get('EC-PROCHOT'), '{:.0f}'), na(lp.get('MAX-TURBO'), '{:.0f}'),
                     f"{z('mmio')} · {z('msr')}", status, na(r.get('mem_peak_gb'), '{:.1f}', ' GB'), (r.get('notes') or '')[:40]]
            for c, txt in enumerate(cells):
                lab = Gtk.Label(label=txt, xalign=0)
                lab.add_css_class('cmp')
                if r is base:
                    lab.add_css_class('cmp-base')
                if c in (3, 4) and d is not None and r is not base:
                    lab.add_css_class('noise' if abs(d) < NOISE_PTS else ('better' if d > 0 else 'worse'))
                if c == 15 and r.get('valid') is False:
                    lab.add_css_class('invalid')
                if c == 15 and r.get('mem_limited'):
                    lab.add_css_class('worse')
                if c == 17:
                    lab.set_tooltip_text(r.get('notes') or '')
                g.attach(lab, c, i, 1, 1)

    # ---------------- benchmark paths
    def paths_dialog(self):
        d = Adw.AlertDialog(heading='Benchmark paths', body=f'Saved in {CFG_FILE}')
        grid = Gtk.Grid(column_spacing=8, row_spacing=6)
        entries = {}
        for i, (k, lab) in enumerate(CFG_LABELS):
            grid.attach(Gtk.Label(label=lab, xalign=0), 0, i, 1, 1)
            e = Gtk.Entry(text=self.cfg[k], width_chars=46)
            grid.attach(e, 1, i, 1, 1)
            entries[k] = e
        d.set_extra_child(grid)
        d.add_response('cancel', 'Cancel')
        d.add_response('reset', 'Defaults')
        d.add_response('save', 'Save')
        d.set_response_appearance('save', Adw.ResponseAppearance.SUGGESTED)

        def resp(_d, r):
            if r == 'save':
                self.cfg.update({k: (os.path.expanduser(e.get_text().strip()) or DEFAULT_CFG[k]) for k, e in entries.items()})
            elif r == 'reset':
                self.cfg = dict(DEFAULT_CFG)
            else:
                return
            try:
                save_cfg(self.cfg)
                self.result.set_text(f'Paths saved to {CFG_FILE}')
            except OSError as e:
                self.result.set_text(f'Could not save paths: {e}')
        d.connect('response', resp)
        d.connect('closed', lambda *_: setattr(self, 'dialog', None))
        self.dialog = d
        d.present(self)

    # ---------------- shutdown
    def cleanup(self):
        if self.closing:
            return
        self.closing = True
        if self.bench and self.bench.get('pid'):
            kill_tree(self.bench['pid'], signal.SIGTERM)
        if self.log:
            self.stop_log()
        if self.lab_page and self.lab_page.busy():
            self.lab_page.cancel()                     # stops the load, restores sweep limits
        if getattr(self, 'zencool', None):
            self.zencool.exit_action()
        if self.sessions_page and self.sessions_page.sid:
            self.sessions_page.stop()
        self.recorder.stop_all()
        if self.settings.pending:
            GLib.source_remove(self.settings.pending)
            self.settings.pending = None
            self.settings.save()
        self.helper.stop()                             # fan_auto + EOF (helper also restores auto itself)

    # ---------------- Phase 1 helpers
    def conditions(self, **extra):
        P = self.power or {}
        L = self.last or {}
        c = {'ac': P.get('ac_online'), 'bat_pct': L.get('bpct'), 'override': (P.get('override') or {}).get('label'),
             'zones': P.get('zones'), 'hold': self.hold_chk.get_active() if hasattr(self, 'hold_chk') else None,
             'fan1_mode': {0: 'full', 2: 'auto', 1: 'manual'}.get(L.get('fan')), 'fan2_mode': L.get('f2mode'),
             'ppd_profile': self.st['prof'].get_text() if hasattr(self, 'st') and 'prof' in self.st else None,
             'start_tc': L.get('tc'), 'start_tb': L.get('tb'), 'helper_version': self.helper.version,
             'interval_s': self.sample_period(), 'kernel': os.uname().release}
        c.update({k: v for k, v in extra.items() if v is not None})
        return c

    def noise_for(self, d):
        if (d.get('bench_kind') or '') == 'cinebench' or (d.get('unit') or '') == 'pts':
            return NOISE_PTS
        b = self.store.baseline_for(d.get('bench_name'), d.get('kind') or 'bench')
        return abs((b or {}).get('score') or d.get('score') or 0) * 0.01

    def delta_line(self, sid):
        d = self.store.session(sid)
        if not d or d.get('score') is None:
            return ''
        parts = []
        b = self.store.baseline_for(d['bench_name'])
        noise = self.noise_for(d)
        if b and b['id'] != sid and b.get('score') is not None:
            dv = d['score'] - b['score']
            pct = f" ({100 * dv / b['score']:+.1f}%)" if b['score'] else ''
            parts.append(f"Δ vs baseline {dv:+.0f}{pct}" + (' = noise' if abs(dv) < noise else ''))
        pv = self.store.previous_same(d)
        if pv:
            dv = d['score'] - pv['score']
            parts.append(f"Δ vs previous same-setup run {dv:+.0f}" + (' = noise' if abs(dv) < noise else ''))
        return '  ·  '.join(parts)

    def on_rec_changed(self):
        self.strip.rec_changed()
        on = bool(self.sessions_page and self.sessions_page.sid)
        self.side_sess_btn.set_label('Stop session' if on else 'Start session')
        for c in ('suggested-action', 'destructive-action'):
            self.side_sess_btn.remove_css_class(c)
        self.side_sess_btn.add_css_class('destructive-action' if on else 'suggested-action')

    # ---------------- Phase 2: shell
    def fold(self, key, title):
        f = Fold(self, key, title)
        if not hasattr(self, 'folds'):
            self.folds = {}
        self.folds[key] = f
        return f.body

    def layout_sidebar(self):
        side = self.side
        for key in ['_helper'] + SIDEBAR_ORDER:
            if key == '_helper':
                continue
            f = self.folds.get(key)
            if f is not None and f.outer.get_parent() is None:
                side.append(f.outer)
        for key, f in self.folds.items():
            if f.outer.get_parent() is None:
                side.append(f.outer)

    def add_fold(self, key, title, before=None):
        body = self.fold(key, title)
        f = self.folds[key]
        if before and before in self.folds and self.folds[before].outer.get_parent() is self.side:
            prev = self.folds[before].outer.get_prev_sibling()
            self.side.insert_child_after(f.outer, prev)
        else:
            self.side.append(f.outer)
        return body

    def build_dock(self):
        """Amendment C §C3.2: fixed 328 px column; old fold bodies are re-parented, Details holds the rest"""
        F = self.folds
        dock = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        dock.add_css_class('zb-dock')
        self.dock = dock
        self.dock_groups = {}
        # helper bar (only when the helper is not running)
        dock.append(unparent(self.hbar))
        # toolbar
        tb = Gtk.Box(spacing=4)
        t = Gtk.Label(label='Controls', xalign=0, hexpand=True)
        t.add_css_class('zb-heading')
        tb.append(t)
        self.undo_btn = Gtk.Button(icon_name='zb-undo-symbolic', tooltip_text='Undo the last change (Ctrl+Z)', sensitive=False)
        self.undo_btn.add_css_class('flat')
        self.undo_btn.connect('clicked', lambda *_: self.undo_last())
        tb.append(self.undo_btn)
        dm = Gio.Menu()
        for k, lab in (('power', 'Power limits'), ('fans', 'Fans'), ('zencool', 'ZenCool'), ('all', 'All…')):
            dm.append(lab, f'win.defaults-{k}')
            a = Gio.SimpleAction.new(f'defaults-{k}', None)
            a.connect('activate', lambda *_a, k=k: self.back_to_defaults(k))
            self.add_action(a)
        dmb = Gtk.MenuButton(icon_name='zb-reset-symbolic', menu_model=dm, tooltip_text='Back to defaults')
        dmb.add_css_class('flat')
        tb.append(dmb)
        dock.append(tb)
        # Session
        g = group_box('Session')
        r = Gtk.Box(spacing=6)
        self.side_sess_name.set_hexpand(True)
        r.append(unparent(self.side_sess_name))
        self.side_sess_btn.set_label('Start')
        r.append(unparent(self.side_sess_btn))
        g.body.append(r)
        r = Gtk.Box(spacing=6)
        self.side_mark.set_hexpand(True)
        self.side_mark.set_placeholder_text('Marker note')
        r.append(unparent(self.side_mark))
        add = Gtk.Button(label='Add')
        add.connect('clicked', lambda *_: (self.recorder.marker(self.side_mark.get_text() or 'marker'), self.side_mark.set_text(''),
                                           self.toast('Marker added')))
        r.append(add)
        g.body.append(r)
        dock.append(g)
        self.dock_groups['session'] = g
        # Scenes (quick buttons)
        g = group_box('Scenes')
        self.scene_flow = Gtk.Grid(column_spacing=4, row_spacing=4, column_homogeneous=True)
        g.body.append(self.scene_flow)
        dock.append(g)
        self.dock_groups['scenes'] = g
        self.refresh_scene_buttons()
        # Power limits
        self.hold_chk.set_label('Hold')
        self.hold_chk.set_tooltip_text('Hold limits while ZenBench is open: re-apply them when something changes them back')
        g = group_box('Power limits', unparent(self.hold_chk))
        sg = Gtk.Box(spacing=0, homogeneous=False)
        sg.add_css_class('zb-seg')
        for name, lab in (('script', 'Script'), ('90_75', '75 / 90'), ('80_75', '75 / 80')):
            b = unparent(self.pw_btns[name])
            b.set_label(lab)
            for c in ('seg', 'seg-auto'):
                b.remove_css_class(c)
            b.set_hexpand(True)
            sg.append(b)
        more = Gio.Menu()
        for name, lab in (('90_65', '65 / 90 W'), ('90_55', '55 / 90 W'), ('90_45', '45 / 90 W'), ('75_75', '75 / 75 W'),
                          ('65_65', '65 / 65 W'), ('55_55', '55 / 55 W'), ('45_45', '45 / 45 W'), ('35_35', '35 / 35 W'),
                          ('90_75_t56', '75 / 90 W, window 56 s'), ('90_75_t28', '75 / 90 W, window 28 s')):
            more.append(lab, f'win.preset-{name}')
            a = Gio.SimpleAction.new(f'preset-{name}', None)
            a.connect('activate', lambda *_a, n=name: self.set_profile(n, 'button'))
            self.add_action(a)
        mb = Gtk.MenuButton(label='More', menu_model=more, tooltip_text='More presets')
        sg.append(mb)
        g.body.append(sg)
        g.body.append(unparent(self.pw_active))
        g.body.append(unparent(self.pw_info))
        g.body.append(unparent(self.pw_warn))
        unparent(self.pw_zones)
        r = Gtk.Box(spacing=6, homogeneous=True)
        self.custom_btn = Gtk.MenuButton(label='Custom…', tooltip_text='Set sustained and burst limits yourself')
        self.custom_btn.set_popover(self.build_custom_popover())
        r.append(self.custom_btn)
        self.tcc_btn = Gtk.MenuButton(label='Throttle point…', tooltip_text='Temperature where the CPU starts to slow itself down')
        self.tcc_btn.set_popover(self.build_tcc_popover())
        r.append(self.tcc_btn)
        g.body.append(r)
        dock.append(g)
        self.dock_groups['power'] = g
        # Fans
        both = Gtk.Box(spacing=0)
        both.add_css_class('zb-seg')
        bf, ba = self.fan_btns['fan']
        for b, lab in ((ba, 'Auto'), (bf, 'Full')):
            unparent(b).set_label(lab)
            for c in ('seg', 'seg-auto', 'seg-full'):
                b.remove_css_class(c)
            b.set_hexpand(False)
            both.append(b)
        g = group_box('Fans', both)
        self.fan_rpm_lbls = {}
        self.fan_policy_btns = {}
        for tag, name in (('fan1', 'Fan 1'), ('fan2', 'Fan 2')):
            r = Gtk.Box(spacing=8)
            lab = Gtk.Label(label=name, xalign=0, width_chars=4)
            lab.add_css_class('zb-label')
            r.append(lab)
            sgf = Gtk.Box(spacing=0, homogeneous=True, hexpand=True)
            sgf.add_css_class('zb-seg')
            bf, ba = self.fan_btns[tag]
            for b, l2 in ((ba, 'Auto'), (bf, 'Full')):
                unparent(b).set_label(l2)
                for c in ('seg', 'seg-auto', 'seg-full'):
                    b.remove_css_class(c)
                sgf.append(b)
            pb = Gtk.Button(label='Policy', tooltip_text='Switch between auto and full by temperature or power (Control → Laptop)')
            pb.connect('clicked', lambda _b, t=tag: self.fan_policy_toggle(t))
            sgf.append(pb)
            self.fan_policy_btns[tag] = pb
            r.append(sgf)
            rl = Gtk.Label(label='—', xalign=1, width_chars=7)
            rl.add_css_class('zb-num')
            r.append(rl)
            self.fan_rpm_lbls[tag] = rl
            g.body.append(r)
        g.body.append(unparent(self.fan_lbl))
        self.fan_lbl.remove_css_class('v')
        self.fan_lbl.add_css_class('zb-caption')
        dock.append(g)
        self.dock_groups['fans'] = g
        # ZenCool
        g = group_box('ZenCool')
        zs = Gtk.Box(spacing=0, homogeneous=True)
        zs.add_css_class('zb-seg')
        for m, lab in (('AUTO', 'Auto'), ('QUIET', 'Quiet'), ('MAX', 'Max'), ('FIX', 'Fixed')):
            b = unparent(self.zc_btns[m])
            b.set_label(lab)
            for c in ('seg', 'seg-auto'):
                b.remove_css_class(c)
            zs.append(b)
        cb = Gtk.Button(label='Curve', tooltip_text='Software curve (Control → ZenCool)')
        cb.connect('clicked', lambda *_: self.zc_mode('SW'))
        zs.append(cb)
        self.zc_btns['SW'] = cb
        g.body.append(zs)
        g.body.append(unparent(self.zc_fix_row))
        g.body.append(unparent(self.zc_probe_lbl))
        g.body.append(unparent(self.zc_heavy_lbl))
        g.body.append(unparent(self.zc_alarm_lbl))
        unparent(self.zc_state_lbl)
        dock.append(g)
        self.dock_groups['zencool'] = g
        # Details: legacy readouts in one fold
        det = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        det.add_css_class('zb-group')
        hdr = Gtk.Button()
        hdr.add_css_class('flat')
        hdr.add_css_class('foldhdr')
        hb_ = Gtk.Box(spacing=6)
        self.details_arrow = Gtk.Label(label='▸')
        hb_.append(self.details_arrow)
        t = Gtk.Label(label='Details', xalign=0, hexpand=True)
        t.add_css_class('zb-group-title')
        hb_.append(t)
        self.details_summary = Gtk.Label(xalign=1)
        self.details_summary.add_css_class('zb-group-summary')
        hb_.append(self.details_summary)
        hdr.set_child(hb_)
        det.append(hdr)
        self.details_body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, visible=False)
        self.details_stack = Gtk.Stack()
        sw_ = Gtk.StackSwitcher(stack=self.details_stack)
        sw_.add_css_class('zb-seg')
        self.details_body.append(sw_)
        for key, lab in (('live', 'Readings'), ('memory', 'Memory'), ('limits', 'Limits'), ('status', 'System'),
                         ('logger', 'CSV log')):
            body = F[key].body
            F[key].outer.remove(body)
            body.set_visible(True)
            self.details_stack.add_titled(body, key, lab)
        self.details_body.append(self.details_stack)
        det.append(self.details_body)
        hdr.connect('clicked', lambda *_: self.set_details(not self.details_body.get_visible()))
        dock.append(det)
        self.dock_groups['details'] = det
        self.set_details((self.settings.get('ui.folds') or {}).get('details', False), save=False)
        for key in ('session', 'scenes', 'power', 'fans', 'zencool'):
            open_ = (self.settings.get('ui.folds') or {}).get(key, True)
            self.dock_groups[key].body.set_visible(open_)
            gesture = Gtk.GestureClick()
            gesture.connect('released', lambda *_a, k=key: self.toggle_group(k))
            self.dock_groups[key].title_row.add_controller(gesture)
        self.dock_scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.dock_scroll.set_child(dock)
        self.sside = self.dock_scroll

    def toggle_group(self, key):
        b = self.dock_groups[key].body
        b.set_visible(not b.get_visible())
        f = dict(self.settings.get('ui.folds') or {})
        f[key] = b.get_visible()
        self.settings.set('ui.folds', f)

    def set_details(self, on, save=True):
        self.details_body.set_visible(on)
        self.details_arrow.set_text('▾' if on else '▸')
        if save:
            f = dict(self.settings.get('ui.folds') or {})
            f['details'] = on
            self.settings.set('ui.folds', f)

    def side_session_toggle(self):
        P = self.sessions_page
        if P.sid:
            P.stop()
        else:
            if self.side_sess_name.get_text().strip():
                P.name.set_text(self.side_sess_name.get_text().strip())
            P.start()

    def toggle_sidebar(self):
        v = not self.split.get_show_sidebar()
        self.split.set_show_sidebar(v)
        if not self.split.get_collapsed():
            self.settings.set('ui.sidebar_visible', v)

    def rerun_last(self):
        k = getattr(self, 'last_bench_key', None)
        if k and not self.bench:
            self.run_bench(k)
        elif not k:
            self.toast('No benchmark run yet')

    def apply_settings(self):
        self.recorder.commit_s = self.settings.get('recording.commit_s')
        if not self.split.get_collapsed():
            self.split.set_show_sidebar(self.settings.get('ui.sidebar_visible'))
        gw = self.settings.get('ui.graph_window_min')
        self.gwin_dd.set_selected({5: 0, 15: 1, 60: 2}.get(gw, 0))

    def on_graph_window(self):
        m = [5, 15, 60][self.gwin_dd.get_selected()]
        self.settings.set('ui.graph_window_min', m)
        per = self.sample_period() if self.interval else 1
        self.graph.view = max(10, int(m * 60 / max(1, per)))
        self.graph.period = per
        self.graph.queue_draw()

    def on_series(self):
        sel = [k for k, b in self.series_btns.items() if b.get_active()]
        self.graph.panes = sel
        self.settings.set('ui.graph_panes', sel)
        self.graph.queue_draw()

    MM_KEYS = (('w', 'Package W', '{:.1f}'), ('tc', 'CPU °C', '{:.0f}'), ('tb', 'Board °C', '{:.0f}'),
               ('peff', 'P eff MHz', '{:.0f}'), ('ram', 'RAM GB', '{:.1f}'), ('zc0', 'ZC probe 1 °C', '{:.1f}'),
               ('zcr', 'ZC rpm', '{:.0f}'))

    def reset_minmax(self):
        self.mm = {k: None for k, _, _ in self.MM_KEYS}
        self.mm_t0 = time.time()
        if hasattr(self, 'mm_lbl'):
            self.update_minmax_ui()

    def feed_minmax(self, s):
        zc = s.get('zc') or {}
        vals = {'w': s.get('w'), 'tc': s.get('tc'), 'tb': s.get('tb'), 'peff': s.get('peff'),
                'ram': (s.get('mem') or {}).get('used'), 'zc0': (zc.get('t') or [None])[0], 'zcr': zc.get('rpm')}
        self.mm_now = vals
        for k, v in vals.items():
            if v is None:
                continue
            m = self.mm.get(k)
            if m is None:
                self.mm[k] = [v, v, v, 1]
            else:
                m[0] = min(m[0], v); m[1] = max(m[1], v); m[2] += v; m[3] += 1

    def update_minmax_ui(self):
        lines = [f"{'since ' + time.strftime('%H:%M:%S', time.localtime(self.mm_t0)):<18}{'min':>9}{'max':>9}{'avg':>9}"]
        for k, lab, f in self.MM_KEYS:
            m = self.mm.get(k)
            if m is None:
                continue
            lines.append(f"{lab:<18}{f.format(m[0]):>9}{f.format(m[1]):>9}{f.format(m[2] / m[3]):>9}")
        self.mm_lbl.set_text('\n'.join(lines))
        if hasattr(self, 'mm_cells'):
            last = getattr(self, 'mm_now', {})
            for k, _t, f in self.MM_KEYS:
                m = self.mm.get(k)
                cells = self.mm_cells[k]
                vals = [last.get(k)] + ([m[0], m[2] / m[3], m[1]] if m else [None] * 3)
                for cell, v in zip(cells, vals):
                    cell.set_text('–' if v is None else f.format(v))

    def update_fold_summaries(self, s):
        F = self.folds
        F['live'].summary.set_text(f"{na(s.get('w'), '{:.0f}', ' W')} · {na(s.get('tc'), '{}', '°')}")
        F['memory'].summary.set_text(na((s.get('mem') or {}).get('used'), '{:.1f}', ' GB'))
        lim = s.get('limits') or {}
        F['limits'].summary.set_text(' '.join(n for n in LIMITS if lim.get(n)) or 'none')
        o = (self.power or {}).get('override')
        F['power'].summary.set_text(o['label'] if o else 'Script')
        F['fans'].summary.set_text(f"{na(s.get('rpm'))} / {na(s.get('f2rpm'))}")
        F['status'].summary.set_text(self.st['ac'].get_text())
        F['logger'].summary.set_text('REC' if self.log else '')
        if self.sessions_page:
            ev = self.recorder.recent[-3:][::-1]
            self.side_events.set_text('\n'.join(f"{time.strftime('%H:%M', time.localtime(e['t']))} {e['text']}" for e in ev))
            F['session'].summary.set_text('● REC' if self.sessions_page.sid else '')

    def alert_ctx(self):
        return {'hold_paused': bool((self.power or {}).get('override')) and self.hold_fail >= 3,
                'helper_stopped': self.helper_was_ready and not self.helper.ready,
                'zc_lost': bool(getattr(self, 'zencool', None) and self.zencool.lost_after_connect())}

    def feed_alerts(self, s):
        if self.helper.ready:
            self.helper_was_ready = True
        for a in self.alerts.feed(s, self.alert_ctx()):
            self.recorder.event('alert', a['severity'], a['text'], {'id': a['id']})
            if a['muted']:
                continue
            if not self.ui_visible() and self.settings.get('alerts.notify_hidden'):
                self.notify(a)
        self.strip.alerts_changed()

    def notify(self, a):
        self.notifications_sent = getattr(self, 'notifications_sent', 0) + 1
        n = Gio.Notification.new('ZenBench')
        n.set_body(a['text'])
        n.set_priority(Gio.NotificationPriority.HIGH if a['severity'] >= 2 else Gio.NotificationPriority.NORMAL)
        try:
            self.get_application().send_notification(f"zb-{a['id']}", n)
        except Exception:
            pass

    def on_event(self, e):
        self.graph.add_event(e['severity'], f"{time.strftime('%H:%M:%S', time.localtime(e['t']))} {e['text']}")

    def maintenance(self):
        # retention: one unit of work per idle callback
        def step():
            if self.closing:
                return False
            return self.store.maintenance_step(self.settings.get('data.full_res_days'), self.settings.get('data.event_days'))
        GLib.idle_add(step)
        return False

    def shortcut_mark(self):
        self.stack.set_visible_child_name('sess')
        self.sessions_page.mark_entry.grab_focus()

    def shortcut_find(self):
        if self.stack.get_visible_child_name() == 'sens':
            self.sensors_page.search.grab_focus()
        if self.stack.get_visible_child_name() == 'cmp':
            self.history.view_runs.set_active(True)
            self.history.filter.grab_focus()

    # ---------------- Phase 3: ZenCool
    def zc_sample(self, s):
        Z = self.zencool
        zt = [x for x in (s['zc'].get('t') or []) if x is not None]
        rule_on = self.settings.get('zencool.heavy_rule') and Z.state in ('connected', 'stale')
        if rule_on:
            self.zc_rule.heavy_w = self.settings.get('zencool.heavy_w')
            heavy = self.zc_rule.feed(s.get('w') if self.helper.ready else None, s.get('limits'), max(zt) if zt else None)
            if heavy and not self.zc_heavy:
                last = self.settings.get('zencool.last') or {}
                Z.held = {'mode': last.get('mode', 'AUTO'), 'fix': last.get('fix')}
                Z.cmd_mode('MAX', save=False, source='rule')
                self.recorder.event('zc_heavy_on', 0, f'Heavy work: blower at 100 % ({self.zc_rule.reason})')
            elif not heavy and self.zc_heavy:
                h = Z.held or {'mode': 'AUTO'}
                Z.held = None
                Z.cmd_mode(h['mode'], h.get('fix'), save=False, source='rule')
                self.recorder.event('zc_heavy_off', 0, 'Heavy work ended: your ZenCool setting is back')
            self.zc_heavy = heavy
        elif self.zc_heavy:
            self.zc_heavy = False
            h = Z.held or {'mode': 'AUTO'}
            Z.held = None
            Z.cmd_mode(h['mode'], h.get('fix'), save=False, source='rule')
        w8 = self.zc_rule.watts8 if (self.settings.get('zencool.heavy_rule') and self.settings.get('zencool.watts_filter_s')) else None
        Z.tick((w8 if w8 is not None else s.get('w')) if self.helper.ready else None)

    @staticmethod
    def zc_csv(s):
        zc = s.get('zc') or {}
        if not zc.get('connected'):
            return ['n/a'] * 8
        t = list(zc.get('t') or []) + [None] * 4
        return [('n/a' if v is None else f'{v:.1f}') for v in t[:4]] + [
            'n/a' if zc.get(k) is None else str(zc.get(k)) for k in ('rpm', 'duty', 'mode', 'alarm')]

    def zc_mode(self, m):
        if m == 'SW':
            from zb.core.swcurve import VRM_DEFAULT
            curves = self.settings.get('zencool.sw_curves') or [VRM_DEFAULT]
            last = self.settings.get('zencool.last') or {}
            cur = next((c for c in curves if c.get('id') == last.get('sw_curve')), curves[0])
            self.zencool.sw_metric = lambda n: __import__('zb.core.controllers', fromlist=['metric']).metric(n, self.last, {})
            self.zencool.sw_curve = cur
            self.zencool.cmd_mode('SW')
            self.zc_changed()
            return
        if m == 'FIX':
            self.zencool.cmd_mode('FIX', int(self.zc_fix.get_value()))
        else:
            self.zencool.cmd_mode(m)
        self.zc_changed()

    def zc_fix_changed(self):
        self.zc_fix_lbl.set_text(f'{self.zc_fix.get_value():.0f} %')
        if self.zc_fix_src:
            GLib.source_remove(self.zc_fix_src)

        def apply():
            self.zc_fix_src = None
            last = self.settings.get('zencool.last') or {}
            v = int(self.zc_fix.get_value())
            if last.get('mode') == 'FIX' and last.get('fix') != v:
                self.zencool.cmd_mode('FIX', v)
            elif last.get('mode') != 'FIX':
                self.settings.set('zencool.last', dict(last, fix=v))
            return False
        self.zc_fix_src = GLib.timeout_add(150, apply)

    def zc_changed(self):
        Z = getattr(self, 'zencool', None)
        if not Z or not hasattr(self, 'zc_state_lbl'):
            return
        con = Z.state in ('connected', 'stale')
        st = Z.status if con else {}
        last = self.settings.get('zencool.last') or {}
        want = (Z.held or {}).get('mode') if Z.held else last.get('mode', 'AUTO')
        self.zc_state_lbl.set_text(f"{Z.state_text().capitalize()}" + (f"  ·  {Z.fw}" if con and Z.fw else ''))
        for m, b in self.zc_btns.items():
            b.set_sensitive(con)
            (b.add_css_class if m == want else b.remove_css_class)('seg-on')
        self.zc_fix_row.set_visible(want == 'FIX')
        self.zc_fix_lbl.set_text(f'{self.zc_fix.get_value():.0f} %')
        names = self.settings.get('zencool.probe_names') or []
        t = st.get('t') or []
        probes = '   '.join(f"{names[i] if i < len(names) else f'Probe {i + 1}'} {('–' if v is None else f'{v:.1f} °C')}"
                           for i, v in enumerate(t))
        self.zc_probe_lbl.set_text((probes + '\n' if probes else '') +
                                   (f"Blower {st.get('rpm', '–')} rpm · {st.get('duty', '–')} % · firmware mode {st.get('mode', '–')}" if con else ''))
        self.zc_heavy_lbl.set_visible(bool(self.zc_heavy))
        if self.zc_heavy:
            self.zc_heavy_lbl.set_text('Heavy work: blower at 100 %. Your setting returns when the load ends.')
        snap = Z.snapshot()
        names_al = [n for n, b in (('STALL', 0), ('no rpm signal', 1), ('no probe', 2), ('HOT ≥ 75 °C', 3)) if (snap['alarm'] or 0) >> b & 1] if con else []
        self.zc_alarm_lbl.set_visible(bool(names_al))
        self.zc_alarm_lbl.set_text('ZenCool alarm: ' + ', '.join(names_al))
        if 'zencool' in getattr(self, 'folds', {}):
            tz = [x for x in t if x is not None]
            self.folds['zencool'].summary.set_text((f"{max(tz):.1f}° · {st.get('rpm', '–')} rpm" if tz else Z.state_text()) if con else Z.state_text())

    # ---------------- Phase 4: controllers glue
    def log_error(self, where, e):
        import traceback
        key = f'{where}:{e!r}'
        seen = getattr(self, '_errs', set())
        self._errs = seen
        if key in seen:
            return
        seen.add(key)
        try:
            d = os.path.join(GLib.get_user_cache_dir(), 'zenbench')
            os.makedirs(d, exist_ok=True)
            p = os.path.join(d, 'errors.log')
            if os.path.exists(p) and os.path.getsize(p) > 256 * 1024:
                os.replace(p, p + '.1')
            with open(p, 'a') as f:
                f.write(time.strftime('%Y-%m-%d %H:%M:%S ') + key + '\n' + traceback.format_exc() + '\n')
        except OSError:
            pass

    def ctrl_current(self, k):
        P = self.power or {}
        L = self.last or {}
        if k == 'power':
            o = P.get('override')
            if not o:
                return 'script'
            if o['name'] in ('custom', 'ai'):
                t = o.get('target') or {}
                return {'pl1': t.get('pl1'), 'pl2': t.get('pl2'), 'tau': int(t.get('tau') or 448)}
            return o['name']
        if k == 'tcc':
            ov = (P.get('tcc') or {}).get('override')
            return ov['offset'] if ov else 'default'
        if k == 'epp':
            return ((P.get('epp') or {}).get('override') and (P.get('epp') or {}).get('value')) or 'default'
        if k == 'hold':
            return self.hold_chk.get_active()
        if k in ('fan1', 'fan2'):
            if self.policy.active.get(k):
                return 'policy'
            m = {0: 'full', 2: 'auto'}.get(L.get('fan')) if k == 'fan1' else L.get('f2mode')
            return m
        if k == 'charge':
            try:
                return int(self.chg_lbl.get_text().split()[0])
            except (ValueError, IndexError):
                return None
        last = self.settings.get('zencool.last') or {}
        if k == 'zc_mode':
            return last.get('mode', 'AUTO')
        if k == 'zc_fix':
            return last.get('fix', 50)
        if k == 'zc_curve':
            return list(last.get('curve') or [45, 60])
        if k == 'zc_watts':
            return self.settings.get('zencool.send_watts')
        if k == 'zc_sw_curve':
            return last.get('sw_curve')
        return None

    def actuate(self, k, v, done):
        """the one place a controller value becomes a helper / device command"""
        def helper_done(msg):
            ok = bool(msg and msg.get('ok'))
            if msg and msg.get('power'):
                self.power = msg['power']
            done(ok, None if ok else reason((msg or {}).get('error') or 'helper not running'))
        if k == 'power':
            if isinstance(v, dict):
                self.set_power_custom(v['pl1'], v['pl2'], v['tau'], 'scene', cb=helper_done)
            else:
                self.set_profile(v, 'scene', cb=helper_done)
        elif k == 'tcc':
            self.set_tcc(v, 'scene', cb=helper_done)
        elif k == 'epp':
            if v == 'default':
                self.helper.request('epp_restore', helper_done)
            else:
                self.helper.request('epp_set', helper_done, name=v)
        elif k == 'hold':
            self.hold_chk.set_active(bool(v))
            done(True)
        elif k in ('fan1', 'fan2'):
            if v == 'policy':
                self.policy.set_active(k, True)
                done(True)
            else:
                self.policy.set_active(k, False)
                self.fan(f'{k}_{v}', cb=lambda ok: done(ok, None if ok else 'the fan did not switch'), source='scene')
        elif k == 'charge':
            self.helper.request('charge_limit', helper_done, value=v)
        elif k.startswith('zc_'):
            Z = getattr(self, 'zencool', None)
            if not Z or Z.state not in ('connected', 'stale'):
                if k == 'zc_watts':
                    self.settings.set('zencool.send_watts', bool(v))
                    return done(True)
                return done(False, 'ZenCool is not connected')
            if k == 'zc_mode':
                m, fx = (v if isinstance(v, tuple) else (v, None))
                done(Z.cmd_mode(m, fx), None)
            elif k == 'zc_curve':
                done(Z.cmd_curve(v[0], v[1]), 'curve not allowed')
            elif k == 'zc_watts':
                self.settings.set('zencool.send_watts', bool(v))
                done(True)
            elif k == 'zc_sw_curve':
                cur = next((c for c in (self.settings.get('zencool.sw_curves') or []) if c.get('id') == v), None)
                Z.sw_curve = cur
                done(True)
            self.zc_changed()
        else:
            done(False, 'unknown control')

    def scenes(self):
        return self.settings.get('scenes') or [dict(x) for x in DEFAULT_SCENES]

    def refresh_scene_buttons(self):
        fl = self.scene_flow
        while (c := fl.get_first_child()) is not None:
            fl.remove(c)
        for i, sc in enumerate([x for x in self.scenes() if x.get('quick')][:6]):
            b = Gtk.Button(tooltip_text=sc['name'] + ': ' + describe(sc.get('set') or {}), hexpand=True)
            lab = Gtk.Label(label=sc['name'], ellipsize=Pango.EllipsizeMode.END, max_width_chars=10)
            b.set_child(lab)
            b.connect('clicked', lambda _b, sc=sc: self.apply_scene(sc))
            fl.attach(b, i % 3, i // 3, 1, 1)

    def apply_scene(self, sc, source='user'):
        def done(res):
            bad = [(k, r[1]) for k, r in res.items() if r[0] not in ('ok',)]
            self.toast(f"{sc['name']}: applied" if not bad else
                       f"{sc['name']}: {len(res) - len(bad)} applied, " + '; '.join(f'{k} {e}' for k, e in bad[:2]), timeout=6)
            self.update_undo()
        self.ctrl.apply(dict(sc.get('set') or {}), source=source, name=sc['name'], done=done)

    def update_undo(self):
        if hasattr(self, 'undo_btn'):
            u = self.ctrl.undo
            self.undo_btn.set_sensitive(bool(u))
            self.undo_btn.set_tooltip_text(f"Undo: {u[-1]['controller']} back to {u[-1]['before']}" if u else 'Nothing to undo')

    def undo_last(self):
        if self.ctrl.undo_last(done=lambda r: self.update_undo()):
            self.toast('Undone')
        self.update_undo()

    def back_to_defaults(self, what):
        def go():
            if what in ('power', 'all'):
                self.set_profile('script', 'button')
            if what in ('fans', 'all'):
                self.policy.set_active('fan1', False)
                self.policy.set_active('fan2', False)
                self.fan('fan_auto')
            if what in ('zencool', 'all') and getattr(self, 'zencool', None):
                self.zencool.cmd_mode('AUTO')
                self.zencool.cmd_curve(45, 60)
                self.settings.set('zencool.send_watts', True)
        if what == 'all':
            d = Adw.AlertDialog(heading='Restore all defaults?',
                                body='Power returns to your script, fans to auto, ZenCool to auto.')
            d.add_response('cancel', 'Cancel')
            d.add_response('ok', 'Restore')
            d.set_default_response('cancel')
            d.set_close_response('cancel')
            d.connect('response', lambda _d, r: r == 'ok' and go())
            d.present(self)
        else:
            go()

    def fan_policy_toggle(self, tag):
        on = not self.policy.active.get(tag)
        self.ctrl.apply({tag: 'policy' if on else 'auto'}, source='user')
        self.toast(f"{tag.replace('fan', 'Fan ')}: {'policy on' if on else 'auto'}")

    def set_power_custom(self, pl1, pl2, tau, why, cb=None):
        if not self.helper.ready:
            if cb:
                cb(None)
            return
        if why in ('button', 'live'):
            self.hold_count, self.hold_fail, self.hold_when = 0, 0, None

        def done(msg, retried=[False]):
            if msg and msg.get('error') == 'busy' and not retried[0]:
                retried[0] = True
                GLib.timeout_add(250, lambda: (self.helper.request('power_set', done, pl1=pl1, pl2=pl2, tau=tau), False)[1])
                return
            if msg and msg.get('power'):
                self.power = msg['power']
            t = time.strftime('%H:%M:%S')
            if msg and msg.get('ok'):
                if why == 'hold':
                    self.hold_fail = 0
                else:
                    self.pw_msg = f'Applied {t}'
            elif msg and msg.get('mismatch'):
                z = (msg.get('zones') or {}).get('mmio') or {}
                self.pw_msg = f"Sent, but the laptop reports {fmt.limits(z.get('pl1'), z.get('pl2'))}."
            else:
                if why == 'hold':
                    self.hold_fail += 1
                self.pw_msg = 'Not applied: ' + reason((msg or {}).get('error') or 'helper not running')
            self.update_power_ui()
            if cb:
                cb(msg)
            for f in getattr(self, 'power_listeners', []):
                f(msg)
        self.helper.request('power_set', done, pl1=float(pl1), pl2=float(pl2), tau=int(tau))

    def set_tcc(self, v, why, cb=None):
        if v == 'default':
            self.helper.request('tcc_restore', lambda m: (self.after_tcc(m, why), cb and cb(m)))
        else:
            self.helper.request('tcc_set', lambda m: (self.after_tcc(m, why), cb and cb(m)), offset=int(v))

    def after_tcc(self, m, why):
        if m and m.get('power'):
            self.power = m['power']
        self.tcc_msg = (f"Applied {time.strftime('%H:%M:%S')}" if m and m.get('ok') else
                        'Not applied: ' + reason((m or {}).get('error') or 'helper not running'))
        if hasattr(self, 'tcc_state'):
            self.tcc_state.set_text(self.tcc_msg)

    def build_custom_popover(self):
        pop = Gtk.Popover()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=10, margin_bottom=10,
                      margin_start=12, margin_end=12)
        box.set_size_request(300, -1)
        t = Gtk.Label(label='Custom limits', xalign=0)
        t.add_css_class('zb-heading')
        box.append(t)
        ext = self.settings.get('power.extended_range') or False
        self.cust = {}
        for key, lab, lo, hi, val in (('pl1', 'Sustained', 5, 95 if ext else 75, 75), ('pl2', 'Burst', 5, 115 if ext else 90, 90)):
            r = Gtk.Box(spacing=6)
            l_ = Gtk.Label(label=lab, xalign=0, width_chars=9)
            l_.add_css_class('zb-label')
            r.append(l_)
            sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, lo, hi, 0.5)
            sc.set_hexpand(True)
            sc.set_draw_value(False)
            sc.set_value(val)
            sc.add_mark(75 if key == 'pl1' else 90, Gtk.PositionType.BOTTOM, 'script')
            sp = Gtk.SpinButton.new_with_range(lo, hi, 0.5)
            sp.set_digits(1)
            sp.set_value(val)
            sc.connect('value-changed', lambda w, k=key: self.cust_changed(k, w.get_value(), 'scale'))
            sp.connect('value-changed', lambda w, k=key: self.cust_changed(k, w.get_value(), 'spin'))
            r.append(sc)
            r.append(sp)
            r.append(Gtk.Label(label='W'))
            box.append(r)
            self.cust[key] = (sc, sp)
        r = Gtk.Box(spacing=6)
        l_ = Gtk.Label(label='Window', xalign=0, width_chars=9)
        l_.add_css_class('zb-label')
        r.append(l_)
        self.cust_tau = Gtk.DropDown.new_from_strings([f'{t} s' for t in (1, 2, 4, 8, 16, 28, 56, 112, 224, 448)])
        self.cust_tau.set_selected(9)
        self.cust_tau.connect('notify::selected', lambda *_: self.cust_changed(None, None, 'tau'))
        r.append(self.cust_tau)
        self.cust_live = Gtk.Switch(active=self.settings.get('power.live') is not False, valign=Gtk.Align.CENTER)
        r.append(Gtk.Label(label='Live', hexpand=True, xalign=1))
        r.append(self.cust_live)
        box.append(r)
        r = Gtk.Box(spacing=6)
        self.cust_state = Gtk.Label(xalign=0, hexpand=True, wrap=True)
        self.cust_state.add_css_class('zb-statechip')
        r.append(self.cust_state)
        ap = Gtk.Button(label='Apply')
        ap.connect('clicked', lambda *_: self.cust_send())
        r.append(ap)
        box.append(r)
        cap = Gtk.Label(xalign=0, wrap=True)
        cap.add_css_class('zb-caption')
        box.append(cap)
        pop.set_child(box)

        def ranges(*_):
            ext_ = bool(self.settings.get('power.extended_range'))
            for k, hi in (('pl1', 95 if ext_ else 75), ('pl2', 115 if ext_ else 90)):
                sc, sp = self.cust[k]
                sc.set_range(5, hi)
                sp.set_range(5, hi)
            cap.set_text('Range 5–95 / 115 W (extended).' if ext_ else
                         'Range 5–75 / 90 W. For more: Settings (Ctrl+,) → Advanced → Extended power range.')
        ranges()
        pop.connect('show', ranges)
        self.cust_src = None
        self._cust_sync = False
        return pop

    def cust_changed(self, key, v, src):
        if self._cust_sync:
            return
        self._cust_sync = True
        if key:
            sc, sp = self.cust[key]
            (sp if src == 'scale' else sc).set_value(v)
            p1, p2 = self.cust['pl1'][0].get_value(), self.cust['pl2'][0].get_value()
            if key == 'pl1' and p1 > p2:
                self.cust['pl2'][0].set_value(p1); self.cust['pl2'][1].set_value(p1)
            if key == 'pl2' and p2 < p1:
                self.cust['pl1'][0].set_value(p2); self.cust['pl1'][1].set_value(p2)
        self._cust_sync = False
        if self.cust_src:
            GLib.source_remove(self.cust_src)
            self.cust_src = None
        if self.cust_live.get_active():
            self.cust_state.set_text('Sending in a moment…')
            self.cust_src = GLib.timeout_add(400, lambda: (self.cust_send(), False)[1])
        else:
            self.cust_state.set_text('Not sent')

    def cust_send(self):
        self.cust_src = None
        p1 = round(self.cust['pl1'][0].get_value() * 2) / 2
        p2 = round(self.cust['pl2'][0].get_value() * 2) / 2
        tau = (1, 2, 4, 8, 16, 28, 56, 112, 224, 448)[self.cust_tau.get_selected()]
        before = self.ctrl_current('power')
        self.cust_state.set_text('Sending…')

        def cb(msg):
            if msg and msg.get('ok'):
                self.cust_state.set_text(f"Applied {time.strftime('%H:%M:%S')}")
                self.ctrl.push_undo('power', before, {'pl1': p1, 'pl2': p2, 'tau': tau}, 'user')
                self.ctrl.manual_change('power')
                self.update_undo()
            else:
                self.cust_state.set_text(self.pw_msg)
        self.set_power_custom(p1, p2, tau, 'live', cb=cb)

    def build_tcc_popover(self):
        pop = Gtk.Popover()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=10, margin_bottom=10,
                      margin_start=12, margin_end=12)
        box.set_size_request(300, -1)
        t = Gtk.Label(label='Throttle point', xalign=0)
        t.add_css_class('zb-heading')
        box.append(t)
        r = Gtk.Box(spacing=6)
        self.tcc_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 85, 100, 1)
        self.tcc_scale.set_hexpand(True)
        self.tcc_scale.set_draw_value(False)
        self.tcc_scale.set_value(98)
        self.tcc_val = Gtk.Label(label='98 °C', width_chars=6)
        self.tcc_val.add_css_class('zb-num')
        r.append(self.tcc_scale)
        r.append(self.tcc_val)
        box.append(r)
        self.tcc_state = Gtk.Label(xalign=0, wrap=True)
        self.tcc_state.add_css_class('zb-statechip')
        box.append(self.tcc_state)
        r = Gtk.Box(spacing=6)
        dflt = Gtk.Button(label='Default')
        dflt.connect('clicked', lambda *_: self.set_tcc('default', 'button'))
        r.append(dflt)
        box.append(r)
        cap = Gtk.Label(label='The CPU slows itself down at this temperature. Lower = cooler and slower.', xalign=0, wrap=True)
        cap.add_css_class('zb-caption')
        box.append(cap)
        pop.set_child(box)
        self.tcc_src = None

        def changed(sc):
            tj = (((self.power or {}).get('tcc') or {}).get('tjmax')) or 100
            v = int(sc.get_value())
            self.tcc_val.set_text(f'{v} °C')
            if self.tcc_src:
                GLib.source_remove(self.tcc_src)
            off = max(0, min(15, tj - v))
            self.tcc_state.set_text('Sending in a moment…')
            self.tcc_src = GLib.timeout_add(400, lambda: (setattr(self, 'tcc_src', None), self.set_tcc(off, 'live'), False)[2])
        self.tcc_scale.connect('value-changed', changed)
        return pop

    def on_close(self, *_):
        if getattr(self, 'exploring', False) and not getattr(self, 'close_ok', False):
            d = Adw.AlertDialog(heading='Calibration is running', body='Stop it and quit? Your script and automatic fans come back.')
            d.add_response('cancel', 'Keep running')
            d.add_response('quit', 'Stop and quit')
            d.set_response_appearance('quit', Adw.ResponseAppearance.DESTRUCTIVE)
            d.set_close_response('cancel')

            def resp(_d, r):
                if r == 'quit':
                    self.close_ok = True
                    self.helper.request('explore_stop', lambda m: self.close())
                    GLib.timeout_add(1500, lambda: (self.close(), False)[1])
            d.connect('response', resp)
            d.present(self)
            return True
        self.cleanup()
        try:
            if self.ai_page.calib.load:
                self.ai_page.calib.load.stop()
        except Exception:
            pass
        if getattr(self, 'dialog', None):
            self.dialog.force_close()                  # an open dialog would block the window from closing
            self.dialog = None
        return False

