"""Environment-backed configuration for NES Cloud."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path


ROOT = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Settings:
    root: Path = ROOT
    archive_path: Path = Path(os.environ.get("NES_ARCHIVE", ROOT / "games.stored.zip"))
    host: str = os.environ.get("NES_HOST", "127.0.0.1")
    port: int = int(os.environ.get("PORT", os.environ.get("NES_PORT", "8765")))
    session_secret: str = os.environ.get("NES_SESSION_SECRET", "")
    premium_password: str = os.environ.get("NES_PREMIUM_PASSWORD", "")
    max_rom_bytes: int = int(os.environ.get("NES_MAX_ROM_BYTES", str(32 * 1024 * 1024)))
    max_user_bytes: int = int(os.environ.get("NES_MAX_USER_BYTES", str(128 * 1024 * 1024)))
    max_archive_bytes: int = int(os.environ.get("NES_MAX_ARCHIVE_BYTES", str(256 * 1024 * 1024)))
    max_save_bytes: int = int(os.environ.get("NES_MAX_SAVE_BYTES", str(16 * 1024 * 1024)))
    cookie_secure: bool = os.environ.get("NES_COOKIE_SECURE", "0") == "1"
    public_session_minutes: int = int(os.environ.get("NES_SESSION_MINUTES", "360"))

    def flask_secret(self) -> str:
        if self.session_secret:
            return self.session_secret
        if os.environ.get("NES_ENV") == "production":
            raise RuntimeError("NES_SESSION_SECRET must be configured for production sessions.")
        return secrets.token_urlsafe(48)