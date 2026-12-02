"""Sessions page (`sess`): record a work session, markers, live 'Now' panel, event timeline."""
import time
from zb.ui import HAVE_CAIRO  # noqa: F401
from gi.repository import Gtk, Pango
from zb.core.common import na
from zb.core.events import ICON


def setup_dropdown(win):
    """Gtk.DropDown of setups: index 0 = '(no setup)'. Returns dropdown; win.setup_ids parallel list kept fresh."""
    dd = Gtk.DropDown.new_from_strings(['(no setup)'])
    dd.set_tooltip_text('Setup = your cooling configuration (pad, mod, paste...). Results are compared per setup.')
    win.setup_dds.append(dd)
    refresh_setups(win)
    dd.connect('notify::selected', lambda d, _p: on_setup_pick(win, d))
    return dd


def refresh_setups(win):
    ss = win.store.setups()
    win.setup_ids = [None] + [s['id'] for s in ss]
    names = ['(no setup)'] + [s['name'] for s in ss]
    cur = win.settings.get('sessions.last_setup')
    for dd in win.setup_dds:
        win._setup_sync = True
        dd.set_model(Gtk.StringList.new(names))
        if cur in win.setup_ids:
            dd.set_selected(win.setup_ids.index(cur))
        win._setup_sync = False


def on_setup_pick(win, dd):
    if getattr(win, '_setup_sync', False):
        return
    i = dd.get_selected()
    sid = win.setup_ids[i] if i < len(win.setup_ids) else None
    win.settings.set('sessions.last_setup', sid)
    for o in win.setup_dds:
        if o is not dd and o.get_selected() != i:
            win._setup_sync = True
            o.set_selected(i)
            win._setup_sync = False


def current_setup(win):
    return win.settings.get('sessions.last_setup') if win.settings.get('sessions.last_setup') in win.setup_ids else None


def new_setup_dialog(win):
    from gi.repository import Adw
    d = Adw.AlertDialog(heading='New setup', body='A name for this cooling configuration, e.g. "pad + copper mod v2".')
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    name = Gtk.Entry(placeholder_text='Name')
    desc = Gtk.Entry(placeholder_text='Description (optional)')
    box.append(name)
    box.append(desc)
    d.set_extra_child(box)
    d.add_response('cancel', 'Cancel')
    d.add_response('ok', 'Create')
    d.set_default_response('ok')

    def resp(_d, r):
        if r == 'ok' and name.get_text().strip():
            sid = win.store.add_setup(name.get_text(), desc.get_text().strip())
            win.settings.set('sessions.last_setup', sid)
            refresh_setups(win)
    d.connect('response', resp)
    d.present(win)


