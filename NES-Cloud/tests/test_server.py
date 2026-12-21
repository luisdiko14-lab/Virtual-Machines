import io
import tempfile
import zipfile
import time
import unittest
from pathlib import Path

from config import Settings
from server import create_app


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.settings = Settings(
            root=Path(__file__).resolve().parents[1],
            archive_path=Path(self.temp.name) / "games.stored.zip",
            session_secret="test-session-secret-with-sufficient-length",
            premium_password="test-only-premium-value",
            cookie_secure=False,
        )
        self.app = create_app(self.settings, {"TESTING": True})
        self.app.extensions["nes_resources"] = {
            "cpuCoresAvailable": 4,
            "memoryAvailableBytes": 16 * 1024**3,
            "memoryAvailableGiB": 16.0,
            "gpuDeviceAvailable": False,
            "gpuStatus": "No server GPU device detected",
        }
        self.client = self.app.test_client()

    def tearDown(self):
        self.app.extensions["nes_executor"].shutdown(wait=True)
        self.temp.cleanup()

    def test_dashboard_and_health_routes(self):
        page = self.client.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"NES CLOUD", page.data)
        self.assertEqual(self.client.get("/api/health").status_code, 200)

    def test_premium_secret_is_checked_server_side(self):
        failed = self.client.post("/api/premium/verify", json={"password": "wrong"})
        self.assertEqual(failed.status_code, 401)
        passed = self.client.post("/api/premium/verify", json={"password": "test-only-premium-value"})
        self.assertEqual(passed.status_code, 200)
        hardware = self.client.get("/api/hardware").json
        self.assertEqual(hardware["allocation"]["tier"], "premium")
        self.assertEqual(hardware["premiumAllocation"]["requestedRamGiB"], 12)
        self.assertEqual(hardware["premiumAllocation"]["requestedCores"], 3)

    def test_download_url_submission_requires_a_url(self):
        response = self.client.post("/api/downloads", json={"url": ""})
        self.assertEqual(response.status_code, 400)

    def test_zip_import_adds_validated_rom_to_guest_library(self):
        image = bytearray(16 + 16 * 1024 + 8 * 1024)
        image[:16] = b"NES\x1a" + bytes((1, 1, 0, 0)) + bytes(8)
        image[16:19] = bytes((0x4C, 0x00, 0x80))
        image[16 + 0x3FFA:16 + 0x4000] = bytes((0, 128, 0, 128, 0, 128))
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as zipped:
            zipped.writestr("folder/homebrew.nes", bytes(image))
        response = self.client.post(
            "/api/import/zip",
            data={"file": (io.BytesIO(archive.getvalue()), "games.zip")},
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 201, response.json)
        self.assertEqual(response.json["count"], 1)
        games = self.client.get("/api/roms").json["games"]
        self.assertEqual(len(games), 1)
        self.assertEqual(games[0]["filename"], "homebrew.nes")

    def test_direct_nes_upload_adds_single_game(self):
        image = bytearray(16 + 16 * 1024 + 8 * 1024)
        image[:16] = b"NES\x1a" + bytes((1, 1, 0, 0)) + bytes(8)
        image[16:19] = bytes((0x4C, 0x00, 0x80))
        image[16 + 0x3FFA:16 + 0x4000] = bytes((0, 128, 0, 128, 0, 128))
        response = self.client.post(
            "/api/import/zip",
            data={"file": (io.BytesIO(bytes(image)), "one-game.nes")},
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 201, response.json)
        self.assertEqual(response.json["count"], 1)
        self.assertEqual(response.json["imported"][0]["filename"], "one-game.nes")

    def test_zip_import_rejects_non_zip_upload(self):
        response = self.client.post(
            "/api/import/zip",
            data={"file": (io.BytesIO(b"bad"), "games.rar")},
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 400)

    def test_rom_downloader_rejects_loopback_hosts(self):
        response = self.client.post("/api/downloads", json={"url": "http://127.0.0.1/private.nes"})
        self.assertEqual(response.status_code, 202)
        job_id = response.json["jobId"]
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            job = self.client.get(f"/api/downloads/{job_id}").json
            if job["status"] == "failed":
                self.assertIn("Private, local", job["error"])
                return
            time.sleep(0.01)
        self.fail("Loopback ROM URL did not fail promptly")

    def test_cross_origin_mutation_is_rejected(self):
        response = self.client.put("/api/preferences", json={"volume": 0.5}, headers={"Origin": "https://attacker.invalid"})
        self.assertEqual(response.status_code, 403)


    def test_save_state_round_trip_is_persisted_for_guest(self):
        image = bytearray(16 + 16 * 1024 + 8 * 1024)
        image[:16] = b"NES\x1a" + bytes((1, 1, 0, 0)) + bytes(8)
        response = self.client.post(
            "/api/import/zip",
            data={"file": (io.BytesIO(bytes(image)), "save-test.nes")},
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 201, response.json)
        rom_id = response.json["imported"][0]["id"]
        saved = self.client.put(
            f"/api/saves/{rom_id}",
            json={"state": {"frame": 123, "cpu": {"cycles": 99}}, "sram": "AQI=", "kind": "manual"},
        )
        self.assertEqual(saved.status_code, 200, saved.json)
        loaded = self.client.get(f"/api/saves/{rom_id}")
        self.assertEqual(loaded.status_code, 200)
        self.assertEqual(loaded.json["save"]["state"]["frame"], 123)
        self.assertEqual(loaded.json["save"]["sram"], "AQI=")
        self.assertEqual(loaded.json["save"]["kind"], "manual")

if __name__ == "__main__":
    unittest.main()