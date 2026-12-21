"""HTTP API and dashboard routes for NES Cloud."""

from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import secrets
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from urllib.parse import unquote, urlsplit

from flask import Flask, Response, abort, jsonify, make_response, render_template, request, send_file, session
from werkzeug.middleware.proxy_fix import ProxyFix

from components import dashboard_stats, render_navigation
from config import Settings
from emulator.controller import controller_config
from emulator.nes_engine import detect_runtime_resources, engine_status, resource_tier
from emulator.rom_loader import RomDownloadError, extract_roms_from_zip, fetch_rom, safe_filename, validate_ines
from emulator.save_manager import ArchiveError, SaveManager

LOGGER = logging.getLogger("nes_cloud")
ROM_ID_CHARS = set("0123456789abcdef")


class RateLimiter:
    def __init__(self):
        self._lock = threading.Lock()
        self._hits: dict[tuple[str, str], list[float]] = {}

    def allow(self, key: str, action: str, limit: int, window: int) -> bool:
        now = time.monotonic()
        bucket_key = (key, action)
        with self._lock:
            hits = [stamp for stamp in self._hits.get(bucket_key, []) if now - stamp < window]
            if len(hits) >= limit:
                self._hits[bucket_key] = hits
                return False
            hits.append(now)
            self._hits[bucket_key] = hits
            if len(self._hits) > 5000:
                self._hits = {item: stamps for item, stamps in self._hits.items() if stamps and now - stamps[-1] < window}
            return True


def _session_user() -> str:
    user_id = session.get("user_id")
    if not isinstance(user_id, str) or len(user_id) != 32 or any(ch not in ROM_ID_CHARS for ch in user_id):
        user_id = uuid.uuid4().hex
        session["user_id"] = user_id
    session.permanent = True
    return user_id


def _valid_rom_id(rom_id: str) -> bool:
    return len(rom_id) == 32 and all(ch in ROM_ID_CHARS for ch in rom_id)


def _client_address() -> str:
    return request.remote_addr or "unknown"


