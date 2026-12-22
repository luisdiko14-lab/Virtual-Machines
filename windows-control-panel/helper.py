#!/usr/bin/env python3
"""Shared, bounded and thread-safe helpers for the Windows VM Control Center."""
from __future__ import annotations
import json
import re
import threading
import time
from pathlib import Path
from typing import Any

MAX_JSON_BODY = 16 * 1024
MAX_EVENTS = 100
_FILENAME = re.compile(r"[A-Za-z0-9._ ()+-]{1,100}\Z")
_LOCK = threading.RLock()

def safe_filename(value: str) -> str:
    """Validate a simple filename and reject path traversal."""
    if not isinstance(value, str) or value != Path(value).name or value in ("", ".", "..") or not _FILENAME.fullmatch(value):
        raise ValueError("Invalid filename; use 1–100 safe ASCII characters.")
    return value

def content_length(headers: Any, maximum: int, allow_empty: bool = False) -> int:
    """Parse and bound an HTTP request body before reading it."""
    try:
        length = int(headers.get("Content-Length", ""))
    except (TypeError, ValueError):
        raise ValueError("A valid Content-Length header is required.") from None
    minimum = 0 if allow_empty else 1
    if length < minimum or length > maximum:
        raise ValueError("Request body size is outside the allowed limit.")
    return length

def read_json(stream: Any, length: int, maximum: int = MAX_JSON_BODY) -> dict[str, Any]:
    if length < 0 or length > maximum:
        raise ValueError("JSON request body is too large.")
    try:
        value = json.loads(stream.read(length) or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise ValueError("Invalid JSON request body.") from None
    if not isinstance(value, dict):
        raise ValueError("JSON request body must be an object.")
    return value

def record_event(events: list[dict[str, Any]], event: dict[str, Any]) -> None:
    with _LOCK:
        events.append(event)
        del events[:-MAX_EVENTS]

def event_snapshot(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    with _LOCK:
        return [dict(event) for event in events[-MAX_EVENTS:]]

def set_guest_state(data: dict[str, Any], state: dict[str, Any], updated: float) -> None:
    with _LOCK:
        state["data"], state["updated"] = data, updated

def guest_snapshot(state: dict[str, Any], freshness_seconds: int = 45) -> tuple[dict[str, Any] | None, int | None]:
    with _LOCK:
        updated = state.get("updated", 0)
        age = int(time.time() - updated) if updated else None
        fresh = bool(updated) and time.time() - updated < freshness_seconds
        return (dict(state.get("data", {})) if fresh else None, age)

def validate_guest_payload(data: dict[str, Any]) -> dict[str, Any]:
    """Validate telemetry fields before accepting data from the guest agent."""
    numeric = ("cpu_percent", "ram_total", "ram_free", "uptime_seconds")
    for key in numeric:
        value = data.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
            raise ValueError("Invalid guest telemetry field: " + key)
    if data["cpu_percent"] > 100 or data["ram_free"] > data["ram_total"]:
        raise ValueError("Guest telemetry values are outside valid ranges.")
    computer = data.get("computer", "Windows")
    if not isinstance(computer, str) or len(computer) > 80:
        raise ValueError("Invalid guest computer name.")
    clean = {key: data[key] for key in numeric}
    clean["computer"] = computer
    disks = data.get("disks", [])
    if not isinstance(disks, list) or len(disks) > 16:
        raise ValueError("Invalid guest disk telemetry.")
    clean["disks"] = []
    for disk in disks:
        if not isinstance(disk, dict):
            raise ValueError("Invalid guest disk entry.")
        name, total, free = disk.get("device", disk.get("name", "")), disk.get("size", disk.get("total_bytes")), disk.get("free", disk.get("free_bytes"))
        if not isinstance(name, str) or len(name) > 16:
            raise ValueError("Invalid guest disk name.")
        if any(isinstance(v, bool) or not isinstance(v, int) or v < 0 for v in (total, free)) or free > total:
            raise ValueError("Invalid guest disk capacity.")
        clean["disks"].append({"name": name, "total_bytes": total, "free_bytes": free})
    return clean

def tail_text(path: str | Path, limit: int = 12000) -> str:
    """Read only the final bounded section of a log file."""
    try:
        with Path(path).open("rb") as handle:
            handle.seek(0, 2)
            size = handle.tell()
            handle.seek(max(0, size - limit))
            return handle.read(limit).decode("utf-8", "replace")
    except OSError as exc:
        return str(exc)

def human_bytes(value: int | float) -> str:
    value = max(0.0, float(value))
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if value < 1024 or unit == "TiB":
            return f"{int(value)} B" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
