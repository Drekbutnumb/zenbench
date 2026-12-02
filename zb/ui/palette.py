"""Command palette (Ctrl+K): one search field over pages, scenes, power limits, fan modes and common actions.
Built on first open; every entry is an existing action, so the palette adds no new behaviour."""
from gi.repository import Gtk, Adw, Pango


def commands(win):
    from zb.ui.window import PRESET_PL, preset_label
    from zb.ui.shell2 import NAV
    out = []
    for item in NAV:
        if item:
            n, lab, icon = item
            out.append((f'Go to {lab}', 'Page', icon, lambda n=n: win.stack.set_visible_child_name(n)))
    for sc in win.scenes():
        out.append((f"Apply scene: {sc['name']}", 'Scene', 'zb-run-symbolic', lambda sc=sc: win.apply_scene(sc)))
    out.append(('Power limits: your script', 'Power', 'zb-bolt-symbolic', lambda: win.set_profile('script', 'button')))
    for k in PRESET_PL:
        out.append((f'Power limits: {preset_label(k)}', 'Power', 'zb-bolt-symbolic', lambda k=k: win.set_profile(k, 'button')))
    for cmd, lab in (('fan_full', 'Fans: both full'), ('fan_auto', 'Fans: both auto')):
        out.append((lab, 'Fans', 'zb-fan-symbolic', lambda c=cmd: win.fan(c)))
    sp = getattr(win, 'sessions_page', None)
    out += [('Start or stop a session (Ctrl+R)', 'Session', 'zb-record-symbolic',
             lambda: sp.stop() if sp and sp.sid else sp and sp.start()),
            ('Add a marker (Ctrl+M)', 'Session', 'zb-add-symbolic', win.shortcut_mark),
            ('Undo the last change (Ctrl+Z)', 'Control', 'zb-undo-symbolic', win.undo_last),
            ('Everything back to defaults', 'Control', 'zb-reset-symbolic', lambda: win.back_to_defaults('all')),
            ('Run Cinebench 3 min', 'Benchmark', 'zb-run-symbolic', lambda: win.run_bench('cb3')),
            ('Run the stress test', 'Benchmark', 'zb-run-symbolic', lambda: win.run_bench('stress')),
            ('Save the graph as an image', 'Live', 'zb-image-symbolic', win.save_graph),
            ('Show or hide the controls (F9)', 'View', 'zb-dock-symbolic', win.toggle_sidebar),
            ('Settings (Ctrl+,)', 'App', 'zb-settings-symbolic', lambda: win.activate_action('win.settings', None)),
            ('Health check', 'App', 'zb-ok-symbolic', lambda: win.activate_action('win.health', None)),
            ('Keyboard shortcuts (F1)', 'App', 'zb-keyboard-symbolic', lambda: __import__('zb.ui.shell', fromlist=['x']).shortcuts_dialog(win))]
    if getattr(win, 'ai_page', None):
        out += [('AI: off', 'AI', 'zb-ai-symbolic', lambda: win.ai_page.set_mode('manual')),
                ('AI: recommends', 'AI', 'zb-ai-symbolic', lambda: win.ai_page.set_mode('advise')),
                ('AI: back to my script (Shift+F8)', 'AI', 'zb-ai-symbolic', win.ai_page.back_to_script)]
    return out


def open_palette(win):
    d = Adw.Dialog(title='Commands', content_width=560, content_height=460)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=10, margin_bottom=10, margin_start=10,
                  margin_end=10)
    e = Gtk.SearchEntry(placeholder_text='Type a command, a page, a scene or a limit')
    box.append(e)
    lb = Gtk.ListBox(selection_mode=Gtk.SelectionMode.BROWSE)
    lb.add_css_class('zb-palette')
    sw = Gtk.ScrolledWindow(vexpand=True)
    sw.set_child(lb)
    box.append(sw)
    items = commands(win)
    rows = []
    for title, kind, icon, fn in items:
        r = Gtk.Box(spacing=10, margin_top=5, margin_bottom=5, margin_start=6, margin_end=6)
        r.append(Gtk.Image.new_from_icon_name(icon))
        r.append(Gtk.Label(label=title, xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END))
        r.append(Gtk.Label(label=kind, css_classes=['zb-caption']))
        lb.append(r)
        rows.append((title.lower() + ' ' + kind.lower(), fn))

    def filt(row):
        q = e.get_text().strip().lower()
        return not q or all(w in rows[row.get_index()][0] for w in q.split())
    lb.set_filter_func(filt)

    def first_visible():
        i = 0
        while (r := lb.get_row_at_index(i)) is not None:
            if r.get_child_visible() and filt(r):
                return r
            i += 1
        return None

    def run(row):
        if row is None:
            return
        fn = rows[row.get_index()][1]
        d.close()
        try:
            fn()
        except Exception as ex:
            win.log_error('palette', ex)
    e.connect('search-changed', lambda *_: (lb.invalidate_filter(), lb.select_row(first_visible())))
    e.connect('activate', lambda *_: run(lb.get_selected_row() or first_visible()))
    lb.connect('row-activated', lambda _l, r: run(r))
    key = Gtk.EventControllerKey()

    def on_key(c, kv, kc, st):
        from gi.repository import Gdk
        if kv in (Gdk.KEY_Down, Gdk.KEY_Up):
            cur = lb.get_selected_row()
            i = cur.get_index() if cur else -1
            step = 1 if kv == Gdk.KEY_Down else -1
            j = i + step
            while (r := lb.get_row_at_index(j)) is not None:
                if filt(r):
                    lb.select_row(r)
                    r.grab_focus() if False else None
                    return True
                j += step
            return True
        return False
    key.connect('key-pressed', on_key)
    e.add_controller(key)
    d.set_child(box)
    d.present(win)
    lb.select_row(lb.get_row_at_index(0))
    e.grab_focus()
    win.palette = (d, e, lb, run)
    return d
