#!/bin/sh
# Set BOTH laptop fans back to automatic control. Runs at boot (zenbench-fan-auto.service) and from uninstall.sh.
#   fan 1: asus hwmon pwm1_enable = 2
#   fan 2: clear bit 0x40 (force full) of EC RAM 0x37 via acpi_call - read-modify-write, ONLY that bit changes,
#          verified by read-back; skipped silently if /proc/acpi/call is not available or the read looks wrong.
# Test hooks (never set in production): ZENBENCH_TEST_HWMON, ZENBENCH_TEST_ACPI, ZENBENCH_TEST_ACPI_FILE, ZENBENCH_TEST_LOCK
HWMON=${ZENBENCH_TEST_HWMON:-/sys/class/hwmon}
CALL=${ZENBENCH_TEST_ACPI_FILE:-/proc/acpi/call}
LOCK=${ZENBENCH_TEST_LOCK:-/run/lock/zenbench-acpi_call.lock}

# ---- fan 1 (wait up to 30 s for asus-nb-wmi)
i=0
while [ $i -lt 30 ]; do
  done1=0
  for n in "$HWMON"/hwmon*/name; do
    if [ "$(cat "$n" 2>/dev/null)" = "asus" ] && [ -e "${n%/name}/pwm1_enable" ]; then
      echo 2 > "${n%/name}/pwm1_enable" && done1=1
    fi
  done
  [ $done1 = 1 ] && break
  i=$((i + 1)); sleep 1
done
[ $done1 = 1 ] || echo "zenbench: asus hwmon with pwm1_enable not found" >&2

# ---- fan 2
acpi() {                                   # one acpi_call: write the method string, print the result
  if [ -n "$ZENBENCH_TEST_ACPI" ]; then $ZENBENCH_TEST_ACPI "$1"; return; fi
  printf '%s' "$1" > "$CALL" 2>/dev/null || return 1
  tr -d '\000' < "$CALL"
}

is_byte() { case "$1" in 0x[0-9a-fA-F] | 0x[0-9a-fA-F][0-9a-fA-F]) return 0 ;; esac; return 1; }

fan2_auto() {
  if [ -z "$ZENBENCH_TEST_ACPI" ]; then
    [ -e "$CALL" ] || modprobe acpi_call 2>/dev/null
    [ -w "$CALL" ] || return 0
  fi
  v=$(acpi '\_SB.PC00.LPCB.EC0.RRAM 0xCC 0x37') || return 0
  is_byte "$v" || return 0                 # read failed / unexpected -> do not write
  n=$((v))
  [ "$n" -gt 0 ] && [ "$n" -lt 255 ] || return 0
  [ $((n & 64)) -ne 0 ] || return 0        # already auto: nothing to write
  new=$((n & ~64 & 255))
  acpi "$(printf '\\_SB.PC00.LPCB.EC0.WRAM 0xCD 0x37 0x%02x' "$new")" >/dev/null
  rb=$(acpi '\_SB.PC00.LPCB.EC0.RRAM 0xCC 0x37')
  if ! is_byte "$rb" || [ $((rb)) -ne "$new" ]; then
    echo "zenbench: fan 2 back to auto failed (0x37 reads '$rb')" >&2
  fi
}

if command -v flock >/dev/null 2>&1 && ( : 9>"$LOCK" ) 2>/dev/null; then
  ( flock 9; fan2_auto ) 9>"$LOCK"
else
  fan2_auto
fi
exit 0
