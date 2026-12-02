"""UI shell pieces: foldable sidebar groups, header menu, Settings / Health / Shortcuts dialogs, theme."""
import os, shutil, subprocess, sqlite3
from zb.ui import HAVE_CAIRO  # noqa: F401
from gi.repository import Gtk, Adw, Gio, GLib, Pango
from zb.core.common import CFG_DIR, CFG_FILE, na
from zb.perf import PERF

DEFAULT_FOLDS = {'session': True, 'scenes': True, 'power': True, 'fans': True, 'zencool': True, 'live': False,
                 'memory': False, 'limits': False, 'status': False, 'logger': False, 'ai': True}
SIDEBAR_ORDER = ['session', 'scenes', 'power', 'fans', 'zencool', 'live', 'memory', 'limits', 'status', 'logger']


class Fold:
    """a sidebar group with a clickable header; `body` is what the old group() returned"""
    def __init__(self, win, key, title):
        self.win, self.key = win, key
        self.outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.outer.add_css_class('group')
        self.btn = Gtk.Button()
        self.btn.add_css_class('flat')
        self.btn.add_css_class('foldhdr')
        hb = Gtk.Box(spacing=6)
        self.arrow = Gtk.Label(label='▾')
        t = Gtk.Label(label=title, xalign=0, hexpand=True)
        t.add_css_class('gtitle')
        self.summary = Gtk.Label(xalign=1, ellipsize=Pango.EllipsizeMode.END, max_width_chars=22)
        self.summary.add_css_class('k')
        hb.append(self.arrow)
        hb.append(t)
        hb.append(self.summary)
        self.btn.set_child(hb)
        self.btn.connect('clicked', lambda *_: self.toggle())
        self.outer.append(self.btn)
        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        self.outer.append(self.body)
        folds = win.settings.get('ui.folds') or {}
        self.set_open(folds.get(key, DEFAULT_FOLDS.get(key, True)), save=False)

    def set_open(self, on, save=True):
        self.body.set_visible(on)
        self.arrow.set_text('▾' if on else '▸')
        self.summary.set_visible(not on)
        if save:
            f = dict(self.win.settings.get('ui.folds') or {})
            f[self.key] = on
            self.win.settings.set('ui.folds', f)

    def is_open(self):
        return self.body.get_visible()

    def toggle(self):
        self.set_open(not self.is_open())


def apply_theme(settings):
    sm = Adw.StyleManager.get_default()
    sm.set_color_scheme({'dark': Adw.ColorScheme.FORCE_DARK, 'light': Adw.ColorScheme.FORCE_LIGHT}.get(
        settings.get('ui.theme'), Adw.ColorScheme.DEFAULT))


def header_menu(win):
    m = Gio.Menu()
    m.append('Settings   (Ctrl+,)', 'win.settings')
    m.append('Health', 'win.health')
    m.append('Keyboard shortcuts   (F1)', 'win.shortcuts')
    m.append('Open data folder', 'win.datafolder')
    m.append('About ZenBench', 'win.about')
    for name, fn in (('settings', lambda: settings_dialog(win)), ('health', lambda: health_dialog(win)),
                     ('shortcuts', lambda: shortcuts_dialog(win)), ('datafolder', lambda: open_folder(CFG_DIR)),
                     ('about', lambda: about_dialog(win))):
        a = Gio.SimpleAction.new(name, None)
        a.connect('activate', lambda *_a, f=fn: f())
        win.add_action(a)
    mb = Gtk.MenuButton(icon_name='open-menu-symbolic', menu_model=m, tooltip_text='Menu')
    return mb


def open_folder(path):
    os.makedirs(path, exist_ok=True)
    try:
        Gio.AppInfo.launch_default_for_uri(GLib.filename_to_uri(path), None)
    except GLib.Error:
        pass


def about_dialog(win):
    d = Adw.AboutDialog(application_name='ZenBench', version='2.0', developer_name='ZenBench',
                        comments='Benchmarks, monitoring, cooling control and AI tuning for the ZenBook 14X OLED (UX5401ZA).')
    d.present(win)


