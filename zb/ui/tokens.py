"""Design tokens (Amendment C §C2.1). The only place drawn (cairo) widgets read colours from."""


def _rgb(h):
    h = h.lstrip('#')
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


DARK = {
    'base': '#12161c', 'surface': '#1a2029', 'raised': '#232b36', 'hover': '#2c3644', 'line': '#2e3946', 'ctl': '#5d6b7c',
    'ink': '#e6edf5', 'ink2': '#b7c2d0', 'muted': '#8a97a8', 'header': '#161b22',
    'power': '#f2b63d', 'tc': '#ff6b6b', 'tb': '#ff9f45', 'probe': '#5ac8fa', 'volt': '#6bd49b', 'clock': '#5aa9ff',
    'clock2': '#9ccbff', 'fan': '#b48cff', 'fan2': '#d6c2ff', 'mem': '#4fd1c5',
    'crit': '#ff5d5d', 'warn': '#f2b63d', 'ok': '#57d08a', 'on_crit': '#1a0d0d', 'on_warn': '#241a05', 'on_ok': '#06210f',
    'crit_tint': '#412429', 'crit_tint_fg': '#ffd2d2', 'warn_tint': '#363021', 'warn_tint_fg': '#ffe7b3',
    'info_tint': '#232b36', 'accent': '#c8f55a', 'on_accent': '#12161c', 'accent_text': '#c8f55a', 'focus': '#c8f55a',
}
LIGHT = {
    'base': '#f3f5f8', 'surface': '#ffffff', 'raised': '#e9edf2', 'hover': '#dde3ea', 'line': '#d5dbe3', 'ctl': '#8a95a3',
    'ink': '#141a22', 'ink2': '#3a4553', 'muted': '#5a6676', 'header': '#e9edf2',
    'power': '#946000', 'tc': '#d03535', 'tb': '#b4540a', 'probe': '#0a6f99', 'volt': '#157347', 'clock': '#1863c7',
    'clock2': '#4a86d8', 'fan': '#6b3fd1', 'fan2': '#8f6be0', 'mem': '#0b756e',
    'crit': '#c62828', 'warn': '#f2b63d', 'ok': '#157347', 'on_crit': '#ffffff', 'on_warn': '#141a22', 'on_ok': '#ffffff',
    'crit_tint': '#f9eaea', 'crit_tint_fg': '#7a1010', 'warn_tint': '#fcefd4', 'warn_tint_fg': '#5c3b00',
    'info_tint': '#e9edf2', 'accent': '#4d7c0f', 'on_accent': '#ffffff', 'accent_text': '#3f6212', 'focus': '#3f6212',
}
SERIES = {'w': 'power', 'tc': 'tc', 'tb': 'tb', 'zc_t0': 'probe', 'zc_t1': 'probe', 'zc_t2': 'probe', 'zc_t3': 'probe',
          'vcore': 'volt', 'p_mhz': 'clock', 'peff': 'clock', 'e_mhz': 'clock2', 'eeff': 'clock2', 'f1': 'fan',
          'zc_rpm': 'fan', 'f2': 'fan2', 'zc_duty': 'fan2', 'ram': 'mem'}
_state = {'dark': True}


def set_dark(d):
    _state['dark'] = bool(d)


def is_dark():
    return _state['dark']


def hexv(name):
    return (DARK if _state['dark'] else LIGHT)[name]


def c(name):
    """RGB tuple of a token in the current theme"""
    return _rgb(hexv(name))


def series(key):
    return c(SERIES.get(key, 'ink'))


def luminance(rgb):
    def ch(v):
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(x) for x in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    la, lb = luminance(_rgb(a) if isinstance(a, str) else a), luminance(_rgb(b) if isinstance(b, str) else b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def css_defines(theme):
    t = DARK if theme == 'dark' else LIGHT
    out = [f'@define-color zb_{k} {v};' for k, v in t.items()]
    out += ['@define-color window_bg_color @zb_base;', '@define-color view_bg_color @zb_base;',
            '@define-color card_bg_color @zb_surface;', '@define-color popover_bg_color @zb_raised;',
            '@define-color dialog_bg_color @zb_surface;', '@define-color headerbar_bg_color @zb_header;',
            '@define-color sidebar_bg_color @zb_header;', '@define-color accent_bg_color @zb_accent;',
            '@define-color accent_fg_color @zb_on_accent;', '@define-color accent_color @zb_accent_text;',
            '@define-color destructive_bg_color @zb_crit;', '@define-color destructive_fg_color @zb_on_crit;',
            '@define-color warning_color @zb_warn;', '@define-color success_color @zb_ok;', '@define-color error_color @zb_crit;',
            '@define-color window_fg_color @zb_ink;', '@define-color view_fg_color @zb_ink;', '@define-color headerbar_fg_color @zb_ink;']
    return '\n'.join(out)
