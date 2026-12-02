"""Benchmark output parsers. No GTK."""
import re, statistics


def parse_cinebench(t):
    """Cinebench R23 console: one 'CB <score>' line per finished pass (wine noise ignored)."""
    passes = [float(x) for x in re.findall(r'^\s*CB\s+([0-9]+(?:\.[0-9]+)?)', t, re.M)]
    if not passes:
        passes = [float(x) for x in re.findall(r'(?:score|pts)\D{0,3}([0-9]{3,6}(?:\.[0-9]+)?)', t, re.I)]
    if not passes:
        return {}
    if len(passes) == 1:
        return {'score': passes[0], 'unit': 'pts', 'passes': passes, 'warmup': None,
                'text': f'{passes[0]:.0f} pts (1 pass)'}
    rest = passes[1:]
    med = statistics.median(rest)
    return {'score': med, 'unit': 'pts', 'passes': passes, 'warmup': passes[0],
            'text': f"{med:.0f} pts  (median of {len(rest)} passes after warm-up {passes[0]:.0f}; "
                    f"min {min(rest):.0f} max {max(rest):.0f})"}


def parse_result(kind, t):
    """-> {'score': float main number, 'unit', 'text', 'passes', 'warmup'} (empty dict if nothing found)"""
    if kind == 'cinebench':
        return parse_cinebench(t)
    if kind == '7zip':
        res = re.findall(r'(Compression|Decompression) Rating:.*?Average:\s*([\d.]+)\s*MIPS', t, re.S)
        if res:
            comp = next((float(v) for k, v in res if k == 'Compression'), float(res[0][1]))
            return {'score': comp, 'unit': 'MIPS', 'text': '  ·  '.join(f'{k} {v} MIPS' for k, v in res)}
        m = re.findall(r'Average:\s*([\d.]+)\s*MIPS', t)
        return {'score': float(m[0]), 'unit': 'MIPS', 'text': '  ·  '.join(m) + ' MIPS'} if m else {}
    if kind == 'geekbench':
        sc = re.search(r'Single-Core Score\s+(\d+)', t)
        mc = re.search(r'Multi-Core Score\s+(\d+)', t)
        url = re.search(r'https://browser\.geekbench\.com/\S+', t)
        parts = ([f'Single {sc.group(1)}'] if sc else []) + ([f'Multi {mc.group(1)}'] if mc else []) + \
                ([url.group(0)] if url else [])
        return {'score': float(mc.group(1)) if mc else None, 'unit': 'multi', 'text': '  ·  '.join(parts)} if parts else {}
    if kind == 'blender':
        m = re.findall(r'([\d.]+)\s*samples? per minute', t, re.I)
        return ({'score': float(m[0]), 'unit': 'samples/min', 'text': 'samples/min: ' + ', '.join(m)} if m else
                {'text': 'see the Blender launcher window for the score'})
    if kind == 'stress':
        m = re.search(r'\]\s+cpu\s+(\d+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)', t)
        return {'score': float(m.group(5)), 'unit': 'bogo ops/s',
                'text': f'{float(m.group(5)):.0f} bogo ops/s  ({m.group(1)} ops)'} if m else {}
    return {}

