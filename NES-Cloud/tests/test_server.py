import tempfile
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
        self.assertTrue(self.client.get("/api/hardware").json["allocation"]["tier"] == "premium")

    def test_download_url_submission_requires_a_url(self):
        response = self.client.post("/api/downloads", json={"url": ""})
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


if __name__ == "__main__":
    unittest.main()