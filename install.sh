#!/bin/sh
set -eu
cd -- "$(dirname -- "$0")"
if [ "$(id -u)" != 0 ]; then
    echo 'Run this installer with sudo in your local terminal.' >&2
    exit 1
fi
test -x /usr/bin/acpidbg
test -x /usr/bin/python3
# Never silently replace an unrelated installation.
for pair in 'workaround.py:/usr/local/libexec/rz16-touchpad.py' 'rz16-touchpad.service:/etc/systemd/system/rz16-touchpad.service'; do
    src=${pair%%:*}
    dst=${pair#*:}
    if [ -e "$dst" ] && ! cmp -s "$src" "$dst"; then
        echo "STOP: $dst already exists with different content." >&2
        exit 1
    fi
done
/usr/bin/python3 -m unittest -v test_workaround.py
install -d -o root -g root -m 0755 /usr/local/libexec
install -o root -g root -m 0644 workaround.py /usr/local/libexec/rz16-touchpad.py
install -o root -g root -m 0644 rz16-touchpad.service /etc/systemd/system/rz16-touchpad.service
systemd-analyze verify /etc/systemd/system/rz16-touchpad.service
systemctl daemon-reload
# Start before enabling: do not enable automatic intervention if this start fails.
if ! systemctl start rz16-touchpad.service || ! systemctl is-active --quiet rz16-touchpad.service; then
    journalctl -u rz16-touchpad.service -n 60 --no-pager
    echo 'STOP: start failed; installer did not enable the service.' >&2
    exit 1
fi
systemctl enable rz16-touchpad.service
systemctl is-enabled rz16-touchpad.service
systemctl is-active rz16-touchpad.service
journalctl -u rz16-touchpad.service -n 40 --no-pager
echo 'Installed. Reboot validation remains necessary. Rollback: see UNINSTALL.md.'
