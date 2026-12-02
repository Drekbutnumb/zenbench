#!/usr/bin/env bash
# ZenBench uninstaller (keeps ~/vrlog-*.csv, ~/zenbench-results.txt and ~/.config/zenbench)
# Never touches /usr/local/bin/power-profile-auto or its service/timer.
set -uo pipefail
[ "$EUID" -eq 0 ] || exec sudo bash "$0" "$@"
pkill -f /usr/local/lib/zenbench/zenbench.py 2>/dev/null
pkill -f /usr/local/lib/zenbench/zenbench-helper 2>/dev/null
sleep 1
[ -x /usr/local/lib/zenbench/zenbench-fan-auto.sh ] && /usr/local/lib/zenbench/zenbench-fan-auto.sh
# a ZenBench power-limit override is active this boot -> hand control back to your own script
if [ -f /run/zenbench/override ]; then
  rm -f /run/zenbench/override
  [ -x /usr/local/bin/power-profile-auto ] && /usr/local/bin/power-profile-auto && echo "Power limits restored by power-profile-auto."
fi
rm -rf /run/zenbench
systemctl disable zenbench-fan-auto.service >/dev/null 2>&1
rm -f /etc/systemd/system/zenbench-fan-auto.service
systemctl daemon-reload
rm -rf /usr/local/lib/zenbench
rm -f /usr/share/polkit-1/actions/io.github.zenbench.policy /usr/share/applications/io.github.zenbench.desktop
rm -f /etc/modules-load.d/zenbench.conf /etc/udev/rules.d/70-zencool.rules
udevadm control --reload 2>/dev/null || true
update-desktop-database -q /usr/share/applications 2>/dev/null || true
echo "ZenBench removed. Fan is on auto. Your logs and results were kept."
