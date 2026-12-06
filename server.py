#!/usr/bin/env python3
"""Small, authenticated ADB bridge for the temporary Android browser VM.

The HTTP service binds to loopback only. Nginx exposes it under /console and
/api/adb. Commands are parsed without a host shell and pinned to the running
Android emulator.
"""
from __future__ import annotations

import hmac
import json
import os
import shlex
import subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

HOST = "127.0.0.1"
PORT = 8081
TOKEN = os.environ.get("ADB_CONSOLE_TOKEN", "")
HTML_FILE = Path(os.environ.get("ADB_CONSOLE_HTML", Path(__file__).with_name("adb.console.html")))
MAX_BODY = 8192
MAX_OUTPUT = 256 * 1024
DEFAULT_TIMEOUT = 60
MAX_TIMEOUT = 120

# These are ADB client subcommands, not arbitrary host commands. In particular,
# connect/pair/server management and arbitrary host-side shell execution are
# intentionally unavailable.
ALLOWED_COMMANDS = {
    "shell", "logcat", "devices", "get-state", "get-serialno",
    "reboot", "root", "unroot", "remount", "bugreport", "exec-out",
    "version", "help",
}


def run_process(argv: list[str], timeout: int = 10) -> tuple[int, str, bool]:
    try:
        result = subprocess.run(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            timeout=timeout,
            check=False,
        )
        return result.returncode, result.stdout or "", False
    except subprocess.TimeoutExpired as exc:
        output = exc.stdout or ""
        if isinstance(output, bytes):
            output = output.decode("utf-8", errors="replace")
        return 124, str(output), True
    except FileNotFoundError:
        return 127, "adb was not found on PATH. Check that Android platform-tools are installed.", False
    except Exception as exc:  # Return a useful diagnostic rather than killing the HTTP server.
        return 1, "Unable to run ADB: " + str(exc), False


def emulator_serial() -> str | None:
    code, output, timed_out = run_process(["adb", "devices"], timeout=8)
    if code != 0 or timed_out:
        return None
    for line in output.splitlines()[1:]:
        fields = line.strip().split()
        if len(fields) >= 2 and fields[0].startswith("emulator-") and fields[1] == "device":
            return fields[0]
    return None


def clipped(value: str) -> tuple[str, bool]:
    if len(value) <= MAX_OUTPUT:
        return value, False
    return value[:MAX_OUTPUT] + "\n\n[Output truncated at 256 KiB]", True


def json_response(handler: BaseHTTPRequestHandler, status: int, payload: dict[str, Any]) -> None:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.end_headers()
    handler.wfile.write(body)


