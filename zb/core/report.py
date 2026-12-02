"""Before / after report (plan §6 "Report content"): one A4 page PDF drawn with cairo. Imported on first use."""
import time, os, math


def _num(v, d=1, unit=''):
    return '—' if v is None else f'{v:.{d}f}{(" " + unit) if unit else ""}'


def metrics(s, ambient=None):
    sm = s.get('summary') or {}
    sw, st = sm.get('sustained_w'), sm.get('steady_tc')
    amb = ambient if ambient is not None else (s.get('conditions') or {}).get('ambient')
    cpw = (st - amb) / sw if st is not None and amb is not None and sw else None
    lp = sm.get('limits_s') or {}
    return [('Sustained power', sw, 1, 'W', 'more'), ('Steady CPU temperature', st, 1, '°C', 'less'),
            ('Max CPU temperature', sm.get('max_tc'), 0, '°C', 'less'), ('Max board temperature', sm.get('max_tb'), 0, '°C', 'less'),
            ('Rise per watt', sm.get('rise_per_w'), 2, '°C/W', 'less'), ('Thermal resistance', cpw, 2, '°C/W', 'less'),
            ('Time constant', sm.get('tau_s'), 0, 's', None), ('Time to thermal limit', sm.get('time_to_thermal_s'), 0, 's', 'more'),
            ('Thermal throttling', lp.get('THERMAL'), 0, 's', 'less'), ('EC throttle (PROCHOT)', lp.get('EC-PROCHOT'), 0, 's', 'less'),
            ('Fan 1 max', sm.get('fan1_max'), 0, 'rpm', None), ('Score', s.get('score'), 0, s.get('unit') or '', 'more')]


def compare(a, b):
    out = []
    for (name, va, d, u, good), (_n, vb, *_r) in zip(metrics(a), metrics(b)):
        delta = vb - va if va is not None and vb is not None else None
        better = None
        if delta is not None and good and abs(delta) > 1e-9:
            better = (delta > 0) == (good == 'more')
        out.append((name, _num(va, d, u), _num(vb, d, u), ('—' if delta is None else f'{delta:+.{d}f}'), better))
    return out


def write_pdf(path, a, b, sa, sb, setup_names=('', ''), device=''):
    """a, b: session dicts (A = before, B = after); sa, sb: their sample rows"""
    import cairo
    W, H = 595, 842
    surf = cairo.PDFSurface(path, W, H)
    cr = cairo.Context(surf)
    ink, muted, line = (0.08, 0.09, 0.11), (0.42, 0.45, 0.5), (0.85, 0.86, 0.88)
    ca, cb = (0.25, 0.45, 0.85), (0.85, 0.3, 0.25)

    def text(x, y, t, size=10, bold=False, col=ink, right=False):
        cr.select_font_face('Inter', cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(size)
        cr.set_source_rgb(*col)
        if right:
            x -= cr.text_extents(t).x_advance
        cr.move_to(x, y)
        cr.show_text(t)
    M = 40
    text(M, 56, 'Before / after', 20, True)
    text(M, 74, f"{device or 'Laptop'} · {time.strftime('%d %b %Y %H:%M')}", 10, col=muted)
    y = 104
    for lab, s, col, sn in (('A', a, ca, setup_names[0]), ('B', b, cb, setup_names[1])):
        cr.set_source_rgb(*col)
        cr.rectangle(M, y - 9, 10, 10)
        cr.fill()
        text(M + 16, y, f"{lab}: {s.get('name') or s.get('kind')} · {sn or 'no setup'} · "
                        f"{time.strftime('%d %b %H:%M', time.localtime(s.get('t_start') or 0))}", 10, True)
        y += 16
    # graph
    gx, gy, gw, gh = M, y + 10, W - 2 * M, 220
    cr.set_source_rgb(*line)
    cr.rectangle(gx, gy, gw, gh)
    cr.set_line_width(0.6)
    cr.stroke()
    span = max([1] + [r['t'] - rows[0]['t'] for rows in (sa, sb) if rows for r in rows[-1:]])
    tlo, thi = 25.0, 105.0
    for v in (40, 60, 80, 100):
        yy = gy + gh * (1 - (v - tlo) / (thi - tlo))
        cr.set_source_rgb(*line)
        cr.move_to(gx, yy)
        cr.line_to(gx + gw, yy)
        cr.stroke()
        text(gx + 3, yy - 2, f'{v} °C', 7, col=muted)
    for rows, col in ((sa, ca), (sb, cb)):
        if not rows:
            continue
        t0 = rows[0]['t']
        for key, dash, lo, hi in (('tc', [], tlo, thi), ('w', [3, 2], 0, 120)):
            pts = [(gx + gw * (r['t'] - t0) / span, gy + gh * (1 - (min(max(r[key], lo), hi) - lo) / (hi - lo)))
                   for r in rows if r.get(key) is not None]
            if len(pts) < 2:
                continue
            cr.set_source_rgb(*col)
            cr.set_dash(dash)
            cr.set_line_width(1.1)
            cr.move_to(*pts[0])
            for p in pts[1:]:
                cr.line_to(*p)
            cr.stroke()
            cr.set_dash([])
    text(gx, gy + gh + 12, f'CPU °C (solid) and package W (dashed, 0–120 W) over {span / 60:.0f} min', 8, col=muted)
    # table
    y = gy + gh + 40
    cols = (M, M + 230, M + 330, M + 430)
    for x, h in zip(cols, ('Metric', 'A', 'B', 'Δ (B − A)')):
        text(x, y, h, 9, True, muted)
    y += 6
    cr.set_source_rgb(*line)
    cr.move_to(M, y)
    cr.line_to(W - M, y)
    cr.stroke()
    y += 15
    for name, va, vb, d, better in compare(a, b):
        text(cols[0], y, name, 9.5)
        text(cols[1], y, va, 9.5)
        text(cols[2], y, vb, 9.5)
        text(cols[3], y, d + ('  better' if better else '  worse' if better is False else ''), 9.5,
             better is not None, (0.1, 0.55, 0.3) if better else (0.75, 0.2, 0.15) if better is False else ink)
        y += 16
    y += 10
    for lab, s in (('A', a), ('B', b)):
        c = s.get('conditions') or {}
        z = (c.get('zones') or {}).get('mmio') or {}
        bits = [f"ambient {c['ambient']} °C" if c.get('ambient') is not None else 'ambient not given',
                f"limits {z.get('pl1', '—')} / {z.get('pl2', '—')} W", f"fan 1 {c.get('fan1_mode') or '—'}",
                'valid' if s.get('valid') in (None, 1) else 'INVALID']
        text(M, y, f"{lab}: " + ' · '.join(bits), 8.5, col=muted)
        y += 13
        if s.get('notes'):
            text(M + 12, y, s['notes'][:110], 8.5, col=muted)
            y += 13
    text(M, H - 30, 'ZenBench · Mod Lab protocol ZB-Lab v1', 7.5, col=muted)
    surf.finish()
    return path