class SessionsPage:
    def __init__(self, win):
        self.win = win
        W = win
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=10, margin_bottom=10,
                       margin_start=10, margin_end=10)
        top = Gtk.Box(spacing=12)
        root.append(top)
        # ---- left: Record
        left = Gtk.Grid(column_spacing=8, row_spacing=6)
        left.add_css_class('group')
        t = Gtk.Label(label='RECORD A WORK SESSION', xalign=0)
        t.add_css_class('gtitle')
        left.attach(t, 0, 0, 3, 1)
        self.name = Gtk.Entry(placeholder_text='Name (e.g. "Android build + emulator")', hexpand=True)
        self.tags = Gtk.Entry(placeholder_text='Tags, comma separated')
        self.notes = Gtk.Entry(placeholder_text='Notes')
        self.amb = Gtk.Entry(placeholder_text='°C (optional)', max_width_chars=8, width_chars=8)
        self.amb.set_tooltip_text('Room temperature, if you know it (used for °C per watt)')
        self.csv_chk = Gtk.CheckButton(label='Also write CSV')
        self.setup_dd = setup_dropdown(W)
        nb = Gtk.Button(label='New setup…')
        nb.connect('clicked', lambda *_: new_setup_dialog(W))
        rows = [('Name', self.name), ('Tags', self.tags), ('Notes', self.notes)]
        for i, (k, wdg) in enumerate(rows, 1):
            lab = Gtk.Label(label=k, xalign=0)
            lab.add_css_class('k')
            left.attach(lab, 0, i, 1, 1)
            left.attach(wdg, 1, i, 2, 1)
        lab = Gtk.Label(label='Setup', xalign=0)
        lab.add_css_class('k')
        left.attach(lab, 0, 4, 1, 1)
        left.attach(self.setup_dd, 1, 4, 1, 1)
        left.attach(nb, 2, 4, 1, 1)
        lab = Gtk.Label(label='Ambient', xalign=0)
        lab.add_css_class('k')
        left.attach(lab, 0, 5, 1, 1)
        left.attach(self.amb, 1, 5, 1, 1)
        left.attach(self.csv_chk, 2, 5, 1, 1)
        bb = Gtk.Box(spacing=6)
        self.start_btn = Gtk.Button(label='Start')
        self.start_btn.add_css_class('suggested-action')
        self.start_btn.connect('clicked', lambda *_: self.start())
        self.stop_btn = Gtk.Button(label='Stop', sensitive=False)
        self.stop_btn.add_css_class('destructive-action')
        self.stop_btn.connect('clicked', lambda *_: self.stop())
        bb.append(self.start_btn)
        bb.append(self.stop_btn)
        left.attach(bb, 1, 6, 2, 1)
        left.set_size_request(470, -1)
        top.append(left)
        # ---- right: Now
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True)
        right.add_css_class('group')
        t = Gtk.Label(label='NOW', xalign=0)
        t.add_css_class('gtitle')
        right.append(t)
        self.now_lbl = Gtk.Label(xalign=0, yalign=0, wrap=True, label='Not recording.')
        self.now_lbl.add_css_class('table')
        right.append(self.now_lbl)
        top.append(right)
        # ---- marker row
        mr = Gtk.Box(spacing=6)
        self.mark_entry = Gtk.Entry(placeholder_text='Marker text (Ctrl+M)', hexpand=True)
        self.mark_entry.connect('activate', lambda *_: self.mark())
        mb = Gtk.Button(label='Mark')
        mb.connect('clicked', lambda *_: self.mark())
        mr.append(self.mark_entry)
        mr.append(mb)
        root.append(mr)
        t = Gtk.Label(label='EVENTS (newest first)', xalign=0)
        t.add_css_class('gtitle')
        root.append(t)
        self.timeline = Gtk.Label(xalign=0, yalign=0, selectable=True, ellipsize=Pango.EllipsizeMode.END)
        self.timeline.add_css_class('table')
        sw = Gtk.ScrolledWindow(vexpand=True)
        sw.set_child(self.timeline)
        root.append(sw)
        self.widget = root
        self.sid = None
        self.csv_started = False
        W.recorder.listeners.append(lambda e: self.dirty())
        self._dirty = True

    # ---------------- actions
    def start(self):
        W = self.win
        if self.sid:
            return
        amb = None
        try:
            amb = float(self.amb.get_text().replace(',', '.')) if self.amb.get_text().strip() else None
        except ValueError:
            pass
        name = self.name.get_text().strip() or time.strftime('Session %Y-%m-%d %H:%M')
        self.sid = W.recorder.start('work', name, tags=self.tags.get_text().strip(), notes=self.notes.get_text().strip(),
                                    setup_id=current_setup(W), interval_s=W.sample_period(),
                                    conditions=W.conditions(ambient_c=amb))
        if self.csv_chk.get_active() and not W.log:
            W.start_log(switch=False, record=False)
            self.csv_started = True
            W.store.update_session(self.sid, csv_path=W.log['path'] if W.log else None)
        self.start_btn.set_sensitive(False)
        self.stop_btn.set_sensitive(True)
        W.wake_sample()
        W.on_rec_changed()
        self.refresh(force=True)

    def stop(self):
        W = self.win
        if not self.sid:
            return
        sid, self.sid = self.sid, None
        if self.csv_started:
            self.csv_started = False
            W.stop_log(quiet=True)
        W.recorder.stop(sid)
        self.start_btn.set_sensitive(True)
        self.stop_btn.set_sensitive(False)
        W.on_rec_changed()
        if W.history:
            W.history.reload()
        self.refresh(force=True)

    def mark(self):
        txt = self.mark_entry.get_text().strip() or time.strftime('marker %H:%M:%S')
        self.win.recorder.marker(txt)
        self.mark_entry.set_text('')
        self.win.toast(f'Marker: {txt}')

    def dirty(self):
        self._dirty = True

    # ---------------- view (only while visible)
    def refresh(self, force=False):
        W = self.win
        if not force and (not W.ui_visible() or W.stack.get_visible_child_name() != 'sess'):
            return
        if self.sid:
            st = W.recorder.live_stats(self.sid) or {}
            S = W.recorder.open.get(self.sid) or {}
            el = int(st.get('elapsed') or 0)
            buf = [d for _, d in S.get('buf', [])]
            from zb.core.common import LIMITS
            lim_s = {n: 0 for n in LIMITS}
            # whole-session throttle seconds: committed + buffered (cheap query on commit only)
            if self._dirty or not hasattr(self, '_lim_db'):
                self._lim_db = {n: 0 for n in LIMITS}
                for r in W.store.db.execute('SELECT lim FROM samples WHERE session_id=? AND lim IS NOT NULL', (self.sid,)):
                    for i, n in enumerate(LIMITS):
                        if r[0] >> i & 1:
                            self._lim_db[n] += 1
            for d in buf:
                if d.get('lim'):
                    for i, n in enumerate(LIMITS):
                        if d['lim'] >> i & 1:
                            lim_s[n] += 1
            thr = ', '.join(f'{n} {lim_s[n] + self._lim_db[n]}' for n in LIMITS if lim_s[n] + self._lim_db[n]) or 'none'
            apps = W.recorder.top_apps(self.sid)
            zc = (W.last or {}).get('zc') or {}
            zt = [x for x in (zc.get('t') or []) if x is not None]
            self.now_lbl.set_text(
                f"Recording   {S.get('name', '')}\n"
                f"Elapsed     {el // 3600}:{el // 60 % 60:02d}:{el % 60:02d}    samples {st.get('n', 0)}\n"
                f"Package     avg {na(st.get('avg_w'), '{:.1f}', ' W')}   max {na(st.get('max_w'), '{:.1f}', ' W')}\n"
                f"CPU max     {na(st.get('max_tc'), '{:.0f}', ' °C')}\n"
                f"Throttle s  {thr}\n"
                f"ZenCool     {('hottest ' + format(max(zt), '.1f') + ' °C') if zt else 'n/a'}\n"
                f"Top apps    " + (', '.join(f'{a} {c:.0f}s' for a, c in apps) or '(after 30 s)'))
        elif force:
            self.now_lbl.set_text('Not recording. Start a session to keep every sample, event and marker.')
        if self._dirty or force:
            self._dirty = False
            evs = W.recorder.recent[::-1][:200]
            self.timeline.set_text('\n'.join(
                f"{time.strftime('%H:%M:%S', time.localtime(e['t']))}  {ICON.get(e['severity'], '·')}  {e['text']}"
                for e in evs) or '(no events yet)')