class ConsoleHandler(BaseHTTPRequestHandler):
    server_version = "ADBConsole/1.0"

    def log_message(self, fmt: str, *args: Any) -> None:
        # Do not log request bodies, command text, or authentication headers.
        super().log_message(fmt, *args)

    def authenticated(self) -> bool:
        supplied = self.headers.get("Authorization", "")
        expected = "Bearer " + TOKEN
        return bool(TOKEN) and hmac.compare_digest(supplied, expected)

    def do_GET(self) -> None:
        if self.path in ("/", "/index.html", "/console", "/console/"):
            try:
                page = HTML_FILE.read_bytes()
            except OSError:
                self.send_error(500, "adb.console.html could not be read")
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                "script-src 'self' 'unsafe-inline'; connect-src 'self'; "
                "base-uri 'none'; frame-ancestors 'none'",
            )
            self.end_headers()
            self.wfile.write(page)
            return

        if self.path == "/healthz":
            json_response(self, 200, {"ok": True})
            return

        if self.path == "/api/status":
            if not self.authenticated():
                json_response(self, 401, {"ok": False, "error": "Enter the console PIN to continue."})
                return
            serial = emulator_serial()
            if not serial:
                json_response(self, 200, {
                    "ok": True, "connected": False,
                    "message": "No booted Android emulator is currently attached to ADB."
                })
                return
            release_code, release, _ = run_process(
                ["adb", "-s", serial, "shell", "getprop", "ro.build.version.release"], timeout=8
            )
            sdk_code, sdk, _ = run_process(
                ["adb", "-s", serial, "shell", "getprop", "ro.build.version.sdk"], timeout=8
            )
            json_response(self, 200, {
                "ok": True,
                "connected": True,
                "serial": serial,
                "android": release.strip() if release_code == 0 else "Unknown",
                "api": sdk.strip() if sdk_code == 0 else "Unknown",
            })
            return

        self.send_error(404, "Not found")

    def do_POST(self) -> None:
        if self.path != "/api/adb":
            self.send_error(404, "Not found")
            return
        if not self.authenticated():
            json_response(self, 401, {"ok": False, "error": "Invalid console PIN."})
            return

        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            size = 0
        if size < 1 or size > MAX_BODY:
            json_response(self, 413, {"ok": False, "error": "Request is empty or too large."})
            return

        try:
            data = json.loads(self.rfile.read(size).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            json_response(self, 400, {"ok": False, "error": "Request must contain valid JSON."})
            return

        command = data.get("command", "") if isinstance(data, dict) else ""
        if not isinstance(command, str) or not command.strip() or len(command) > 4096:
            json_response(self, 400, {"ok": False, "error": "Enter an ADB command up to 4096 characters."})
            return
        if any(ord(char) < 32 and char not in "\t" for char in command):
            json_response(self, 400, {"ok": False, "error": "Control characters and multi-line commands are not allowed."})
            return

        try:
            parts = shlex.split(command.strip(), posix=True)
        except ValueError as exc:
            json_response(self, 400, {"ok": False, "error": "Could not parse command: " + str(exc)})
            return
        if parts and parts[0].lower() == "adb":
            parts = parts[1:]
        if not parts:
            json_response(self, 400, {"ok": False, "error": "Enter an ADB subcommand, such as: adb shell getprop ro.build.version.release"})
            return

        subcommand = parts[0]
        if subcommand not in ALLOWED_COMMANDS:
            allowed = ", ".join(sorted(ALLOWED_COMMANDS))
            json_response(self, 400, {
                "ok": False,
                "error": "ADB subcommand is not enabled. Allowed: " + allowed
            })
            return
        if subcommand in ("shell", "exec-out") and len(parts) < 2:
            json_response(self, 400, {"ok": False, "error": "Add a command after 'adb shell' or 'adb exec-out'."})
            return

        timeout = 22 if subcommand == "logcat" else DEFAULT_TIMEOUT
        try:
            requested_timeout = int(data.get("timeout", DEFAULT_TIMEOUT))
            timeout = max(3, min(requested_timeout, MAX_TIMEOUT))
        except (TypeError, ValueError):
            pass
        if subcommand == "logcat":
            timeout = min(timeout, 25)

        if subcommand in ("devices", "version", "help"):
            argv = ["adb", *parts]
        else:
            serial = emulator_serial()
            if not serial:
                json_response(self, 503, {"ok": False, "error": "The Android emulator is not connected to ADB yet."})
                return
            argv = ["adb", "-s", serial, *parts]

        exit_code, output, timed_out = run_process(argv, timeout=timeout)
        output, truncated = clipped(output)
        json_response(self, 200, {
            "ok": exit_code == 0 or timed_out,
            "exit_code": exit_code,
            "timed_out": timed_out,
            "truncated": truncated,
            "serial": None if subcommand in ("devices", "version", "help") else serial,
            "output": output or ("[Command completed with no output]" if exit_code == 0 else "[No output]"),
        })


def main() -> None:
    if len(TOKEN) < 8:
        raise SystemExit("ADB_CONSOLE_TOKEN must contain at least 8 characters.")
    if not HTML_FILE.is_file():
        raise SystemExit("ADB console page not found: " + str(HTML_FILE))
    server = ThreadingHTTPServer((HOST, PORT), ConsoleHandler)
    server.daemon_threads = True
    print("ADB console API listening on http://127.0.0.1:" + str(PORT), flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