# ---------------- Settings (Adw.PreferencesDialog), generic rows over Settings keys
SETTINGS_SPEC = [
    ('General', 'Appearance', [('ui.theme', 'Theme', ('dark', 'light', 'system')),
                               ('ui.sidebar_visible', 'Show sidebar (F9)', bool),
                               ('ui.graph_window_min', 'Live graph window (min)', (5, 15, 60))]),
    ('General', 'Folders', [('paths.csv_dir', 'CSV folder', str), ('paths.png_dir', 'Graph PNG folder', str),
                            ('paths.reports_dir', 'Reports folder', str)]),
    ('Recording', 'Sessions', [('recording.commit_s', 'Write to disk every (s)', (10, 120, 5)),
                               ('recording.app_cpu', 'Record CPU time per app', bool),
                               ('recording.pinned_sensors', 'Record pinned sensors', bool),
                               ('sessions.restore_scene', 'Restore state after a session scene', bool)]),
    ('Benchmarks', 'Runs', [('bench.cooldown_enabled', 'Wait for cooldown before a run', bool),
                            ('bench.cooldown_c', 'Cooldown target (°C)', (35, 70, 1)),
                            ('bench.cooldown_timeout_s', 'Cooldown timeout (s)', (60, 1800, 30)),
                            ('bench.repeat', 'Repeat each run', (1, 10, 1)),
                            ('bench.restore_scene', 'Restore state after a benchmark scene', bool),
                            ('validity.start_temp_c', 'Validity: max start temperature (°C)', (35, 80, 1)),
                            ('validity.pre_load_pct', 'Validity: max background load (%)', (1, 50, 1))]),
    ('Alerts', 'Notifications', [('alerts.notify_hidden', 'Desktop notification when ZenBench is hidden', bool)]),
    ('ZenCool', 'Controller', [('zencool.enabled', 'Use the ZenCool controller', bool),
                               ('zencool.port', 'Port ("auto" or /dev/tty…)', str),
                               ('zencool.send_watts', 'Send CPU watts to the controller', bool),
                               ('zencool.apply_on_connect', 'Apply last mode on connect', bool),
                               ('zencool.on_exit', 'On exit', ('auto', 'keep', 'max')),
                               ('zencool.heavy_rule', 'Blower 100 % during heavy work', bool),
                               ('zencool.heavy_w', 'Heavy work from (W, 30 s avg)', (25, 60, 1)),
                               ('zencool.keep_when_closed', 'Keep the heavy rule when ZenBench is closed', bool)]),
    ('Data', 'Retention', [('data.full_res_days', 'Keep full-resolution samples (days)', (1, 365, 1)),
                           ('data.event_days', 'Keep events outside sessions (days)', (1, 365, 1))]),
    ('Advanced', 'Power', [('power.extended_range', 'Extended power range (sustained up to 95 W, burst up to 115 W)', bool)]),
    ('Advanced', 'Rendering', [('ui.renderer', 'Renderer (restart)', ('default', 'cairo'))]),
    ('Advanced', 'AI', [('ai.resume_on_start', 'Restore the last AI mode at start', bool),
                        ('ai.notify_recommend', 'Notify when a better profile is found', bool),
                        ('ai.session_minutes', 'Default learning session (min)', (10, 60, 5))]),
]


def settings_dialog(win):
    S = win.settings
    d = Adw.PreferencesDialog(title='Settings')
    pages = {}
    for page, grp, rows in SETTINGS_SPEC:
        if page not in pages:
            p = Adw.PreferencesPage(title=page, icon_name='preferences-system-symbolic')
            d.add(p)
            pages[page] = p
        g = Adw.PreferencesGroup(title=grp)
        pages[page].add(g)
        for key, label, kind in rows:
            g.add(_row(win, key, label, kind))
    d.connect('closed', lambda *_: (apply_theme(S), win.apply_settings()))
    win.dialog = d
    d.present(win)
    return d


