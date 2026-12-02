"""Status strip: one row under the header, always visible."""
import time
from zb.ui import HAVE_CAIRO  # noqa: F401
from gi.repository import Gtk, Pango
from zb.core.common import na, LIMITS, LIMIT_CLASS

HIDE_ORDER = ['pins', 'fans', 'pmhz']          # dropped first when the strip overflows


class Strip:
    def __init__(self, win):
        self.win = win
        b = Gtk.Box(spacing=6, margin_start=8, margin_end=8, margin_top=3, margin_bottom=3)
        b.add_css_class('strip')
        self.box = b
        self.rec = Gtk.ToggleButton(label='● Record')
        self.rec.add_css_class('flat')
        self.rec.set_tooltip_text('Start / stop a work session (Ctrl+R)')
        self._sync = False
        self.rec.connect('toggled', self.on_rec)
        b.append(self.rec)
        self.items = {}
        for k, tip in (('pkg', 'Package power (RAPL)'), ('cpu', 'CPU temperature (EC)'), ('brd', 'Board temperature (EC)'),
                       ('pmhz', 'P-core effective clock (median)'), ('ram', 'RAM used'), ('fans', 'Fan 1 / Fan 2 rpm'),
                       ('zc', 'ZenCool: hottest probe, blower rpm, mode'), ('preset', 'Power limits in force'),
                       ('bat', 'Charger / battery')):
            lab = Gtk.Label(label='–')
            lab.add_css_class('chip')
            lab.set_tooltip_text(tip)
            b.append(lab)
            self.items[k] = lab
            if k not in ('preset', 'bat'):
                lab.set_visible(False)             # shown big in the vitals rail

        self.badges = Gtk.Box(spacing=3)
        b.append(self.badges)
        self.badge_lbls = []
        for _ in range(4):
            lab = Gtk.Label(visible=False)
            lab.add_css_class('badge')
            self.badges.append(lab)
            self.badge_lbls.append(lab)
        self.pins = Gtk.Box(spacing=4)
        b.append(self.pins)
        b.append(Gtk.Box(hexpand=True))
        self.bell = Gtk.MenuButton(label='🔔 0')
        self.bell.add_css_class('flat')
        self.bell.set_tooltip_text('Alerts')
        pop = Gtk.Popover()
        pb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=6, margin_bottom=6,
                     margin_start=6, margin_end=6)
        self.alert_lbl = Gtk.Label(xalign=0, label='No alerts.', wrap=True, max_width_chars=60)
        self.alert_lbl.add_css_class('table')
        pb.append(self.alert_lbl)
        mute = Gtk.Button(label='Mute 10 min')
        mute.connect('clicked', lambda *_: (win.alerts.mute(600), win.toast('Alerts muted for 10 minutes')))
        pb.append(mute)
        pop.set_child(pb)
        pop.connect('show', lambda *_: self.alerts_read())
        self.bell.set_popover(pop)
        b.append(self.bell)
        self.zc_visible = True

    def on_rec(self, btn):
        if self._sync:
            return
        P = self.win.sessions_page
        if btn.get_active() and not P.sid:
            P.start()
        elif not btn.get_active() and P.sid:
            P.stop()

    def rec_changed(self):
        P = self.win.sessions_page
        self._sync = True
        self.rec.set_active(bool(P and P.sid))
        self._sync = False
        if not (P and P.sid):
            self.rec.set_label('● Record')
            self.rec.remove_css_class('recording')

    def update(self, s):
        """called once per sample, only while visible"""
        W = self.win
        it = self.items
        it['pkg'].set_text(f"PKG {na(s.get('w'), '{:.1f}', ' W')}")
        tc = s.get('tc')
        it['cpu'].set_text(f"CPU {na(tc, '{:.0f}', ' °C')}")
        (it['cpu'].add_css_class if (tc or 0) >= 90 else it['cpu'].remove_css_class)('hot')
        it['brd'].set_text(f"BRD {na(s.get('tb'), '{:.0f}', ' °C')}")
        it['pmhz'].set_text(f"P {na(s.get('peff'), '{:.0f}', ' MHz')}")
        m = s.get('mem') or {}
        it['ram'].set_text(f"RAM {na(m.get('used'), '{:.1f}', ' GB')}")
        it['fans'].set_text(f"F {na(s.get('rpm'))}/{na(s.get('f2rpm'))}")
        zc = s.get('zc') or {}
        if False:
            it['zc'].set_visible(True)
            if zc.get('connected'):
                t = [x for x in (zc.get('t') or []) if x is not None]
                it['zc'].set_text(f"ZC {max(t):.1f}° {na(zc.get('rpm'))} {zc.get('mode') or ''}" if t else
                                  f"ZC –° {na(zc.get('rpm'))} {zc.get('mode') or ''}")
                it['zc'].remove_css_class('dim')
            else:
                it['zc'].set_text('ZC off')
                it['zc'].add_css_class('dim')
        else:
            it['zc'].set_visible(False)
        P = W.power or {}
        o = P.get('override')
        ai = getattr(W, 'ai_chip_text', None)
        if ai:
            it['preset'].set_text(ai())
        elif o:
            it['preset'].set_text(f"{o.get('label', '?').replace(' ', '')}" + (' HOLD' if W.hold_chk.get_active() else ''))
        else:
            it['preset'].set_text('Script')
        ac = P.get('ac_online')
        it['bat'].set_text(f"{'AC' if ac else 'BAT' if ac is False else '?'} {na(s.get('bpct'), '{}', ' %')}")
        lim = s.get('limits') or {}
        act = [n for n in LIMITS if lim.get(n)]
        for i, lab in enumerate(self.badge_lbls):
            for c in set(LIMIT_CLASS.values()):
                lab.remove_css_class(c)
            if False:
                lab.set_text(act[i])
                lab.add_css_class('on')
                lab.add_css_class(LIMIT_CLASS[act[i]])
                lab.set_visible(True)
            elif False:
                lab.set_text(f'+{len(act) - 3}')
                lab.set_visible(True)
            else:
                lab.set_visible(False)
        P2 = W.sessions_page
        if P2 and P2.sid:
            st = W.recorder.live_stats(P2.sid) or {}
            el = int(st.get('elapsed') or 0)
            self.rec.set_label(f"● {el // 60}:{el % 60:02d} {W.recorder.open.get(P2.sid, {}).get('name', '')[:18]}")
            self.rec.add_css_class('recording')
        self.update_pins(s)

    def update_pins(self, s):
        sens = getattr(self.win, 'sensors', None)
        pins = self.win.settings.get('ui.strip_pins')[:4]
        kids = []
        c = self.pins.get_first_child()
        while c:
            kids.append(c)
            c = c.get_next_sibling()
        while len(kids) < len(pins):
            lab = Gtk.Label()
            lab.add_css_class('chip')
            self.pins.append(lab)
            kids.append(lab)
        for i, lab in enumerate(kids):
            if i < len(pins):
                lab.set_visible(True)
                lab.set_text(sens.pin_text(pins[i]) if sens else pins[i])
            else:
                lab.set_visible(False)

    def fit(self):
        W = self.win
        avail = W.get_width()
        if avail <= 0:
            return
        targets = {'pins': self.pins}
        for k in targets:
            targets[k].set_visible(True)
        for k in targets:
            nat = self.box.get_preferred_size()[1].width
            if nat <= avail:
                break
            targets[k].set_visible(False)

    def alerts_changed(self):
        A = self.win.alerts
        self.bell.set_label(f'🔔 {A.unread}')
        (self.bell.add_css_class if A.unread else self.bell.remove_css_class)('alerting')

    def alerts_read(self):
        A = self.win.alerts
        A.unread = 0
        self.alerts_changed()
        sev = {0: '·', 1: '!', 2: '‼'}
        self.alert_lbl.set_text('\n'.join(
            f"{time.strftime('%H:%M:%S', time.localtime(a['t']))} {sev[a['severity']]} {a['text']}" + (' (muted)' if a['muted'] else '')
            for a in A.history[::-1]) or 'No alerts.')
