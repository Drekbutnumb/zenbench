"""History page (`cmp`): Runs (all sessions, from the database) | Compare (legacy grid + trend)."""
import os, csv, time
from zb.ui import HAVE_CAIRO
from gi.repository import Gtk, Gio, GObject, Adw, GLib, Pango
from zb.core.common import na, HOME, LIMITS
from zb.core.metrics import to_legacy, summary_line
from zb.core.events import ICON
from zb.ui.graph import Graph

KINDS = ['All kinds', 'bench', 'work', 'log', 'lab', 'sweep', 'ai_learn', 'ai_round', 'ai_ab']
COLS = [('Date', 128), ('Kind', 52), ('Name', 190), ('Label', 110), ('Setup', 100), ('Score', 70), ('Δ', 60),
        ('Valid', 56), ('Avg W', 56), ('Max °C', 56), ('Limited by', 150), ('Notes', 160)]


class Row(GObject.Object):
    def __init__(self, d):
        super().__init__()
        self.d = d


def limited_by(sm):
    ls = (sm or {}).get('limits_s') or {}
    if not ls:
        lp = (sm or {}).get('limits_pct') or {}
        top = sorted(((k, v) for k, v in lp.items() if v), key=lambda x: -x[1])[:2]
        return ', '.join(f'{k} {v:.0f}%' for k, v in top)
    top = sorted(((k, v) for k, v in ls.items() if v), key=lambda x: -x[1])[:2]
    return ', '.join(f'{k} {v:.0f}s' for k, v in top)


class TrendChart(Gtk.DrawingArea):
    """score (and avg W) over time for one benchmark"""
    def __init__(self):
        super().__init__(hexpand=True, content_height=120)
        self.pts = []
        if HAVE_CAIRO:
            self.set_draw_func(self.draw)

    def set_points(self, pts):
        self.pts = pts
        self.queue_draw()

    def draw(self, da, cr, W, H):
        pts = [p for p in self.pts if p[1] is not None]
        cr.set_font_size(10)
        if len(pts) < 2:
            cr.set_source_rgba(0.8, 0.8, 0.8, 0.6)
            cr.move_to(10, H / 2)
            cr.show_text('Trend: needs 2 or more scored runs of this benchmark')
            return
        L, R, T, B = 50, 50, 8, 16
        t0, t1 = min(p[0] for p in pts), max(p[0] for p in pts)
        s = [p[1] for p in pts]
        lo, hi = min(s), max(s)
        if hi - lo < 1e-9:
            hi += 1
        span = (t1 - t0) or 1
        cr.set_source_rgba(0.35, 0.6, 1.0, 0.95)
        cr.set_line_width(2)
        for i, (t, v, _) in enumerate(pts):
            x = L + (W - L - R) * (t - t0) / span
            y = T + (H - T - B) * (1 - (v - lo) / (hi - lo))
            (cr.line_to if i else cr.move_to)(x, y)
        cr.stroke()
        for t, v, _ in pts:
            cr.arc(L + (W - L - R) * (t - t0) / span, T + (H - T - B) * (1 - (v - lo) / (hi - lo)), 2.5, 0, 6.3)
            cr.fill()
        ws = [p for p in pts if p[2] is not None]
        if len(ws) >= 2:
            wl, wh = min(p[2] for p in ws), max(p[2] for p in ws)
            if wh - wl < 1e-9:
                wh += 1
            cr.set_source_rgba(0.95, 0.7, 0.1, 0.8)
            cr.set_line_width(1.2)
            for i, (t, _, w) in enumerate(ws):
                x = L + (W - L - R) * (t - t0) / span
                y = T + (H - T - B) * (1 - (w - wl) / (wh - wl))
                (cr.line_to if i else cr.move_to)(x, y)
            cr.stroke()
            cr.move_to(W - R + 4, T + 10)
            cr.show_text(f'{wh:.0f} W')
            cr.move_to(W - R + 4, H - B)
            cr.show_text(f'{wl:.0f} W')
        cr.set_source_rgba(0.35, 0.6, 1.0, 0.95)
        cr.move_to(4, T + 10)
        cr.show_text(f'{hi:.0f}')
        cr.move_to(4, H - B)
        cr.show_text(f'{lo:.0f}')


