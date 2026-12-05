"""Public package boundaries and documentation links."""
import contextlib
import io
from pathlib import Path
import re
import unittest
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[1]


class PublicReleaseTests(unittest.TestCase):
    def test_public_sources_do_not_ship_private_material(self):
        for name in ("references", "analysis", "AGENTS.md"):
            self.assertFalse((ROOT / name).exists(), name)
        # Every shipped stock HEX must be explicitly registered here; ORCUS
        # images are the three official 0.0.1.9 baselines.
        expected_hex = {
            "LAMZU_Thorn_Dongle_capuapp_code_V2_v0.0.1.16_20260730.hex",
            "LAMZU_Thorn_Dongle_capurad_code_V2_v0.0.1.16_20260730.hex",
            "LAMZU_Thorn_V2_8K_Mouse_radcode_54H20_v00.00.01.16_20260731.hex",
            "MAYA_X_V2/LAMZU_DM141_Maya_X_V2_8K_Dongle_54LM20_App_v0.0.3.0_20261009.hex",
            "MAYA_X_V2/LAMZU_DM141_Maya_X_V2_8K_Mouse_54LM20_App_v0.0.3.0_20261009.hex",
            "ORCUS/mouse/DM198_8K_Mouse_54H20_capurad_code_v0.0.1.9_20261018.hex",
            "ORCUS/receiver/DM198_8K_Dongle_54H20_capuapp_code_v0.0.1.9_20261018.hex",
            "ORCUS/receiver/DM198_8K_Dongle_54H20_capurad_code_v0.0.1.9_20261018.hex",
        }
        shipped_hex = {p.relative_to(ROOT / "firmware").as_posix()
                       for p in (ROOT / "firmware").rglob("*.hex")}
        self.assertEqual(shipped_hex, expected_hex)
        self.assertEqual(len(list((ROOT / "flasher").glob("*.exe"))), 3)
        self.assertFalse((ROOT / "flasher" / "old").exists())

    def test_only_standalone_flasher_is_shipped(self):
        for path in ("superlamzu/device_flash.py", "superlamzu/receiver_flash.py",
                     "superlamzu/flash_protocol.py", "MAYA_X_V2/flash_protocol.py",
                     "tools/Restore-App.ps1"):
            self.assertFalse((ROOT / path).exists(), path)

    def test_configuration_is_cli_only(self):
        for path in ("superlamzu/panel.py", "superlamzu/panel_web",
                     "Start-SuperLamzu.ps1", "SuperLamzu.cmd"):
            self.assertFalse((ROOT / path).exists(), path)
        from superlamzu.__main__ import main
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            self.assertEqual(main([]), 0)
            self.assertIn("cfg", output.getvalue())
            self.assertEqual(main(["panel"]), 2)

    def test_flasher_does_not_embed_local_user_paths(self):
        for path in (ROOT / "flasher").glob("*.exe"):
            data = path.read_bytes()
            for encoding in ("ascii", "utf-16-le"):
                text = data.decode(encoding, errors="ignore")
                self.assertIsNone(re.search(r"(?i)[a-z]:[\\/]+Users[\\/]", text), path.name)

    def test_public_document_links_resolve(self):
        documents = [*sorted(ROOT.glob("README*.md")), ROOT / "NOTICE.md",
                     *sorted((ROOT / "docs").glob("*.md"))]
        for document in documents:
            text = document.read_text(encoding="utf-8")
            self.assertNotRegex(text, r"(?i)[a-z]:[\\/]+Users[\\/]")
            for destination in re.findall(r"\]\(([^)]+)\)", text):
                parsed = urlsplit(destination)
                if parsed.scheme or parsed.netloc:
                    continue
                target = (document.parent / unquote(parsed.path)).resolve()
                self.assertTrue(target.is_relative_to(ROOT), destination)
                self.assertTrue(target.exists(), f"{document.name}: {destination}")


if __name__ == "__main__":
    unittest.main()
