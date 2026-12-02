"""Benchmark definitions."""
import os, shlex, shutil
from zb.core.common import HOME, TEST_STRESS_SECS


def bench_def(key, cfg, stress_secs):
    q = shlex.quote
    if key in ('cb3', 'cb10'):
        sec = 180 if key == 'cb3' else 600
        if TEST_STRESS_SECS:
            sec = int(TEST_STRESS_SECS)
        exe = os.path.join(cfg['cinebench_dir'], cfg['cinebench_exe'])
        return dict(name=f'Cinebench R23 {sec // 60} min' if sec >= 60 else f'Cinebench R23 {sec} s', kind='cinebench',
                    cwd=cfg['cinebench_dir'], need=[exe, cfg['wine']], answers=[],
                    cmd=f'WINEDEBUG=-all WINE_D3D_CONFIG=renderer=vulkan {q(cfg["wine"])} {q(cfg["cinebench_exe"])} '
                        f'g_CinebenchCpuXTest=true g_CinebenchMinimumTestDuration={sec}')
    if key == '7zip':
        return dict(name='7-Zip', kind='7zip', cwd=cfg['phoronix_dir'], cmd='./phoronix-test-suite benchmark pts/compress-7zip',
                    need=[os.path.join(cfg['phoronix_dir'], 'phoronix-test-suite')],
                    answers=[(r'save (these )?test results[^\n]*\(Y/n\)', 'n\n')])
    if key == 'geekbench':
        return dict(name='Geekbench', kind='geekbench', cwd=cfg['geekbench_dir'], cmd='./geekbench7',
                    need=[os.path.join(cfg['geekbench_dir'], 'geekbench7')], answers=[])
    if key == 'blender':
        return dict(name='Blender', kind='blender', cwd=cfg['blender_dir'], cmd='./benchmark-launcher',
                    need=[os.path.join(cfg['blender_dir'], 'benchmark-launcher')], answers=[])
    if key == 'stress':
        sec = int(TEST_STRESS_SECS) if TEST_STRESS_SECS else stress_secs
        return dict(name=f'Stress {sec // 60} min' if sec >= 60 else f'Stress {sec} s', kind='stress', cwd=HOME,
                    cmd=f'stress-ng --cpu 0 -t {sec} --metrics-brief', need=['stress-ng'], answers=[])
    if key == 'learn':
        import sys
        sec = int(TEST_STRESS_SECS) if TEST_STRESS_SECS else stress_secs
        load = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'zb_load.py')
        return dict(name=f'AI learning run {sec // 60} min' if sec >= 60 else f'AI learning run {sec} s', kind='learn', cwd=HOME,
                    cmd=f'{q(sys.executable)} -I {q(load)} --secs {sec}', need=[sys.executable], answers=[])
    raise KeyError(key)


def missing_exe(need):
    for p in need:
        if '/' in p:
            if not os.access(p, os.R_OK if p.lower().endswith('.exe') else os.X_OK):
                return p
        elif not shutil.which(p):
            return p
    return None
