"""stand-in for /proc/acpi/call in tests: argv[1] = method string, prints what acpi_call would return"""
import os, sys, re
R = os.environ['ZENBENCH_ROOT']
cmd = sys.argv[1]
m = re.match(r'^\\_SB\.PC00\.LPCB\.EC0\.(RRAM 0xCC 0x37|WRAM 0xCD 0x37 0x([0-9a-f]{2}))$', cmd)
if not m:
    print('Error: unknown method'); sys.exit(0)
if m.group(2):
    open(R + '/sim/ec_writes.log', 'a').write(cmd + '\n')
    open(R + '/sim/ecram_37', 'w').write('0x' + m.group(2))
    print('0x0')
elif os.path.exists(R + '/sim/ec37_fail'):
    print('Error: AE_TIME')
else:
    print(hex(int(open(R + '/sim/ecram_37').read().strip(), 16)))