def _row(win, key, label, kind):
    S = win.settings
    v = S.get(key)
    if kind is bool:
        r = Adw.SwitchRow(title=label, active=bool(v))
        r.connect('notify::active', lambda w, _p: S.set(key, w.get_active()))
    elif kind is str:
        r = Adw.EntryRow(title=label, text=str(v or ''))
        r.connect('changed', lambda w: S.set(key, w.get_text()))
    elif isinstance(kind, tuple) and len(kind) == 3 and all(isinstance(x, (int, float)) for x in kind):
        lo, hi, st = kind
        r = Adw.SpinRow.new_with_range(lo, hi, st)
        r.set_title(label)
        r.set_value(v if isinstance(v, (int, float)) else lo)
        r.connect('notify::value', lambda w, _p: S.set(key, int(w.get_value()) if float(st).is_integer() else w.get_value()))
    else:
        opts = [str(x) for x in kind]
        r = Adw.ComboRow(title=label, model=Gtk.StringList.new(opts))
        if str(v) in opts:
            r.set_selected(opts.index(str(v)))
        r.connect('notify::selected', lambda w, _p: S.set(key, kind[w.get_selected()]))
    r.set_tooltip_text(key)
    return r


# ---------------- Health
def user_checks(win):
    out = []

    def c(i, ok, text):
        out.append({'id': i, 'ok': ok, 'text': text})
    h = win.helper
    c('helper', h.ready, f'root helper running (version {h.version})' if h.ready else 'root helper not running: click Start helper')
    if h.ready and h.version is None:
        c('helper_version', False, 'helper is older than the app: run install.sh')
    try:
        r = win.store.db.execute('PRAGMA quick_check').fetchone()[0]
        c('db', r == 'ok' and not win.store.fallback, 'database ok' if r == 'ok' and not win.store.fallback
          else (win.store.fallback or f'database check: {r}'))
    except sqlite3.Error as e:
        c('db', False, f'database error: {e}')
    from zb.core.benchdefs import bench_def, missing_exe
    miss = []
    for k in ('cb3', 'stress'):
        b = bench_def(k, win.cfg, 10)
        m = missing_exe(b['need'])
        if m:
            miss.append(m)
    c('bench_paths', not miss, 'benchmark programs found' if not miss else 'missing: ' + ', '.join(miss) + ' (folder button)')
    zb = subprocess.run(['pgrep', '-x', 'zbmon'], capture_output=True).returncode == 0 if shutil.which('pgrep') else False
    c('zbmon', not zb, 'old zbmon not running' if not zb else 'old zbmon is running: everything it shows is now on the Sensors page')
    zc = getattr(win, 'zencool', None)
    if zc is not None:
        for item in zc.health():
            out.append(item)
    if getattr(win, 'zb_brain', False):
        c('zenbrain', False, 'zenbrain is running and controls the power limits (disable zenbrain.service)')
    return out


def health_dialog(win):
    d = Adw.AlertDialog(heading='Health', body='Checks of the helper, hardware access and ZenBench itself.')
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    lbl = Gtk.Label(xalign=0, selectable=True, label='Checking…')
    lbl.add_css_class('table')
    box.append(lbl)
    sw = Gtk.ScrolledWindow(min_content_height=420, min_content_width=640)
    sw.set_child(box)
    d.set_extra_child(sw)
    d.add_response('ok', 'Close')
    d.set_close_response('ok')
    win.dialog = d
    d.connect('closed', lambda *_: setattr(win, 'dialog', None))
    state = {'helper': None}

    def render():
        mark = {True: '🟢', False: '🔴', None: '🟡'}
        lines = ['ZENBENCH']
        for c in user_checks(win):
            lines.append(f"{mark[c['ok']]}  {c['text']}")
        lines.append('')
        lines.append('ROOT HELPER')
        hc = state['helper']
        if hc is None:
            lines.append('🟡  waiting for the helper…' if win.helper.ready else '🟡  helper not running')
        else:
            for c in hc:
                lines.append(f"{mark[c['ok']]}  {c['text']}")
        lines.append('')
        lines.append('BUDGET (now)')
        lines.append(f"overhead            {win.oh_lbl.get_text()}")
        lines.append(f"sample period       {win.sample_period()} s, level {getattr(win, 'sample_level', 'full')}")
        for k in ('ticks', 'helper_requests', 'label_updates', 'queue_draws', 'file_reads', 'spawns', 'config_writes'):
            lines.append(f"{k:<20}{PERF[k]}")
        lbl.set_text('\n'.join(lines))
        win.health_lines = lines

    def got(msg):
        state['helper'] = (msg or {}).get('checks') or [{'ok': False, 'text': 'helper did not answer health'}]
        render()
    render()
    win.helper.request('health', got)
    d.present(win)
    return d


