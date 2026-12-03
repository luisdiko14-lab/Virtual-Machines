"""Periodically push the atomic game archive to the nes-cloud-data branch."""

from __future__ import annotations

import argparse
import hashlib
import logging
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ARCHIVE = Path(os.environ.get("NES_ARCHIVE", ROOT / "games.stored.zip"))
BRANCH = os.environ.get("NES_DATA_BRANCH", "nes-cloud-data")
REPOSITORY = os.environ.get("GITHUB_REPOSITORY", "")
INTERVAL = max(10, int(os.environ.get("NES_SYNC_INTERVAL", "30")))
CHUNK_BYTES = 80 * 1024 * 1024
LOGGER = logging.getLogger("nes_cloud.persistence")


def _run(*command: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(command, cwd=cwd, check=True, text=True, capture_output=True, timeout=180)


def digest(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def archive_digest() -> str:
    hasher = hashlib.sha256()
    for path in (ARCHIVE, ARCHIVE.with_suffix(ARCHIVE.suffix + ".bak")):
        if path.is_file():
            hasher.update(path.name.encode("utf-8"))
            hasher.update(bytes.fromhex(digest(path)))
    return hasher.hexdigest()


def write_chunks(source: Path, prefix: str, destination: Path) -> None:
    for old_part in destination.glob(f"{prefix}.part-*"):
        old_part.unlink()
    if not source.is_file():
        return
    with source.open("rb") as archive:
        index = 0
        while chunk := archive.read(CHUNK_BYTES):
            (destination / f"{prefix}.part-{index:03d}").write_bytes(chunk)
            index += 1


class ArchivePusher:
    def __init__(self, repository: str | None = None, remote_url: str | None = None, setup_git_auth: bool = True):
        repository = repository or REPOSITORY
        if not repository or "/" not in repository:
            raise RuntimeError("GITHUB_REPOSITORY must identify the repository for durable archive sync.")
        self.temp = Path(tempfile.mkdtemp(prefix="nes-cloud-git-"))
        self.repo = self.temp / "data-repo"
        self.last_digest = ""
        self._init_repo(remote_url or f"https://github.com/{repository}.git", setup_git_auth)

    def _init_repo(self, remote_url: str, setup_git_auth: bool) -> None:
        self.repo.mkdir()
        _run("git", "init", "-q", str(self.repo))
        _run("git", "-C", str(self.repo), "remote", "add", "origin", remote_url)
        _run("git", "-C", str(self.repo), "config", "user.name", "github-actions[bot]")
        _run("git", "-C", str(self.repo), "config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com")
        if setup_git_auth:
            _run("gh", "auth", "setup-git")
        fetched = subprocess.run(
            ["git", "-C", str(self.repo), "fetch", "--depth=1", "origin", BRANCH],
            text=True, capture_output=True, timeout=180,
        )
        if fetched.returncode == 0:
            _run("git", "-C", str(self.repo), "checkout", "-q", "-B", BRANCH, "FETCH_HEAD")
        else:
            if "couldn't find remote ref" not in fetched.stderr.lower() and "could not find remote ref" not in fetched.stderr.lower():
                raise RuntimeError("Could not fetch the persistent data branch: " + fetched.stderr[-1000:])
            _run("git", "-C", str(self.repo), "checkout", "--orphan", BRANCH)

    def push_if_changed(self) -> bool:
        if not ARCHIVE.is_file():
            raise RuntimeError(f"Persistent archive is missing: {ARCHIVE}")
        current = archive_digest()
        if current == self.last_digest:
            return False
        for old_file in self.repo.glob("games.stored.zip*"):
            if old_file.is_file():
                old_file.unlink()
        write_chunks(ARCHIVE, "games.stored.zip", self.repo)
        write_chunks(ARCHIVE.with_suffix(ARCHIVE.suffix + ".bak"), "games.stored.zip.bak", self.repo)
        _run("git", "-C", str(self.repo), "add", "--all")
        changed = subprocess.run(
            ["git", "-C", str(self.repo), "diff", "--cached", "--quiet"],
            capture_output=True, timeout=30,
        )
        if changed.returncode == 0:
            self.last_digest = current
            return False
        if changed.returncode != 1:
            raise RuntimeError("Could not inspect persistent archive changes.")
        has_head = subprocess.run(
            ["git", "-C", str(self.repo), "rev-parse", "--verify", "HEAD"],
            capture_output=True, timeout=30,
        ).returncode == 0
        commit_args = ["git", "-C", str(self.repo), "commit"]
        commit_args.extend(["--amend", "--no-edit"] if has_head else ["-m", "Persist NES Cloud game data"])
        _run(*commit_args)
        pushed = subprocess.run(
            ["git", "-C", str(self.repo), "push", "--force", "origin", f"HEAD:refs/heads/{BRANCH}"],
            text=True, capture_output=True, timeout=180,
        )
        if pushed.returncode:
            raise RuntimeError("GitHub rejected the archive update: " + pushed.stderr[-1000:])
        self.last_digest = current
        LOGGER.info("Persistent game archive synchronized sha256=%s", current[:12])
        return True

    def close(self) -> None:
        shutil.rmtree(self.temp, ignore_errors=True)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if not os.environ.get("GH_TOKEN"):
        raise SystemExit("GH_TOKEN is required to persist the archive to GitHub.")
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true", help="Synchronize one archive revision and exit")
    args = parser.parse_args()
    pusher = ArchivePusher()
    try:
        if args.once:
            pusher.push_if_changed()
            return
        while True:
            try:
                pusher.push_if_changed()
            except Exception:
                LOGGER.exception("Archive synchronization failed; local atomic archive remains available and will retry.")
            time.sleep(INTERVAL)
    except KeyboardInterrupt:
        LOGGER.info("Final archive synchronization before shutdown.")
        pusher.push_if_changed()
    finally:
        pusher.close()


if __name__ == "__main__":
    main()