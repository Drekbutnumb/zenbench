#!/usr/bin/env bash
# ZenBench installer:  ./install.sh
set -euo pipefail
[ "$EUID" -eq 0 ] || exec sudo bash "$0" "$@"
cd "$(dirname "$(readlink -f "$0")")"

echo "[1/6] Dependencies..."
apt-get install -y python3 python3-gi python3-gi-cairo gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-vte-3.91 util-linux >/dev/null
apt-get install -y pkexec >/dev/null 2>&1 || apt-get install -y policykit-1 >/dev/null 2>&1 || true
command -v pkexec >/dev/null || { echo "ERROR: pkexec not found"; exit 1; }

echo "[2/6] Files -> /usr/local/lib/zenbench"
install -d -m 755 /usr/local/lib/zenbench
install -m 755 -o root -g root zenbench-helper zenbench-fan-auto.sh /usr/local/lib/zenbench/
install -m 644 -o root -g root zb_brain.py /usr/local/lib/zenbench/
install -m 644 -o root -g root zb_explore.py /usr/local/lib/zenbench/
install -m 644 -o root -g root zenbench.py /usr/local/lib/zenbench/
rm -rf /usr/local/lib/zenbench/zb
cp -r zb /usr/local/lib/zenbench/zb
find /usr/local/lib/zenbench/zb -name __pycache__ -prune -exec rm -rf {} +
chown -R root:root /usr/local/lib/zenbench/zb
find /usr/local/lib/zenbench/zb -type d -exec chmod 755 {} +
find /usr/local/lib/zenbench/zb -type f -exec chmod 644 {} +

echo "[3/6] polkit policy + modules (msr, acpi_call)"
install -m 644 io.github.zenbench.policy /usr/share/polkit-1/actions/io.github.zenbench.policy
printf 'msr\nacpi_call\n' > /etc/modules-load.d/zenbench.conf
modprobe msr || true
modprobe acpi_call || echo "      WARNING: acpi_call not loaded (EC temps will show n/a)"

echo "[4/6] Boot service: fan -> auto at every boot"
install -m 644 zenbench-fan-auto.service /etc/systemd/system/zenbench-fan-auto.service
systemctl daemon-reload
systemctl enable zenbench-fan-auto.service >/dev/null 2>&1
/usr/local/lib/zenbench/zenbench-fan-auto.sh || true

echo "[5/6] ZenCool controller access (udev, no dialout group needed)"
install -m 644 70-zencool.rules /etc/udev/rules.d/70-zencool.rules
udevadm control --reload 2>/dev/null || true
udevadm trigger --subsystem-match=tty 2>/dev/null || true

echo "[6/6] App menu entry"
install -m 644 io.github.zenbench.desktop /usr/share/applications/io.github.zenbench.desktop
update-desktop-database -q /usr/share/applications 2>/dev/null || true

echo "Done. Open 'ZenBench' from the app menu."
