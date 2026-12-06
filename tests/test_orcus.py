"""ORCUS stock inventory, SUPER build verification and relocation study."""
import contextlib
import io
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from ORCUS import __main__ as cli
from ORCUS import build, inspect, relocate, target as T


class OrcusInventoryTests(unittest.TestCase):
    def test_all_archived_images_verify(self):
        inventory = inspect.inventory()
        self.assertEqual(set(inventory['images']), set(T.IMAGES))
        for role, info in inventory['images'].items():
            with self.subTest(role=role):
                self.assertTrue(info['verified'])
                self.assertEqual(int(info['base'], 16), T.IMAGES[role].base)
                self.assertEqual(int(info['reset_vector'], 16), T.IMAGES[role].reset_vector)
                self.assertEqual(info['sha256'], T.IMAGES[role].sha256)
        self.assertEqual(inventory['vid'], hex(T.VID))
        self.assertEqual(inventory['mouse_pid']['app'], hex(T.MOUSE_APP_PID))
        self.assertEqual(inventory['receiver_pid']['app'], hex(T.RECEIVER_APP_PID))
        self.assertTrue(inventory['super_adapted'])
        self.assertTrue(inventory['preview_available'])
        self.assertFalse(inventory['flash_available'])

    def test_fingerprint_mismatch_is_rejected(self):
        broken = replace(T.IMAGES['mouse'], sha256='0' * 64)
        with patch.dict(T.IMAGES, {'mouse': broken}):
            with self.assertRaisesRegex(ValueError, 'fingerprint changed'):
                inspect.inspect_image('mouse')

    def test_unknown_role_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'unknown image role'):
            inspect.inspect_image('receiver')

    def test_all_source_constants_have_expected_identity(self):
        self.assertEqual((T.VID, T.MOUSE_APP_PID, T.MOUSE_BL_PID), (0x37B0, 0x0042, 0x0043))
        self.assertEqual((T.RECEIVER_APP_PID, T.RECEIVER_BL_PID), (0x0036, 0x0037))
        self.assertEqual(T.VERSION, '0.0.1.9')
        self.assertTrue(T.SUPER_ADAPTED)
        for facts in T.IMAGES.values():
            with self.subTest(role=facts.role):
                self.assertTrue(facts.path.is_file())
                self.assertEqual(facts.span, facts.end - facts.base)
                self.assertEqual(facts.gap_bytes, facts.span - facts.defined_bytes)


class OrcusBuildTests(unittest.TestCase):
    def test_patch_and_verify_three_image_build(self):
        with tempfile.TemporaryDirectory() as folder:
            options = ['--output-dir', folder]
            with contextlib.redirect_stdout(io.StringIO()) as output:
                self.assertEqual(cli.main(['patch', *options]), 0)
            report = json.loads(output.getvalue())
            self.assertEqual(set(report['artifacts']), set(T.IMAGES))
            self.assertGreater(report['artifacts']['mouse']['changed_bytes'], 0)
            self.assertGreater(report['artifacts']['receiver_cpurad']['changed_bytes'], 0)
            cpuapp = Path(folder) / build.FILENAMES['receiver_cpuapp']
            self.assertEqual(cpuapp.read_bytes(), T.IMAGES['receiver_cpuapp'].path.read_bytes())
            self.assertEqual(report['verification']['mouse']['downshift_sites'], 14)
            self.assertEqual(report['verification']['receiver_cpurad']['sof_irq_cases'], 7)
            self.assertGreaterEqual(report['verification']['advanced']['fps_cases'], 40)
            self.assertGreaterEqual(report['verification']['advanced']['lock_cases'], 4)
            self.assertEqual(report['verification']['advanced']['smoothing_cases'], 6)
            self.assertEqual(report['verification']['advanced']['snapshot_cases'], 4)
            self.assertEqual(report['verification']['advanced']['persistence_cases'], 9)
            self.assertGreaterEqual(report['verification']['advanced']['paired_abs_cases'], 12)
            self.assertTrue(report['full_super'])
            self.assertFalse(report['flash_available'])
            with contextlib.redirect_stdout(io.StringIO()) as output:
                self.assertEqual(cli.main(['verify', *options]), 0)
            self.assertEqual(json.loads(output.getvalue()), report)
            # Same sparse data, different stock CPUAPP bytes.
            cpuapp.write_bytes(cpuapp.read_bytes().lower())
            with self.assertRaisesRegex(ValueError, 'CPUAPP must match'):
                build.verify(folder)

    def test_patch_protects_stock_directory(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = cli.main(['patch', '--output-dir', str(T.STOCK_DIRECTORY)])
        self.assertEqual(code, 1)
        self.assertIn('outside original firmware', err.getvalue())

    def test_inspect_command_is_offline_and_succeeds(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(['inspect'])
        self.assertEqual(code, 0)
        self.assertIn(T.SUPPORT_STATUS, out.getvalue())

    def test_help_states_validation_scope(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(['help']), 0)
        self.assertIn('Windows installers available', out.getvalue())
        self.assertIn('except end-to-end latency testing', out.getvalue())


class OrcusRelocationTests(unittest.TestCase):
    def test_study_is_structural_and_explicitly_unverified(self):
        report = relocate.analyze()
        self.assertIn('no semantic verification', report['scope'])
        self.assertEqual(report['target_version'], T.VERSION)
        self.assertEqual(set(report['block_similarity']), set(T.IMAGES))
        for role, info in report['roles'].items():
            with self.subTest(role=role):
                status = info['status']
                self.assertLessEqual(status.get('unique', 0) + status.get('ambiguous', 0)
                                     + status.get('missing', 0)
                                     + status.get('outside_reference_image', 0),
                                     info['constants'])
        self.assertIn('still_present_in_orcus', report['ram_words'])
        self.assertGreater(report['preimages']['long_literals'], 0)

    def test_no_patch_builder_is_exposed(self):
        self.assertFalse(hasattr(relocate, 'build'))
        self.assertFalse(hasattr(inspect, 'build'))


if __name__ == '__main__':
    unittest.main()
