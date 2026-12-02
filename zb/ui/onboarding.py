"""First run (Amendment C §C3.13): four short steps; progress saved per step; never shown with a test root."""
import os
from gi.repository import Gtk, Adw, GLib, Gdk

WHERE = [('zb-live-symbolic', 'Live', 'everything, as it happens'),
         ('zb-sensors-symbolic', 'Sensors', 'every reading the hardware offers'),
         ('zb-memory-symbolic', 'Memory', 'what is using your RAM'),
         ('zb-record-symbolic', 'Sessions', 'record a stretch of real work'),
         ('zb-run-symbolic', 'Benchmarks', 'run a repeatable test'),
         ('zb-history-symbolic', 'History', 'compare runs'),
         ('zb-lab-symbolic', 'Mod Lab', 'test a cooling change, before and after'),
         ('zb-control-symbolic', 'Control', 'fans, power limits, scenes and rules'),
         ('zb-ai-symbolic', 'AI', 'learns what your cooling can hold and recommends limits')]
UDEV_FIX = 'sudo systemctl mask brltty-udev.service && sudo systemctl stop brltty-udev.service'


def should_show(win):
    if os.environ.get('ZENBENCH_ROOT') and not os.environ.get('ZENBENCH_FORCE_ONBOARDING'):
        return False
    return not win.settings.get('ui.onboarded')


