"""Atomic, per-guest game archive with corruption recovery."""

from __future__ import annotations

import fcntl
import io
import json
import os
import re
import shutil
import tempfile
import threading
import uuid
import zipfile
from pathlib import Path
from typing import Callable

USER_ID = re.compile(r"^[a-f0-9]{32}$")
ROM_ID = re.compile(r"^[a-f0-9]{32}$")


class ArchiveError(RuntimeError):
    pass


class SaveManager:
    def __init__(self, archive_path: Path, max_user_bytes: int = 128 * 1024 * 1024, max_archive_bytes: int = 256 * 1024 * 1024):
        self.archive_path = Path(archive_path)
        self.backup_path = self.archive_path.with_suffix(self.archive_path.suffix + ".bak")
        self.lock_path = self.archive_path.with_suffix(self.archive_path.suffix + ".lock")
        self.max_user_bytes = max_user_bytes
        self.max_archive_bytes = max_archive_bytes
        self._thread_lock = threading.RLock()
        self._verified_archive_stats: dict[Path, tuple[int, int, int]] = {}
        self.archive_path.parent.mkdir(parents=True, exist_ok=True)
        empty_archive = False
        with self._locked():
            if not self.archive_path.exists():
                self._create_empty(self.archive_path)
            self._recover_if_needed()
            with zipfile.ZipFile(self.archive_path, "r") as archive:
                empty_archive = not archive.infolist()
        if empty_archive:
            self._mutate({"meta/archive.json": b'{"format":1,"application":"NES Cloud"}'})

    class _FileLock:
        def __init__(self, owner: "SaveManager"):
            self.owner = owner
            self.fd = None
        def __enter__(self):
            self.owner._thread_lock.acquire()
            self.fd = self.owner.lock_path.open("a+b")
            fcntl.flock(self.fd.fileno(), fcntl.LOCK_EX)
            return self
        def __exit__(self, *_exc):
            fcntl.flock(self.fd.fileno(), fcntl.LOCK_UN)
            self.fd.close()
            self.owner._thread_lock.release()

    def _locked(self):
        return self._FileLock(self)

    @staticmethod
    def _create_empty(path: Path) -> None:
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("meta/archive.json", b'{"format":1,"application":"NES Cloud"}')

    def _valid_zip(self, path: Path) -> bool:
        try:
            stat = path.stat()
            signature = (stat.st_ino, stat.st_size, stat.st_mtime_ns)
            if self._verified_archive_stats.get(path) == signature:
                return True
            with zipfile.ZipFile(path, "r") as archive:
                if archive.testzip() is not None:
                    return False
            stat = path.stat()
            self._verified_archive_stats[path] = (stat.st_ino, stat.st_size, stat.st_mtime_ns)
            return True
        except (OSError, zipfile.BadZipFile):
            return False

    def _recover_if_needed(self) -> None:
        if self._valid_zip(self.archive_path):
            return
        if self.backup_path.exists() and self._valid_zip(self.backup_path):
            fd, temporary_name = tempfile.mkstemp(prefix=".games-recovery-", dir=self.archive_path.parent)
            os.close(fd)
            temporary = Path(temporary_name)
            try:
                shutil.copyfile(self.backup_path, temporary)
                with temporary.open("rb") as recovered:
                    os.fsync(recovered.fileno())
                os.replace(temporary, self.archive_path)
                stat = self.archive_path.stat()
                self._verified_archive_stats[self.archive_path] = (stat.st_ino, stat.st_size, stat.st_mtime_ns)
            finally:
                temporary.unlink(missing_ok=True)
            return
        raise ArchiveError("Game archive and recovery backup are both unreadable.")

    @staticmethod
    def _user_prefix(user_id: str) -> str:
        if not USER_ID.fullmatch(user_id):
            raise ValueError("Invalid guest identity")
        return f"users/{user_id}/"

    def _mutate(self, changes: dict[str, bytes | None], user_id: str | None = None) -> None:
        with self._locked():
            self._recover_if_needed()
            changed_names = set(changes)
            fd, temp_name = tempfile.mkstemp(prefix=".games-", suffix=".zip", dir=self.archive_path.parent)
            os.close(fd)
            temp_path = Path(temp_name)
            try:
                with zipfile.ZipFile(self.archive_path, "r") as original, zipfile.ZipFile(
                    temp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
                ) as updated:
                    entries = original.infolist()
                    archive_size = sum(info.file_size for info in entries)
                    removed_size = sum(info.file_size for info in entries if info.filename in changed_names)
                    added_size = sum(len(value) for value in changes.values() if value is not None)
                    if archive_size - removed_size + added_size > self.max_archive_bytes:
                        raise ArchiveError("The shared game archive has reached its storage limit.")
                    if user_id is not None:
                        user_prefix = self._user_prefix(user_id)
                        current_user_size = sum(info.file_size for info in entries if info.filename.startswith(user_prefix))
                        removed_user_size = sum(info.file_size for info in entries if info.filename in changed_names and info.filename.startswith(user_prefix))
                        added_user_size = sum(len(value) for name, value in changes.items() if value is not None and name.startswith(user_prefix))
                        if current_user_size - removed_user_size + added_user_size > self.max_user_bytes:
                            raise ValueError("This guest library has reached its storage limit.")
                    for info in original.infolist():
                        if info.filename in changed_names:
                            continue
                        with original.open(info, "r") as source, updated.open(info, "w") as target:
                            shutil.copyfileobj(source, target, length=1024 * 1024)
                    for name, value in changes.items():
                        if value is not None:
                            updated.writestr(name, value)
                with zipfile.ZipFile(self.archive_path, "r") as previous:
                    has_previous_data = bool(previous.infolist())
                if has_previous_data:
                    backup_temp = self.backup_path.with_name(self.backup_path.name + ".tmp")
                    shutil.copy2(self.archive_path, backup_temp)
                    os.replace(backup_temp, self.backup_path)
                    stat = self.backup_path.stat()
                    self._verified_archive_stats[self.backup_path] = (stat.st_ino, stat.st_size, stat.st_mtime_ns)
                else:
                    self.backup_path.unlink(missing_ok=True)
                with temp_path.open("rb") as completed:
                    os.fsync(completed.fileno())
                os.replace(temp_path, self.archive_path)
                stat = self.archive_path.stat()
                self._verified_archive_stats[self.archive_path] = (stat.st_ino, stat.st_size, stat.st_mtime_ns)
                dir_fd = os.open(self.archive_path.parent, os.O_DIRECTORY)
                try:
                    os.fsync(dir_fd)
                finally:
                    os.close(dir_fd)
            finally:
                temp_path.unlink(missing_ok=True)

    def _read(self, member: str) -> bytes | None:
        with self._locked():
            self._recover_if_needed()
            try:
                with zipfile.ZipFile(self.archive_path, "r") as archive:
                    return archive.read(member) if member in archive.namelist() else None
            except (OSError, zipfile.BadZipFile, KeyError) as exc:
                raise ArchiveError("Could not read the game archive.") from exc

    def list_roms(self, user_id: str) -> list[dict[str, object]]:
        prefix = self._user_prefix(user_id) + "roms/"
        with self._locked():
            self._recover_if_needed()
            with zipfile.ZipFile(self.archive_path, "r") as archive:
                result = []
                for info in archive.infolist():
                    if not info.filename.startswith(prefix) or not info.filename.endswith(".json"):
                        continue
                    try:
                        item = json.loads(archive.read(info).decode("utf-8"))
                    except (ValueError, UnicodeDecodeError, KeyError):
                        continue
                    if isinstance(item, dict):
                        result.append(item)
                return sorted(result, key=lambda item: item.get("createdAt", ""), reverse=True)

    def save_rom(self, user_id: str, rom_id: str, data: bytes, metadata: dict[str, object]) -> None:
        prefix = self._user_prefix(user_id)
        if not ROM_ID.fullmatch(rom_id):
            raise ValueError("Invalid game id")
        record = dict(metadata, id=rom_id, bytes=len(data))
        self._mutate({
            f"{prefix}roms/{rom_id}.nes": data,
            f"{prefix}roms/{rom_id}.json": json.dumps(record, separators=(",", ":")).encode(),
        }, user_id)

    def save_rom_batch(self, user_id: str, roms: list[tuple[str, bytes, dict[str, object]]]) -> list[dict[str, object]]:
        """Persist a validated batch in one atomic archive mutation."""
        prefix = self._user_prefix(user_id)
        changes: dict[str, bytes] = {}
        records: list[dict[str, object]] = []
        for filename, data, metadata in roms:
            rom_id = uuid.uuid4().hex
            record = dict(metadata, id=rom_id, filename=filename, title=filename[:-4] or "Untitled NES game", bytes=len(data))
            changes[f"{prefix}roms/{rom_id}.nes"] = data
            changes[f"{prefix}roms/{rom_id}.json"] = json.dumps(record, separators=(",", ":")).encode()
            records.append(record)
        if changes:
            self._mutate(changes, user_id)
        return records

    def get_rom(self, user_id: str, rom_id: str) -> bytes | None:
        if not ROM_ID.fullmatch(rom_id):
            return None
        return self._read(f"{self._user_prefix(user_id)}roms/{rom_id}.nes")

    def delete_rom(self, user_id: str, rom_id: str) -> None:
        if not ROM_ID.fullmatch(rom_id):
            raise ValueError("Invalid game id")
        prefix = self._user_prefix(user_id)
        self._mutate({
            f"{prefix}roms/{rom_id}.nes": None,
            f"{prefix}roms/{rom_id}.json": None,
            f"{prefix}saves/{rom_id}.json": None,
        }, user_id)

    def get_save(self, user_id: str, rom_id: str) -> dict[str, object] | None:
        if not ROM_ID.fullmatch(rom_id):
            return None
        raw = self._read(f"{self._user_prefix(user_id)}saves/{rom_id}.json")
        if raw is None:
            return None
        try:
            data = json.loads(raw)
            return data if isinstance(data, dict) else None
        except (ValueError, UnicodeDecodeError):
            return None

    def put_save(self, user_id: str, rom_id: str, save: dict[str, object], max_bytes: int) -> None:
        if not ROM_ID.fullmatch(rom_id):
            raise ValueError("Invalid game id")
        raw = json.dumps(save, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
        if len(raw) > max_bytes:
            raise ValueError("Save data exceeds the allowed size.")
        self._mutate({f"{self._user_prefix(user_id)}saves/{rom_id}.json": raw}, user_id)

    def get_preferences(self, user_id: str) -> dict[str, object]:
        raw = self._read(f"{self._user_prefix(user_id)}preferences.json")
        if raw is None:
            return {"volume": 0.35, "pixelScale": "fit", "autoSave": True}
        try:
            data = json.loads(raw)
            return data if isinstance(data, dict) else {}
        except (ValueError, UnicodeDecodeError):
            return {}

    def put_preferences(self, user_id: str, preferences: dict[str, object]) -> None:
        raw = json.dumps(preferences, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
        if len(raw) > 16 * 1024:
            raise ValueError("Preferences exceed the allowed size.")
        self._mutate({f"{self._user_prefix(user_id)}preferences.json": raw}, user_id)

    def export_saves(self, user_id: str) -> bytes:
        prefix = self._user_prefix(user_id)
        output = io.BytesIO()
        with self._locked(), zipfile.ZipFile(self.archive_path, "r") as source, zipfile.ZipFile(
            output, "w", compression=zipfile.ZIP_DEFLATED
        ) as backup:
            for info in source.infolist():
                relative = info.filename.removeprefix(prefix)
                if relative.startswith("saves/") or relative == "preferences.json":
                    backup.writestr(relative, source.read(info))
        return output.getvalue()