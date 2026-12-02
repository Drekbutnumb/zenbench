#!/usr/bin/python3 -I
"""ZenCool guardian: started by ZenBench while the blower runs in FIX or software-curve mode.

It inherits the serial fd (argv[1]) and blocks on stdin. If ZenBench dies for any reason (even SIGKILL), stdin
reaches EOF and the guardian writes `AUTO` so the firmware curve takes over again. One byte 'D' on stdin
disarms it (mode left FIX/SW): it then exits without writing. No polling, no CPU while waiting.
"""
import os, sys


def main():
    fd = int(sys.argv[1])
    line = (sys.argv[2] if len(sys.argv) > 2 else 'AUTO').encode() + b'\n'
    try:
        while True:
            b = os.read(0, 1)
            if not b:
                break                      # ZenBench gone
            if b == b'D':
                return                     # disarmed: nothing to do
    except OSError:
        pass
    try:
        os.write(fd, line)
    except OSError:
        pass


if __name__ == '__main__':
    main()
