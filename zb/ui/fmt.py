"""Number and unit formatting (Amendment C §C6.2). All visible numbers go through here."""
import time

DASH = '—'
MINUS = '−'
NNBSP = ' '


def _sign(v, txt):
    return txt.replace('-', MINUS) if v < 0 else txt


def num(v, dec=0):
    if v is None:
        return DASH
    try:
        return _sign(v, f'{v:.{dec}f}')
    except (TypeError, ValueError):
        return DASH


def power(v, limit=False):
    if v is None:
        return DASH
    return f'{v:.0f} W' if limit or v >= 100 else f'{v:.1f} W'


def limits(pl1, pl2):
    """sustained / burst"""
    if pl1 is None or pl2 is None:
        return DASH
    return f'{pl1:g} / {pl2:g} W'


def temp(v, probe=False):
    if v is None:
        return DASH
    return f'{v:.1f} °C' if probe else f'{v:.0f} °C'


def volt(v):
    return DASH if v is None else f'{v:.3f} V'


def amps(v):
    return DASH if v is None else f'{v:.0f} A'


def mhz(v):
    return DASH if v is None else f'{v:.0f} MHz'


def rpm(v):
    return DASH if v is None else f'{v:.0f} rpm'


def mem(gb):
    if gb is None:
        return DASH
    return f'{gb * 1024:.0f} MB' if gb < 1 else f'{gb:.1f} GB'


def pct(v, delta=False):
    if v is None:
        return DASH
    if delta:
        s = f'{v:+.1f} %'
        return s.replace('-', MINUS)
    return f'{v:.0f} %'


def duration(s):
    if s is None:
        return DASH
    s = int(max(0, s))
    if s >= 3600:
        return f'{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}'
    return f'{s // 60}:{s % 60:02d}'


def clock(t=None, seconds=False):
    return time.strftime('%H:%M:%S' if seconds else '%H:%M', time.localtime(t))


def date(t):
    lt = time.localtime(t)
    if lt.tm_year == time.localtime().tm_year:
        return time.strftime('%-d %b', lt)
    return time.strftime('%-d %b %Y', lt)


def date_time(t):
    return f'{date(t)} {clock(t)}' if t else DASH


def score(v):
    if v is None:
        return DASH
    s = f'{v:,.0f}'.replace(',', NNBSP)
    return s


def range_(a, b, unit=''):
    return f'{a:g}–{b:g}' + (f' {unit}' if unit else '')