def create_app(settings: Settings | None = None, test_config: dict | None = None) -> Flask:
    settings = settings or Settings()
    app = Flask(
        __name__,
        template_folder=str(settings.root / "templates"),
        static_folder=str(settings.root / "static"),
        static_url_path="/static",
    )
    app.config.update(
        SECRET_KEY=settings.flask_secret(),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SECURE=settings.cookie_secure,
        SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=timedelta(minutes=settings.public_session_minutes),
        MAX_CONTENT_LENGTH=max(settings.max_save_bytes + 128 * 1024, 64 * 1024 * 1024),
    )
    if test_config:
        app.config.update(test_config)
    if os.environ.get("NES_TRUST_PROXY") == "1":
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    saves = SaveManager(settings.archive_path, settings.max_user_bytes, settings.max_archive_bytes)
    limiter = RateLimiter()
    jobs: dict[str, dict[str, object]] = {}
    jobs_lock = threading.RLock()
    executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="rom-download")
    app.extensions["nes_saves"] = saves
    app.extensions["nes_jobs"] = jobs
    app.extensions["nes_executor"] = executor
    app.extensions["nes_resources"] = detect_runtime_resources()

    premium_secret = settings.premium_password.encode("utf-8")
    premium_salt = hashlib.sha256((settings.session_secret or app.config["SECRET_KEY"]).encode("utf-8")).digest()[:16]
    premium_hash = hashlib.scrypt(premium_secret, salt=premium_salt, n=2**14, r=8, p=1) if premium_secret else b""

    @app.before_request
    def enforce_same_origin_and_session():
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            origin = request.headers.get("Origin")
            if origin:
                try:
                    origin_host = urlsplit(origin).netloc.lower()
                except ValueError:
                    origin_host = ""
                if origin_host != request.host.lower():
                    return jsonify(error="Cross-origin requests are not accepted."), 403
        if request.path.startswith("/api/"):
            _session_user()
        return None

    @app.after_request
    def secure_response(response: Response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; "
            "connect-src 'self'; media-src 'self' blob:; worker-src 'self' blob:; object-src 'none'; "
            "base-uri 'self'; frame-ancestors 'none'; form-action 'self'"
        )
        response.headers["Cache-Control"] = "no-store"
        return response

    def rate_limit(action: str, limit: int, window: int):
        if not limiter.allow(_client_address(), action, limit, window):
            return jsonify(error="Too many requests. Wait a little and try again."), 429
        return None

    def update_job(job_id: str, **fields) -> None:
        with jobs_lock:
            if job_id in jobs:
                jobs[job_id].update(fields)
                jobs[job_id]["updatedAt"] = time.monotonic()

    def run_download(job_id: str, owner: str, url: str) -> None:
        update_job(job_id, status="downloading", progressBytes=0, totalBytes=None)
        try:
            def progress(received: int, total: int | None) -> None:
                update_job(job_id, progressBytes=received, totalBytes=total)

            data, final_url = fetch_rom(url, settings.max_rom_bytes, progress)
            rom_info = validate_ines(data, settings.max_rom_bytes)
            url_name = unquote(Path(urlsplit(final_url).path).name)
            filename = safe_filename(url_name or "game.nes")
            rom_id = uuid.uuid4().hex
            now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            metadata = {
                "title": filename[:-4] or "Untitled NES game",
                "filename": filename,
                "createdAt": now,
                "sha256": hashlib.sha256(data).hexdigest(),
                **rom_info,
            }
            saves.save_rom(owner, rom_id, data, metadata)
            update_job(job_id, status="complete", progressBytes=len(data), totalBytes=len(data), game=metadata)
            with jobs_lock:
                jobs[job_id]["romId"] = rom_id
            LOGGER.info("ROM download complete id=%s size=%d mapper=%s", rom_id, len(data), rom_info["mapper"])
        except (RomDownloadError, ValueError, ArchiveError) as exc:
            update_job(job_id, status="failed", error=str(exc))
            LOGGER.warning("ROM download rejected job=%s reason=%s", job_id, exc)
        except Exception:
            LOGGER.exception("Unexpected ROM download failure job=%s", job_id)
            update_job(job_id, status="failed", error="The ROM download could not be completed.")

    @app.get("/")
    def index():
        user_id = _session_user()
        return render_template(
            "index.html",
            navigation=render_navigation("play"),
            dashboard_stats=dashboard_stats(),
            initial_games=saves.list_roms(user_id),
        )

    @app.get("/api/health")
    def health():
        engine = engine_status(settings.root / "static")
        return jsonify(ok=True, engine=engine, archive=os.path.exists(settings.archive_path))

    @app.get("/api/hardware")
    def hardware():
        resources = app.extensions["nes_resources"]
        tier = "premium" if session.get("premium") is True else "default"
        return jsonify(
            server=resources,
            allocation=resource_tier(tier, resources),
            defaultAllocation=resource_tier("default", resources),
            premiumAllocation=resource_tier("premium", resources),
            engine=engine_status(settings.root / "static"),
            premiumConfigured=bool(premium_hash),
            gpuNote="Browser rendering is detected separately on this device; runner GPU status does not imply client GPU acceleration.",
        )

    @app.get("/api/controller")
    def controller():
        return jsonify(controller_config())

    @app.get("/api/roms")
    def list_roms():
        return jsonify(games=saves.list_roms(_session_user()))

    @app.post("/api/downloads")
    def start_download():
        blocked = rate_limit("rom-download", 10, 3600)
        if blocked:
            return blocked
        payload = request.get_json(silent=True) or {}
        url = payload.get("url")
        if not isinstance(url, str) or not url.strip():
            return jsonify(error="Enter a direct ROM download URL."), 400
        if len(url) > 4096:
            return jsonify(error="The download URL is too long."), 400
        owner = _session_user()
        job_id = uuid.uuid4().hex
        with jobs_lock:
            now = time.monotonic()
            stale_jobs = [
                old_id for old_id, job in jobs.items()
                if job.get("status") not in {"queued", "downloading"} and now - float(job.get("updatedAt", now)) > 3600
            ]
            for old_id in stale_jobs:
                jobs.pop(old_id, None)
            active = sum(1 for job in jobs.values() if job.get("owner") == owner and job.get("status") in {"queued", "downloading"})
            if active >= 2:
                return jsonify(error="You already have two downloads in progress."), 429
            global_active = sum(1 for job in jobs.values() if job.get("status") in {"queued", "downloading"})
            if global_active >= 4:
                return jsonify(error="The shared download queue is full; try again shortly."), 429
            jobs[job_id] = {"owner": owner, "status": "queued", "progressBytes": 0, "totalBytes": None, "updatedAt": now}
        executor.submit(run_download, job_id, owner, url.strip())
        return jsonify(jobId=job_id, status="queued"), 202

    @app.get("/api/downloads/<job_id>")
    def download_status(job_id: str):
        with jobs_lock:
            job = jobs.get(job_id)
            if not job or job.get("owner") != _session_user():
                abort(404)
            result = {key: value for key, value in job.items() if key not in {"owner", "updatedAt"}}
        return jsonify(result)

    @app.post("/api/import/zip")
    def import_zip():
        blocked = rate_limit("zip-import", 10, 3600)
        if blocked:
            return blocked
        upload = request.files.get("file")
        if upload is None or not upload.filename:
            return jsonify(error="Choose a ZIP file containing .nes games."), 400
        extension = Path(upload.filename).suffix.lower()
        if extension not in {".zip", ".nes"}:
            return jsonify(error="Choose a .nes cartridge or a .zip archive."), 400
        try:
            if extension == ".zip":
                entries = extract_roms_from_zip(upload.stream.read(64 * 1024 * 1024 + 1), settings.max_rom_bytes)
            else:
                data = upload.stream.read(settings.max_rom_bytes + 1)
                rom_info = validate_ines(data, settings.max_rom_bytes)
                entries = [(safe_filename(Path(upload.filename).name), data, rom_info)]
            now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            batch = []
            for filename, data, rom_info in entries:
                metadata = {
                    "createdAt": now,
                    "sha256": hashlib.sha256(data).hexdigest(),
                    **rom_info,
                }
                batch.append((filename, data, metadata))
            imported = saves.save_rom_batch(_session_user(), batch)
            LOGGER.info("ZIP import complete games=%d guest=%s", len(imported), _session_user())
            return jsonify(ok=True, imported=imported, count=len(imported)), 201
        except RomDownloadError as exc:
            return jsonify(error=str(exc)), 400
        except ValueError as exc:
            return jsonify(error=str(exc)), 413

    @app.get("/api/roms/<rom_id>")
    def rom_bytes(rom_id: str):
        if not _valid_rom_id(rom_id):
            abort(404)
        data = saves.get_rom(_session_user(), rom_id)
        if data is None:
            abort(404)
        return send_file(io.BytesIO(data), mimetype="application/octet-stream", download_name="game.nes", max_age=0)

    @app.delete("/api/roms/<rom_id>")
    def delete_rom(rom_id: str):
        if not _valid_rom_id(rom_id):
            abort(404)
        if not any(item.get("id") == rom_id for item in saves.list_roms(_session_user())):
            abort(404)
        saves.delete_rom(_session_user(), rom_id)
        return jsonify(ok=True)

    @app.get("/api/saves/<rom_id>")
    def get_save(rom_id: str):
        if not _valid_rom_id(rom_id):
            abort(404)
        save = saves.get_save(_session_user(), rom_id)
        return jsonify(save=save)

    @app.put("/api/saves/<rom_id>")
    @app.post("/api/saves/<rom_id>")
    def put_save(rom_id: str):
        if not _valid_rom_id(rom_id):
            abort(404)
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict) or not isinstance(payload.get("state"), dict):
            return jsonify(error="A valid JSNES save state is required."), 400
        if not any(item.get("id") == rom_id for item in saves.list_roms(_session_user())):
            abort(404)
        saved = {
            "state": payload["state"],
            "sram": payload.get("sram", ""),
            "updatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "kind": "manual" if payload.get("kind") == "manual" else "auto",
        }
        if not isinstance(saved["sram"], str) or len(saved["sram"]) > 256 * 1024:
            return jsonify(error="Battery save data is invalid or too large."), 400
        try:
            saves.put_save(_session_user(), rom_id, saved, settings.max_save_bytes)
        except ValueError as exc:
            return jsonify(error=str(exc)), 413
        LOGGER.info("Game progress saved game=%s kind=%s", rom_id, saved["kind"])
        return jsonify(ok=True, updatedAt=saved["updatedAt"])

    @app.get("/api/saves/export")
    def export_saves():
        data = saves.export_saves(_session_user())
        return send_file(io.BytesIO(data), mimetype="application/zip", as_attachment=True, download_name="nes-cloud-saves.zip")

    @app.get("/api/preferences")
    def get_preferences():
        user_id = _session_user()
        prefs = saves.get_preferences(user_id)
        prefs["tier"] = "premium" if session.get("premium") is True else "default"
        return jsonify(preferences=prefs)

    @app.put("/api/preferences")
    def put_preferences():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify(error="Preferences must be a JSON object."), 400
        volume = payload.get("volume", 0.35)
        scale = payload.get("pixelScale", "fit")
        auto_save = payload.get("autoSave", True)
        if not isinstance(volume, (int, float)) or not 0 <= volume <= 1:
            return jsonify(error="Volume must be between 0 and 1."), 400
        if scale not in {"fit", "integer"} or not isinstance(auto_save, bool):
            return jsonify(error="Invalid display or auto-save preference."), 400
        prefs = {"volume": float(volume), "pixelScale": scale, "autoSave": auto_save}
        try:
            saves.put_preferences(_session_user(), prefs)
        except ValueError as exc:
            return jsonify(error=str(exc)), 413
        return jsonify(ok=True, preferences=prefs)

    @app.post("/api/premium/verify")
    def verify_premium():
        if not premium_hash:
            return jsonify(error="Premium access is not configured for this deployment."), 503
        blocked = rate_limit("premium", 5, 600)
        if blocked:
            return blocked
        payload = request.get_json(silent=True) or {}
        password = payload.get("password")
        if not isinstance(password, str) or len(password) > 512:
            return jsonify(error="Premium access could not be verified."), 401
        supplied = hashlib.scrypt(password.encode("utf-8"), salt=premium_salt, n=2**14, r=8, p=1)
        if not secrets.compare_digest(supplied, premium_hash):
            return jsonify(error="Premium access could not be verified."), 401
        premium = resource_tier("premium", app.extensions["nes_resources"])
        if not premium["available"]:
            return jsonify(error=premium["reason"], allocation=premium), 409
        session["premium"] = True
        return jsonify(ok=True, allocation=premium, priority="Runner scheduling priority cannot be changed by this GitHub-hosted session.")

    @app.errorhandler(413)
    def request_too_large(_error):
        return jsonify(error="Request exceeds the configured size limit."), 413

    @app.errorhandler(ArchiveError)
    def archive_error(error):
        LOGGER.exception("Archive operation failed")
        return jsonify(error=str(error)), 500

    @app.errorhandler(500)
    def internal_error(error):
        LOGGER.exception("Unhandled server error: %s", error)
        return jsonify(error="The server could not complete this request."), 500

    return app