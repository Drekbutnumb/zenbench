#!/usr/bin/python3 -I
"""ZenBench built-in load for learning sessions (runs as the user, never as root).

  zb_load.py --secs N [--procs K]            steady load on K processes (default: all CPUs)
  zb_load.py --quantum Q --gap G --cycles C  bursts: Q work units, G s pause, C times
Prints one JSON line per second (steady) or per burst: {"t", "work"} so ZenBench can score work per watt.
ZENBENCH_LOAD_CMD (tests) replaces the worker with a fake.
"""
import os, sys, json, time, argparse, multiprocessing as mp


def spin(stop_at, q):
    n = 0
    x = 1.0001
    while time.time() < stop_at:
        for _ in range(20000):
            x = x * 1.0000001 + 1e-9
        n += 1
    q.put(n)


def burst_worker(units, q):
    x = 1.0001
    for _ in range(units):
        for _ in range(20000):
            x = x * 1.0000001 + 1e-9
    q.put(units)


def main():
    a = argparse.ArgumentParser()
    a.add_argument('--secs', type=int)
    a.add_argument('--procs', type=int, default=os.cpu_count() or 4)
    a.add_argument('--quantum', type=int)
    a.add_argument('--gap', type=float, default=6)
    a.add_argument('--cycles', type=int, default=15)
    o = a.parse_args()
    procs = max(1, min(64, o.procs))
    if os.environ.get('ZENBENCH_LOAD_CMD'):
        os.execvp('sh', ['sh', '-c', os.environ['ZENBENCH_LOAD_CMD']])
    q = mp.Queue()
    if o.secs:
        t0 = time.time()
        while time.time() - t0 < o.secs:
            stop = min(time.time() + 1.0, t0 + o.secs)
            ps = [mp.Process(target=spin, args=(stop, q)) for _ in range(procs)]
            for p in ps:
                p.start()
            work = sum(q.get() for _ in ps)
            for p in ps:
                p.join()
            print(json.dumps({'t': round(time.time() - t0, 2), 'work': work}), flush=True)
    elif o.quantum:
        for c in range(max(1, min(500, o.cycles))):
            t1 = time.time()
            ps = [mp.Process(target=burst_worker, args=(o.quantum, q)) for _ in range(procs)]
            for p in ps:
                p.start()
            sum(q.get() for _ in ps)
            for p in ps:
                p.join()
            print(json.dumps({'cycle': c, 'secs': round(time.time() - t1, 3)}), flush=True)
            time.sleep(max(0.0, o.gap))


if __name__ == '__main__':
    main()
