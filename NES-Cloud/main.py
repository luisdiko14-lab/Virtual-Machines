"""Start the NES Cloud web application."""

from __future__ import annotations

import logging
import os
from pathlib import Path

from waitress import serve

from config import Settings
from emulator.nes_engine import engine_status
from server import create_app


def main() -> None:
    logging.basicConfig(
        level=os.environ.get("NES_LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    settings = Settings()
    engine = engine_status(settings.root / "static")
    if not engine["ready"]:
        raise SystemExit("JSNES bundle is missing; run `npm ci && npm run build` in NES-Cloud first.")
    app = create_app(settings)
    logging.getLogger("nes_cloud").info(
        "Starting %s %s on %s:%s archive=%s",
        engine["name"], engine["version"], settings.host, settings.port, settings.archive_path,
    )
    serve(app, host=settings.host, port=settings.port, threads=8, channel_timeout=60, max_request_body_size=20 * 1024 * 1024)


if __name__ == "__main__":
    main()