class HistoryPage:
    def __init__(self, win, compare_box):
        self.win = win
        W = win
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=8, margin_bottom=8,
                       margin_start=10, margin_end=10)
        top = Gtk.Box(spacing=8)
        self.view_runs = Gtk.ToggleButton(label='Runs', active=True)
        self.view_cmp = Gtk.ToggleButton(label='Compare', group=self.view_runs)
        lnk = Gtk.Box(spacing=0)
        lnk.add_css_class('linked')
        lnk.append(self.view_runs)
        lnk.append(self.view_cmp)
        top.append(lnk)
        self.inner = Gtk.Stack()
        self.view_runs.connect('toggled', lambda b: b.get_active() and self.inner.set_visible_child_name('runs'))
        self.view_cmp.connect('toggled', lambda b: b.get_active() and self.inner.set_visible_child_name('compare'))
        self.filter = Gtk.SearchEntry(placeholder_text='Filter (Ctrl+F)', width_chars=22)
        self.filter.connect('search-changed', lambda *_: self.reload())
        top.append(self.filter)
        self.kind_dd = Gtk.DropDown.new_from_strings(KINDS)
        self.kind_dd.connect('notify::selected', lambda *_: self.reload())
        top.append(self.kind_dd)
        self.hide_inv = Gtk.CheckButton(label='Hide invalid')
        self.hide_inv.connect('toggled', lambda *_: self.reload())
        top.append(self.hide_inv)
        self.star_only = Gtk.CheckButton(label='Starred only')
        self.star_only.connect('toggled', lambda *_: self.reload())
        top.append(self.star_only)
        imp = Gtk.Button(label='Import CSV log…')
        imp.connect('clicked', lambda *_: self.import_csv())
        top.append(imp)
        self.count_lbl = Gtk.Label(xalign=1, hexpand=True)
        self.count_lbl.add_css_class('k')
        top.append(self.count_lbl)
        root.append(top)
        # ---- runs view
        runs = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL, shrink_end_child=False, resize_end_child=False)
        self.model = Gio.ListStore(item_type=Row)
        self.sel = Gtk.SingleSelection(model=self.model, autoselect=False, can_unselect=True)
        self.sel.connect('notify::selected', lambda *_: self.show_detail())
        self.cv = Gtk.ColumnView(model=self.sel, show_row_separators=True)
        self.cv.add_css_class('data-table')
        for i, (title, width) in enumerate(COLS):
            f = Gtk.SignalListItemFactory()
            f.connect('setup', self._setup)
            f.connect('bind', self._bind, i)
            c = Gtk.ColumnViewColumn(title=title, factory=f, resizable=True, fixed_width=width)
            self.cv.append_column(c)
        sw = Gtk.ScrolledWindow(hexpand=True, vexpand=True)
        sw.set_child(self.cv)
        runs.set_start_child(sw)
        # detail pane
        det = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_start=6)
        det.set_size_request(460, -1)
        ab = Gtk.Box(spacing=4)
        self.b_star = Gtk.Button(label='☆ Star')
        self.b_star.connect('clicked', lambda *_: self.toggle_star())
        self.b_base = Gtk.Button(label='Set baseline')
        self.b_base.connect('clicked', lambda *_: self.set_baseline())
        self.b_edit = Gtk.Button(label='Edit…')
        self.b_edit.connect('clicked', lambda *_: self.edit())
        self.b_csv = Gtk.Button(label='Export CSV')
        self.b_csv.connect('clicked', lambda *_: self.export_csv())
        self.b_del = Gtk.Button(label='Delete')
        self.b_del.add_css_class('destructive-action')
        self.b_del.connect('clicked', lambda *_: self.delete())
        for b in (self.b_star, self.b_base, self.b_edit, self.b_csv, self.b_del):
            b.set_sensitive(False)
            ab.append(b)
        det.append(ab)
        self.det_lbl = Gtk.Label(xalign=0, yalign=0, wrap=True, selectable=True, label='Select a run.')
        self.det_lbl.add_css_class('table')
        det.append(self.det_lbl)
        self.replay = Graph()
        self.replay.set_content_height(160)
        gf = Gtk.Frame()
        gf.set_child(self.replay)
        det.append(gf)
        self.det_ev = Gtk.Label(xalign=0, yalign=0, selectable=True, ellipsize=Pango.EllipsizeMode.END)
        self.det_ev.add_css_class('table')
        esw = Gtk.ScrolledWindow(vexpand=True)
        esw.set_child(self.det_ev)
        det.append(esw)
        runs.set_end_child(det)
        self.inner.add_named(runs, 'runs')
        # ---- compare view: the existing grid + a trend chart
        cmpw = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.trend = TrendChart()
        cmpw.append(compare_box)
        tf = Gtk.Frame(label='Trend: score (blue) and avg W (amber) over time')
        tf.set_child(self.trend)
        cmpw.append(tf)
        self.inner.add_named(cmpw, 'compare')
        root.append(self.inner)
        self.widget = root
        self.rows = []
        self.loaded = False

    # ---------------- list
    def _setup(self, f, item):
        lab = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
        lab.add_css_class('cmp')
        item.set_child(lab)

    def _bind(self, f, item, col):
        d = item.get_item().d
        lab = item.get_child()
        for c in ('better', 'worse', 'noise', 'invalid', 'cmp-base'):
            lab.remove_css_class(c)
        lab.set_text(d['_cells'][col])
        if col == 6 and d.get('_dcls'):
            lab.add_css_class(d['_dcls'])
        if col == 7 and d['_cells'][7] == 'INVALID':
            lab.add_css_class('invalid')
        if d.get('baseline'):
            lab.add_css_class('cmp-base')
        lab.set_tooltip_text(d['_cells'][col] if col in (2, 3, 10, 11) else None)

    def kind(self):
        i = self.kind_dd.get_selected()
        return None if i == 0 else KINDS[i]

    def reload(self):
        W = self.win
        self.loaded = True
        rows = W.store.sessions(kind=self.kind(), text=self.filter.get_text().strip() or None,
                                hide_invalid=self.hide_inv.get_active(), starred=self.star_only.get_active(), limit=1000)
        setups = {s['id']: s['name'] for s in W.store.setups(archived=True)}
        bases = {}
        for d in rows:
            sm = d.get('summary') or {}
            bn = d.get('bench_name')
            if bn not in bases:
                bases[bn] = W.store.baseline_for(bn, d['kind']) if d['kind'] == 'bench' else None
            b = bases[bn]
            delta, dcls = '', None
            if b and d.get('score') is not None and b.get('score') is not None and b['id'] != d['id']:
                dv = d['score'] - b['score']
                delta = f'{dv:+.0f}'
                noise = W.noise_for(d)
                dcls = 'noise' if abs(dv) < noise else ('better' if dv > 0 else 'worse')
            v = d.get('valid')
            vtxt = 'INVALID' if v == 0 else (str(d['validity']) if d.get('validity') is not None else
                                            ('cancel' if d.get('cancelled') else ('ok' if v == 1 else '')))
            d['_cells'] = [time.strftime('%Y-%m-%d %H:%M', time.localtime(d['t_start'])) if d.get('t_start') else '?',
                           d['kind'], ('★ ' if d.get('starred') else '') + (d.get('bench_name') or d.get('name') or ''),
                           d.get('label') or '', setups.get(d.get('setup_id'), ''),
                           na(d.get('score'), '{:.0f}') if d.get('score') is not None else '', delta, vtxt,
                           na(sm.get('avg_w'), '{:.1f}'), na(sm.get('max_tc'), '{:.0f}'), limited_by(sm),
                           (d.get('notes') or '').replace('\n', ' ')[:80]]
            d['_dcls'] = dcls
        self.rows = rows
        self.model.remove_all()
        self.model.splice(0, 0, [Row(d) for d in rows])
        self.count_lbl.set_text(f'{len(rows)} runs')
        self.sel.set_selected(Gtk.INVALID_LIST_POSITION)
        self.show_detail()

    def selected(self):
        i = self.sel.get_selected()
        if i == Gtk.INVALID_LIST_POSITION or i >= len(self.rows):
            return None
        return self.rows[i]

    def select_id(self, sid):
        for i, d in enumerate(self.rows):
            if d['id'] == sid:
                self.sel.set_selected(i)
                return True
        return False

    # ---------------- detail
    def show_detail(self):
        W = self.win
        d = self.selected()
        for b in (self.b_star, self.b_base, self.b_edit, self.b_csv, self.b_del):
            b.set_sensitive(d is not None)
        if not d:
            self.det_lbl.set_text('Select a run to see its conditions, summary, graph and events.')
            self.det_ev.set_text('')
            self.replay.w.clear(); self.replay.tc.clear(); self.replay.tb.clear(); self.replay.v.clear(); self.replay.pm.clear()
            self.replay.queue_draw()
            return
        self.b_star.set_label('★ Unstar' if d.get('starred') else '☆ Star')
        sm = d.get('summary') or {}
        cond = d.get('conditions') or {}
        lines = [f"{d.get('bench_name') or d.get('name') or d['kind']}   [{d['kind']} #{d['id']}]"]
        if d.get('score_text'):
            lines.append(f"Score       {d['score_text']}")
        if d.get('label'):
            lines.append(f"Label       {d['label']}")
        lines.append(f"Setup       {W.store.setup_name(d.get('setup_id')) or '-'}")
        if d.get('duration_s'):
            s = int(d['duration_s'])
            lines.append(f"Duration    {s // 60}:{s % 60:02d}")
        lines.append('Summary     ' + summary_line(sm))
        ck = sm.get('clocks') or {}
        if ck:
            lines.append(f"Clocks      P eff {na(ck.get('peff'), '{:.0f}')} / act {na(ck.get('pact'), '{:.0f}')}   "
                         f"E eff {na(ck.get('eeff'), '{:.0f}')} / act {na(ck.get('eact'), '{:.0f}')} MHz")
        m = sm.get('mem') or {}
        if m.get('peak_used') is not None:
            lines.append(f"Memory      peak {m['peak_used']:.1f} GB" + ('  MEMORY-LIMITED' if m.get('limited') else ''))
        if d.get('validity') is not None:
            lines.append(f"Validity    {d['validity']}  " + '; '.join(d.get('validity_reasons') or []))
        if d.get('valid') == 0:
            lines.append('INVALID     hardware error in kernel log: ' + '; '.join((d.get('hw_errors') or [])[:2]))
        cs = ', '.join(f'{k}={v}' for k, v in cond.items() if v not in (None, '', {}, []) and k != 'zones')
        if cs:
            lines.append('Conditions  ' + cs[:300])
        apps = W.store.app_usage(d['id'])
        if apps:
            lines.append('Top apps    ' + ', '.join(f"{a['app']} {a['cpu_s']:.0f}s" for a in apps))
        if d.get('notes'):
            lines.append('Notes       ' + d['notes'])
        self.det_lbl.set_text('\n'.join(lines))
        # replay graph: last 300 samples, decimated
        samples = W.store.samples(d['id'])
        for q in (self.replay.w, self.replay.tc, self.replay.tb, self.replay.v, self.replay.pm):
            q.clear()
        step = max(1, len(samples) // Graph.N)
        for r in samples[::step][-Graph.N:]:
            self.replay.w.append(r['w']); self.replay.tc.append(r['tc']); self.replay.tb.append(r['tb'])
            self.replay.v.append(r['vcore']); self.replay.pm.append(r['p_req'])
        self.replay.queue_draw()
        if not samples:
            self.replay.set_tooltip_text('No stored samples for this run (imported from the old results file).')
        evs = W.store.events(t0=d.get('t_start') or 0, t1=(d.get('t_end') or time.time()) + 1) if d.get('t_start') else []
        self.det_ev.set_text('\n'.join(
            f"{time.strftime('%H:%M:%S', time.localtime(e['t']))}  {ICON.get(e['severity'], '·')}  {e['text']}"
            for e in evs[:200]) or '(no events)')

    # ---------------- actions
    def toggle_star(self):
        d = self.selected()
        if d:
            self.win.store.update_session(d['id'], starred=0 if d.get('starred') else 1)
            self._reload_keep(d['id'])

    def set_baseline(self):
        d = self.selected()
        if d:
            self.win.store.set_baseline(d['id'])
            self._reload_keep(d['id'])

    def delete(self):
        d = self.selected()
        if d:
            self.win.store.update_session(d['id'], deleted=1)
            self.win.toast('Run deleted (hidden; the data stays in the database).')
            self.reload()

    def _reload_keep(self, sid):
        self.reload()
        self.select_id(sid)

    def edit(self):
        d = self.selected()
        if not d:
            return
        W = self.win
        dlg = Adw.AlertDialog(heading='Edit run', body=d.get('bench_name') or d.get('name') or '')
        g = Gtk.Grid(column_spacing=8, row_spacing=6)
        ents = {}
        for i, (k, lab) in enumerate((('label', 'Label'), ('notes', 'Notes'), ('tags', 'Tags'))):
            g.attach(Gtk.Label(label=lab, xalign=0), 0, i, 1, 1)
            e = Gtk.Entry(text=d.get(k) or '', hexpand=True, width_chars=40)
            g.attach(e, 1, i, 1, 1)
            ents[k] = e
        ss = W.store.setups()
        ids = [None] + [s['id'] for s in ss]
        sdd = Gtk.DropDown.new_from_strings(['(no setup)'] + [s['name'] for s in ss])
        if d.get('setup_id') in ids:
            sdd.set_selected(ids.index(d['setup_id']))
        g.attach(Gtk.Label(label='Setup', xalign=0), 0, 3, 1, 1)
        g.attach(sdd, 1, 3, 1, 1)
        dlg.set_extra_child(g)
        dlg.add_response('cancel', 'Cancel')
        dlg.add_response('ok', 'Save')

        def resp(_d, r):
            if r == 'ok':
                W.store.update_session(d['id'], label=ents['label'].get_text().strip(),
                                       notes=ents['notes'].get_text().strip(), tags=ents['tags'].get_text().strip(),
                                       setup_id=ids[sdd.get_selected()])
                self._reload_keep(d['id'])
        dlg.connect('response', resp)
        dlg.present(W)

    def export_csv(self, d=None, path=None):
        d = d or self.selected()
        if not d:
            return None
        W = self.win
        samples = W.store.samples(d['id'])
        path = path or os.path.join(W.settings.path_of('paths.csv_dir'), f"zenbench-run-{d['id']}.csv")
        from zb.core.store import SAMPLE_COLS
        cols = ['t'] + [c for c in SAMPLE_COLS if any(r[c] is not None for r in samples)]
        try:
            with open(path, 'w', newline='') as f:
                w = csv.writer(f)
                w.writerow(cols)
                for r in samples:
                    w.writerow(['' if r[c] is None else r[c] for c in cols])
        except OSError as e:
            W.toast(f'Export failed: {e}')
            return None
        W.toast(f'Exported {len(samples)} samples → {path}')
        return path

    def import_csv(self):
        W = self.win
        dlg = Gtk.FileDialog(title='Import a ZenBench CSV log (vrlog-*.csv)')
        flt = Gtk.FileFilter()
        flt.add_pattern('*.csv')
        fl = Gio.ListStore(item_type=Gtk.FileFilter)
        fl.append(flt)
        dlg.set_filters(fl)
        dlg.set_initial_folder(Gio.File.new_for_path(HOME))

        def done(dl, res):
            try:
                f = dl.open_finish(res)
            except GLib.Error:
                return
            self.import_path(f.get_path())
        dlg.open(W, None, done)

    def import_path(self, path):
        W = self.win
        try:
            sid = W.store.import_csv_log(path)
        except Exception as e:      # malformed file: report, never crash
            W.toast(f'Import failed: {e}')
            return None
        if sid is None:
            W.toast('Nothing to import (empty file or already imported).')
            return None
        W.toast(f'Imported {os.path.basename(path)}')
        self._reload_keep(sid)
        return sid

    # ---------------- trend (Compare view)
    def update_trend(self, bench_name):
        W = self.win
        rows = [d for d in W.store.sessions(kind='bench', bench_name=bench_name, hide_invalid=True, limit=300)
                if d.get('score') is not None and d.get('t_start')]
        self.trend.set_points([(d['t_start'], d['score'], (d.get('summary') or {}).get('avg_w')) for d in reversed(rows)])