# ---------------- shortcuts
SHORTCUTS = [('Ctrl+PgUp / PgDn', 'previous / next page'),
             ('Alt+L S B H A N C I M', 'Live, Sessions, Benchmarks, History, Mod Lab, Sensors, Control, AI, Memory'),
             ('Ctrl+R', 'start / stop session'), ('Ctrl+M', 'add marker'), ('Ctrl+L', 'start / stop CSV logger'),
             ('Ctrl+B', 're-run last benchmark'), ('Ctrl+F', 'filter (History, Sensors)'), ('Ctrl+E', 'export selected run'),
             ('Ctrl+K', 'command palette'), ('Ctrl+Z', 'undo the last change'), ('Ctrl+,', 'Settings'), ('F1', 'this window'), ('F8 / Shift+F8', 'pause AI auto / back to my script'),
             ('F9', 'toggle sidebar'), ('Ctrl+Q', 'quit'), ('Ctrl+Shift+C / A', 'terminal copy / select all')]


def shortcuts_dialog(win):
    d = Adw.AlertDialog(heading='Keyboard shortcuts', body='AZERTY-safe: letters, comma, function and navigation keys only.')
    lbl = Gtk.Label(xalign=0, label='\n'.join(f'{k:<24}{v}' for k, v in SHORTCUTS))
    lbl.add_css_class('table')
    d.set_extra_child(lbl)
    d.add_response('ok', 'Close')
    win.dialog = d
    d.connect('closed', lambda *_: setattr(win, 'dialog', None))
    d.present(win)
    return d


def install_shortcuts(win):
    sc = Gtk.ShortcutController(scope=Gtk.ShortcutScope.GLOBAL)
    win.shortcut_log = []

    def add(trigger, name, fn):
        def cb(*_):
            win.shortcut_log.append(name)
            fn()
            return True
        sc.add_shortcut(Gtk.Shortcut(trigger=Gtk.ShortcutTrigger.parse_string(trigger), action=Gtk.CallbackAction.new(cb)))
    pages = ['log', 'sess', 'bench', 'cmp', 'lab', 'sens', 'ctl', 'ai', 'mem']

    def page_step(d):
        names = [n for n in pages if n in win.pages]
        cur = win.stack.get_visible_child_name()
        i = names.index(cur) if cur in names else 0
        win.stack.set_visible_child_name(names[(i + d) % len(names)])
    add('<Control>Page_Up', 'prev_page', lambda: page_step(-1))
    add('<Control>Page_Down', 'next_page', lambda: page_step(1))
    for key, page in (('l', 'log'), ('s', 'sess'), ('b', 'bench'), ('h', 'cmp'), ('a', 'lab'), ('n', 'sens'),
                      ('c', 'ctl'), ('i', 'ai'), ('m', 'mem')):
        add(f'<Alt>{key}', f'page_{page}', lambda p=page: p in win.pages and win.stack.set_visible_child_name(p))
    add('<Control>r', 'session', lambda: (win.sessions_page.stop() if win.sessions_page.sid else win.sessions_page.start()))
    add('<Control>m', 'marker', win.shortcut_mark)
    add('<Control>l', 'logger', lambda: win.stop_log() if win.log else win.start_log())
    add('<Control>b', 'rerun', lambda: win.rerun_last())
    add('<Control>f', 'filter', win.shortcut_find)
    add('<Control>e', 'export', lambda: win.history.export_csv() if win.history.selected() else win.toast('Select a run in History first'))
    add('<Control>comma', 'settings', lambda: settings_dialog(win))
    add('F1', 'shortcuts', lambda: shortcuts_dialog(win))
    add('F9', 'sidebar', lambda: win.toggle_sidebar())
    add('F8', 'ai_pause', lambda: getattr(win, 'ai_page', None) and win.ai_page.toggle_pause())
    add('<Shift>F8', 'ai_script', lambda: getattr(win, 'ai_page', None) and win.ai_page.back_to_script())
    add('<Control>q', 'quit', lambda: win.close())
    add('<Control>k', 'palette', lambda: __import__('zb.ui.palette', fromlist=['x']).open_palette(win))
    add('<Control>z', 'undo', lambda: win.undo_last())
    win.shortcuts = sc
    win.add_controller(sc)
    return sc
