"""Boot-time workaround for the verified RZ 16 ACPI resource initialization bug."""
import fcntl
import hashlib
import os
from pathlib import Path
import re
import subprocess
import time

TP = r'\_SB.PC00.I2C0.TPD0.'
DSDT_SHA256 = 'e2eedb64785672a767feb28978918968c9304d1f5ef98e743fee3e8367735648'
EXPECTED = (0x2c, 0x20)
DEVICE = Path('/sys/bus/platform/devices/i2c_designware.0')
DRIVER = Path('/sys/bus/platform/drivers/i2c_designware')
RUNTIME = Path('/run/rz16-touchpad')


def repair(hw):
    hw.validate_identity()
    hw.wait_controller()
    if hw.clients():
        print('I2C controller already has clients; leaving it untouched.', flush=True)
        return
    resources = hw.validate_state()
    if resources not in [(0, 0), EXPECTED]:
        raise RuntimeError('Unexpected resources; refusing to overwrite them')
    hw.reserve_attempt()
    if resources == (0, 0):
        hw.initialize()
    if hw.read_resources() != EXPECTED:
        raise RuntimeError('Firmware did not provide 0x2c/0x20; no rebind')
    if not hw.clients():
        hw.rebind()
    hw.verify()


class Linux:
    def evaluate(self, name):
        r = subprocess.run(['/usr/bin/acpidbg', '-b', 'evaluate ' + name],
                           capture_output=True, text=True, timeout=8)
        text = r.stdout + r.stderr
        values = re.findall(r'\[Integer\]\s*=\s*([0-9a-fA-F]+)', text)
        if r.returncode or re.search(r'AE_[A-Z_]+|ACPI Error|failed', text, re.I) or len(values) != 1:
            raise RuntimeError('ACPI read/evaluation failed for ' + name + ': ' + text)
        value = int(values[0], 16)
        print(name, '=', hex(value), flush=True)
        return value

    def validate_identity(self):
        if os.geteuid() != 0:
            raise RuntimeError('Root is required')
        for key, value in [('sys_vendor', 'THUNDEROBOT'), ('product_name', 'RZ 16')]:
            if (Path('/sys/class/dmi/id') / key).read_text().strip() != value:
                raise RuntimeError('Unsupported system')
        if hashlib.sha256(Path('/sys/firmware/acpi/tables/DSDT').read_bytes()).hexdigest() != DSDT_SHA256:
            raise RuntimeError('DSDT changed; review workaround before applying')

    def wait_controller(self):
        for _ in range(40):
            if (DEVICE / 'driver').is_symlink():
                if (DEVICE / 'driver').resolve() != DRIVER:
                    raise RuntimeError('Unexpected I2C controller driver')
                if '/0000:00:15.0/' not in str(DEVICE.resolve()):
                    raise RuntimeError('Unexpected PCI parent')
                return
            time.sleep(0.5)
        raise RuntimeError('Target I2C controller unavailable')

    def clients(self):
        parent = DEVICE.resolve(strict=True)
        return [p for p in Path('/sys/bus/i2c/devices').iterdir()
                if not re.fullmatch(r'i2c-\d+', p.name) and parent in p.resolve().parents]

    def read_resources(self):
        return self.evaluate(TP + 'BADR'), self.evaluate(TP + 'HID2')

    def validate_state(self):
        expected = {r'\OSYS': 0x7df, r'\TPDT': 5, r'\DTPD': 2, r'\TPDM': 0,
                    r'\_SB.PC00.I2C0.I2CX': 0, TP + 'TPON': 15,
                    r'\GPDI': 0x08100016}
        for name, value in expected.items():
            if self.evaluate(name) != value:
                raise RuntimeError('Firmware state changed: ' + name)
        return self.read_resources()

    def reserve_attempt(self):
        # /run is reset on reboot. Retain the marker across service restarts.
        with (RUNTIME / 'attempted').open('x') as f:
            f.write('One attempt only; reboot before retrying a failed intervention.\n')

    def initialize(self):
        print('Initializing existing firmware ICOF once.', flush=True)
        if self.evaluate(TP + 'ICOF') != 0:
            raise RuntimeError('ICOF returned unexpected status')

    def rebind(self):
        if self.clients():
            raise RuntimeError('Client appeared; refusing to detach it')
        print('Rebinding only platform i2c_designware.0.', flush=True)
        try:
            (DRIVER / 'unbind').write_text('i2c_designware.0')
        finally:
            if not (DEVICE / 'driver').exists():
                (DRIVER / 'bind').write_text('i2c_designware.0')

    def verify(self):
        # HID probing may be asynchronous. Require an input touchpad below this controller.
        for _ in range(40):
            for p in Path('/sys/class/input').glob('event*/device/name'):
                try:
                    if (DEVICE.resolve() in p.resolve().parents and
                            'Touchpad' in p.read_text() and '36B6C003' in p.read_text()):
                        print('Touchpad input device registered:', p.read_text().strip(), flush=True)
                        return
                except FileNotFoundError:
                    pass
            time.sleep(0.5)
        raise RuntimeError('No touchpad input device after initialization; inspect kernel journal')


def main():
    if os.geteuid() != 0:
        raise RuntimeError('Run via the root-owned systemd service')
    RUNTIME.mkdir(mode=0o700, exist_ok=True)
    with (RUNTIME / 'lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        repair(Linux())


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print('STOP:', error, flush=True)
        raise SystemExit(1)
