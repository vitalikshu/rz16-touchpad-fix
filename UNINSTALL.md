# Remove the workaround

Run in a local terminal:

```sh
sudo systemctl disable --now rz16-touchpad.service
sudo rm -- /etc/systemd/system/rz16-touchpad.service /usr/local/libexec/rz16-touchpad.py
sudo systemctl daemon-reload
```

Then reboot. Stopping this oneshot service does not undo GPIO/controller changes already made during the current boot. It prevents subsequent automatic application; reboot restores initial firmware/controller state. The runtime attempt marker is cleared by reboot.

No changes were made to GRUB, initramfs, ACPI tables, or Windows drivers.