class Onboarding:
    def __init__(self, win):
        self.win = win
        d = Adw.Dialog(title='Welcome', content_width=640, content_height=520, can_close=False)
        self.d = d
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_top=18, margin_bottom=18, margin_start=24,
                       margin_end=24)
        top = Gtk.Box(spacing=6)
        self.dots = []
        for _ in range(4):
            dot = Gtk.Box(valign=Gtk.Align.CENTER)
            dot.add_css_class('zb-obdot')
            self.dots.append(dot)
            top.append(dot)
        top.append(Gtk.Box(hexpand=True))
        skip = Gtk.Button(label='Skip')
        skip.add_css_class('flat')
        skip.connect('clicked', lambda *_: self.finish())
        top.append(skip)
        root.append(top)
        self.icon = Gtk.Image(pixel_size=64, halign=Gtk.Align.START, margin_top=8)
        root.append(self.icon)
        self.title = Gtk.Label(xalign=0, wrap=True, css_classes=['zb-title'])
        root.append(self.title)
        self.text = Gtk.Label(xalign=0, wrap=True, css_classes=['zb-ink2'])
        root.append(self.text)
        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, vexpand=True)
        root.append(self.body)
        bot = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        self.back = Gtk.Button(label='Back')
        self.back.connect('clicked', lambda *_: self.show(self.step - 1))
        self.primary = Gtk.Button()
        self.primary.add_css_class('suggested-action')
        self.primary.connect('clicked', lambda *_: self.on_primary())
        bot.append(self.back)
        bot.append(self.primary)
        root.append(bot)
        d.set_child(root)
        self.poll = None
        self.step = 0

    def present(self):
        self.d.present(self.win)
        st = self.win.settings.get('ui.onboarding_step') or 0
        self.show(min(int(st), 3))

    def clear(self):
        while (c := self.body.get_first_child()) is not None:
            self.body.remove(c)

    def show(self, i):
        if self.poll:
            GLib.source_remove(self.poll)
            self.poll = None
        if i == 1 and self.win.helper.ready:
            i = 2 if self.step <= 1 else 0          # helper already running: skip step 2 (both directions)
        self.step = max(0, i)
        self.win.settings.set('ui.onboarding_step', self.step)
        for j, dot in enumerate(self.dots):
            (dot.add_css_class if j <= self.step else dot.remove_css_class)('on')
        self.back.set_visible(self.step > 0)
        self.clear()
        getattr(self, f's{self.step}')()

    def on_primary(self):
        fn = getattr(self, f'p{self.step}', None)
        if fn:
            fn()
        else:
            self.show(self.step + 1)

    # ---- step 1
    def s0(self):
        self.icon.set_from_icon_name('zb-thermo-symbolic')
        self.title.set_text('Welcome to ZenBench')
        self.text.set_text('ZenBench shows what your laptop is doing, measures it, and lets you tune cooling and power. '
                           'It changes nothing until you ask.')
        self.primary.set_label('Continue')

    # ---- step 2
    def s1(self):
        self.icon.set_from_icon_name('zb-lock-symbolic')
        self.title.set_text('Let ZenBench read the hardware')
        self.text.set_text('Temperatures, fan speeds and power limits need administrator access. ZenBench starts a small '
                           'helper for this. It only accepts a fixed list of commands, and your fans return to automatic '
                           'if it ever stops.')
        self.state = Gtk.Label(xalign=0, wrap=True)
        self.body.append(self.state)
        self.alt = Gtk.Button(label='Continue without', halign=Gtk.Align.START, visible=False)
        self.alt.add_css_class('flat')
        self.alt.connect('clicked', lambda *_: self.show(2))
        self.body.append(self.alt)
        self.primary.set_label('Authorise…')

    def p1(self):
        W = self.win
        if W.helper.ready:
            self.show(2)
            return
        self.state.set_text('Waiting for your password…')
        self.primary.set_sensitive(False)
        if W.helper.proc is None:
            W.helper.start()
        t0 = GLib.get_monotonic_time()

        def check():
            if W.helper.ready:
                self.state.set_text('✓ Helper running')
                self.primary.set_sensitive(True)
                self.poll = None
                GLib.timeout_add(1000, lambda: (self.step == 1 and self.show(2), False)[1])
                return False
            if GLib.get_monotonic_time() - t0 > 60e6 or (W.helper.proc is None and GLib.get_monotonic_time() - t0 > 1.5e6):
                self.state.set_text('Not authorised. ZenBench will show memory and battery only.')
                self.primary.set_label('Try again')
                self.primary.set_sensitive(True)
                self.alt.set_visible(True)
                self.poll = None
                return False
            return True
        self.poll = GLib.timeout_add(400, check)

    # ---- step 3
    def s2(self):
        self.icon.set_from_icon_name('zb-menu-symbolic')
        self.title.set_text('Where things are')
        self.text.set_text('')
        g = Gtk.Grid(column_spacing=12, row_spacing=6)
        for r, (icon, name, line) in enumerate(WHERE):
            g.attach(Gtk.Image.new_from_icon_name(icon), 0, r, 1, 1)
            g.attach(Gtk.Label(label=name, xalign=0, css_classes=['zb-strong']), 1, r, 1, 1)
            g.attach(Gtk.Label(label=line, xalign=0, css_classes=['zb-ink2']), 2, r, 1, 1)
        self.body.append(g)
        self.body.append(Gtk.Label(label='The gauges and warnings at the top stay visible on every page.', xalign=0,
                                   css_classes=['zb-caption']))
        self.primary.set_label('Continue')

    # ---- step 4
    def s3(self):
        self.icon.set_from_icon_name('zb-fan-symbolic')
        self.title.set_text('Do you have a ZenCool controller?')
        self.text.set_text('If you built the external blower controller, plug it in now.')
        self.zc = Gtk.Label(xalign=0, wrap=True)
        self.body.append(self.zc)
        row = Gtk.Box(spacing=8)
        self.copy_btn = Gtk.Button(label='Copy command', visible=False)
        self.copy_btn.connect('clicked', lambda *_: (Gdk.Display.get_default().get_clipboard().set(UDEV_FIX),
                                                     self.win.toast('Command copied')))
        row.append(self.copy_btn)
        no = Gtk.Button(label="I don't have one")
        no.add_css_class('flat')
        no.connect('clicked', lambda *_: (self.win.settings.set('zencool.enabled', False), self.finish()))
        row.append(no)
        self.body.append(row)
        self.primary.set_label('Look for it')

    def p3(self):
        if self.primary.get_label() == 'Finish':
            self.finish()
            return
        from zb.core.zencool import discover, brltty_suspect
        root = os.environ.get('ZENBENCH_ROOT', '')
        found = discover(root)
        Z = getattr(self.win, 'zencool', None)
        if found:
            fw = getattr(Z, 'fw', None) if Z else None
            n = len(((Z.status if Z else {}) or {}).get('t') or [])
            self.zc.set_text(f"Found ZenCool{(' ' + fw) if fw else ''}" + (f' with {n} probes.' if n else '.'))
            self.win.settings.set('zencool.enabled', True)
        elif brltty_suspect(root):
            self.zc.set_text('A ZenCool seems plugged in, but another program (brltty) took the port. Run this once, then plug it in again:\n' + UDEV_FIX)
            self.copy_btn.set_visible(True)
        else:
            self.zc.set_text('Nothing found. You can plug it in later; ZenBench will notice.')
        self.primary.set_label('Finish')

    def finish(self):
        if self.poll:
            GLib.source_remove(self.poll)
            self.poll = None
        W = self.win
        W.settings.set('ui.onboarded', True)
        self.d.force_close()
        W.stack.set_visible_child_name('log')
        GLib.timeout_add(600, lambda: (W.toast('Press Ctrl+K to do anything from the keyboard.', timeout=6), False)[1])


def maybe_show(win):
    if should_show(win):
        o = Onboarding(win)
        win.onboarding = o
        o.present()
        return o
    return None
