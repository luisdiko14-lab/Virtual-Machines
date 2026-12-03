import io
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import zipfile

import persist_archive
from emulator.save_manager import SaveManager
from persist_archive import ArchivePusher, write_chunks


class PersistenceChunkTests(unittest.TestCase):
    def test_chunks_reassemble_in_order_and_remove_stale_parts(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.zip"
            source.write_bytes(b"0123456789abcdefghij")
            (root / "games.stored.zip.part-099").write_bytes(b"stale")
            with patch("persist_archive.CHUNK_BYTES", 8):
                write_chunks(source, "games.stored.zip", root)
            chunks = sorted(root.glob("games.stored.zip.part-*"))
            self.assertEqual([item.name for item in chunks], [
                "games.stored.zip.part-000", "games.stored.zip.part-001", "games.stored.zip.part-002",
            ])
            self.assertEqual(b"".join(item.read_bytes() for item in chunks), source.read_bytes())

    def test_archive_pusher_updates_bare_remote_with_backup_chunks(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "games.stored.zip"
            manager = SaveManager(archive)
            bare = root / "data.git"
            subprocess.run(["git", "init", "--bare", "--quiet", str(bare)], check=True)
            with patch.object(persist_archive, "ARCHIVE", archive), patch.object(persist_archive, "CHUNK_BYTES", 64):
                initializer = ArchivePusher(repository="local/test", remote_url=str(bare), setup_git_auth=False)
                try:
                    self.assertTrue(initializer.push_if_changed())
                finally:
                    initializer.close()

                manager.save_rom("a" * 32, "b" * 32, b"homebrew rom bytes", {
                    "title": "Homebrew", "filename": "homebrew.nes", "createdAt": "2026-01-01T00:00:00Z", "mapper": 0,
                })
                pusher = ArchivePusher(repository="local/test", remote_url=str(bare), setup_git_auth=False)
                try:
                    user = "a" * 32
                    rom_id = "b" * 32
                    self.assertTrue(pusher.push_if_changed())
                    branch = "refs/heads/nes-cloud-data"
                    def read_chunks(prefix):
                        names = subprocess.check_output([
                            "git", "--git-dir", str(bare), "ls-tree", "-r", "--name-only", branch,
                        ], text=True).splitlines()
                        parts = sorted(name for name in names if name.startswith(prefix + ".part-"))
                        return b"".join(subprocess.check_output([
                            "git", "--git-dir", str(bare), "show", f"{branch}:{part}",
                        ]) for part in parts)
                    current = read_chunks("games.stored.zip")
                    recovery = read_chunks("games.stored.zip.bak")
                    with zipfile.ZipFile(io.BytesIO(current)) as saved_archive:
                        self.assertIn(f"users/{user}/roms/{rom_id}.nes", saved_archive.namelist())
                    with zipfile.ZipFile(io.BytesIO(recovery)) as old_archive:
                        self.assertIn("meta/archive.json", old_archive.namelist())
                    commit_count = subprocess.check_output([
                        "git", "--git-dir", str(bare), "rev-list", "--count", branch,
                    ], text=True).strip()
                    self.assertEqual(commit_count, "1")
                finally:
                    pusher.close()


if __name__ == "__main__":
    unittest.main()