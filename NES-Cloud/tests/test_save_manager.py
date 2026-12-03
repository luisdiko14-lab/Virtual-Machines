import tempfile
import unittest
import uuid
import zipfile
from pathlib import Path

from emulator.save_manager import SaveManager


class SaveManagerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.archive = Path(self.temp.name) / "games.stored.zip"
        self.manager = SaveManager(self.archive)
        self.user_a = uuid.uuid4().hex
        self.user_b = uuid.uuid4().hex
        self.rom_id = uuid.uuid4().hex

    def tearDown(self):
        self.temp.cleanup()

    def test_roms_saves_and_preferences_are_guest_isolated(self):
        self.manager.save_rom(self.user_a, self.rom_id, b"rom bytes", {
            "title": "Homebrew", "filename": "homebrew.nes", "createdAt": "2026-01-01T00:00:00Z", "mapper": 0,
        })
        self.assertEqual(self.manager.get_rom(self.user_a, self.rom_id), b"rom bytes")
        self.assertIsNone(self.manager.get_rom(self.user_b, self.rom_id))
        self.manager.put_save(self.user_a, self.rom_id, {"state": {"frame": 12}, "sram": "AQI="}, 4096)
        self.assertEqual(self.manager.get_save(self.user_a, self.rom_id)["state"]["frame"], 12)
        self.assertIsNone(self.manager.get_save(self.user_b, self.rom_id))
        self.manager.put_preferences(self.user_a, {"volume": 0.5})
        self.assertEqual(self.manager.get_preferences(self.user_a), {"volume": 0.5})
        self.assertEqual(self.manager.list_roms(self.user_b), [])

    def test_archive_atomic_backup_recovers_corruption(self):
        self.manager.save_rom(self.user_a, self.rom_id, b"rom bytes", {
            "title": "Homebrew", "filename": "homebrew.nes", "createdAt": "2026-01-01T00:00:00Z", "mapper": 0,
        })
        self.manager.put_preferences(self.user_a, {"volume": 0.6})
        backup = self.archive.with_suffix(".zip.bak")
        self.assertTrue(zipfile.is_zipfile(backup))
        self.archive.write_bytes(b"corrupt")
        recovered = SaveManager(self.archive)
        self.assertEqual(recovered.get_rom(self.user_a, self.rom_id), b"rom bytes")

    def test_export_contains_saves_without_rom_payload(self):
        self.manager.save_rom(self.user_a, self.rom_id, b"rom bytes", {
            "title": "Homebrew", "filename": "homebrew.nes", "createdAt": "2026-01-01T00:00:00Z", "mapper": 0,
        })
        self.manager.put_save(self.user_a, self.rom_id, {"state": {"frame": 9}}, 4096)
        import io
        with zipfile.ZipFile(io.BytesIO(self.manager.export_saves(self.user_a))) as backup:
            self.assertIn(f"saves/{self.rom_id}.json", backup.namelist())
            self.assertNotIn(f"roms/{self.rom_id}.nes", backup.namelist())

    def test_guest_storage_quota_is_enforced_atomically(self):
        limited = SaveManager(self.archive, max_user_bytes=80, max_archive_bytes=4096)
        with self.assertRaises(ValueError):
            limited.save_rom(self.user_a, self.rom_id, b"x" * 80, {
                "title": "Homebrew", "filename": "homebrew.nes", "createdAt": "2026-01-01T00:00:00Z", "mapper": 0,
            })
        self.assertEqual(limited.list_roms(self.user_a), [])


if __name__ == "__main__":
    unittest.main()