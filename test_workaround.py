import unittest
from unittest.mock import patch
from pathlib import Path
import subprocess
import tempfile
from workaround import repair, Linux


class Fake:
    def __init__(self):
        self.events = []
        self.occupied = False
        self.valid = True
        self.resources = (0, 0)
        self.after_init = (0x2c, 0x20)

    def validate_identity(self):
        self.events.append('identity')
        if not self.valid:
            raise RuntimeError('different firmware')

    def wait_controller(self): pass
    def clients(self): return ['client'] if self.occupied else []
    def validate_state(self): return self.resources
    def reserve_attempt(self): self.events.append('reserve')
    def initialize(self):
        self.events.append('ICOF')
        self.resources = self.after_init
    def read_resources(self): return self.resources
    def rebind(self): self.events.append('rebind')
    def verify(self): self.events.append('verify')


class RepairTests(unittest.TestCase):
    def test_existing_client_is_not_disrupted(self):
        h = Fake(); h.occupied = True
        repair(h)
        self.assertEqual(h.events, ['identity'])

    def test_wrong_firmware_never_writes(self):
        h = Fake(); h.valid = False
        with self.assertRaises(RuntimeError): repair(h)
        self.assertEqual(h.events, ['identity'])

    def test_initializes_before_enumeration(self):
        h = Fake(); repair(h)
        self.assertEqual(h.events, ['identity', 'reserve', 'ICOF', 'rebind', 'verify'])

    def test_bad_resources_prevent_rebind(self):
        h = Fake(); h.after_init = (0, 0)
        with self.assertRaises(RuntimeError): repair(h)
        self.assertNotIn('rebind', h.events)

    def test_initialized_resources_do_not_repeat_gpio_write(self):
        h = Fake(); h.resources = (0x2c, 0x20)
        repair(h)
        self.assertNotIn('ICOF', h.events)
        self.assertIn('rebind', h.events)

    def test_unexpected_resources_are_not_overwritten(self):
        h = Fake(); h.resources = (0x15, 1)
        with self.assertRaises(RuntimeError): repair(h)
        self.assertNotIn('reserve', h.events)

    def test_acpi_integer_response(self):
        result = subprocess.CompletedProcess([], 0, '[Integer] = 000000000000002C', '')
        with patch('workaround.subprocess.run', return_value=result):
            self.assertEqual(Linux().evaluate('TEST'), 0x2c)

    def test_acpi_errors_or_ambiguous_output_are_rejected(self):
        for code, output in [(0, 'ACPI Error: AE_NOT_EXIST'), (0, ''),
                             (1, '[Integer] = 2C'),
                             (0, '[Integer] = 2C\n[Integer] = 20')]:
            with self.subTest(code=code, output=output):
                result = subprocess.CompletedProcess([], code, output, '')
                with patch('workaround.subprocess.run', return_value=result):
                    with self.assertRaises(RuntimeError): Linux().evaluate('TEST')

    def test_attempt_marker_prevents_second_intervention(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch('workaround.RUNTIME', Path(directory)):
                Linux().reserve_attempt()
                with self.assertRaises(FileExistsError): Linux().reserve_attempt()


if __name__ == '__main__': unittest.main()
