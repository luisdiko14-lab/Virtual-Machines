"""SSRF-resistant, size-bounded NES ROM download and iNES validation."""

from __future__ import annotations

import http.client
import io, zipfile
import ipaddress
import re
import socket
import ssl
import unicodedata
from urllib.parse import urljoin, urlsplit

MAX_REDIRECTS = 8
DEFAULT_MAX_BYTES = 32 * 1024 * 1024
REDIRECTS = {301, 302, 303, 307, 308}


class RomDownloadError(ValueError):
    """A user-correctable ROM URL or ROM content error."""


class _PinnedHTTPConnection(http.client.HTTPConnection):
    def __init__(self, hostname: str, address: str, port: int, timeout: float):
        super().__init__(hostname, port=port, timeout=timeout)
        self.address = address

    def connect(self) -> None:
        self.sock = socket.create_connection((self.address, self.port), self.timeout)


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, hostname: str, address: str, port: int, timeout: float):
        super().__init__(hostname, port=port, timeout=timeout, context=ssl.create_default_context())
        self.address = address

    def connect(self) -> None:
        raw = socket.create_connection((self.address, self.port), self.timeout)
        try:
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
        except Exception:
            raw.close()
            raise


def _resolve_public(host: str, port: int) -> list[str]:
    try:
        literal = ipaddress.ip_address(host)
        addresses = [str(literal)]
    except ValueError:
        try:
            addresses = list(dict.fromkeys(
                result[4][0] for result in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
            ))
        except socket.gaierror as exc:
            raise RomDownloadError("The download host could not be resolved.") from exc
    if not addresses:
        raise RomDownloadError("The download host has no public address.")
    for address in addresses:
        try:
            parsed = ipaddress.ip_address(address)
        except ValueError as exc:
            raise RomDownloadError("The download host resolved to an invalid address.") from exc
        if not parsed.is_global:
            raise RomDownloadError("Private, local, and reserved network addresses are not allowed.")
    return addresses


def _validated_url(url: str) -> tuple[str, str, int, str, str]:
    if len(url) > 4096:
        raise RomDownloadError("The download URL is too long.")
    if any(ord(character) < 32 or ord(character) == 127 for character in url):
        raise RomDownloadError("Control characters are not allowed in download URLs.")
    try:
        parsed = urlsplit(url)
        port = parsed.port
    except ValueError as exc:
        raise RomDownloadError("The download URL is invalid.") from exc
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise RomDownloadError("Enter a direct HTTP or HTTPS download URL.")
    if parsed.username or parsed.password or parsed.fragment:
        raise RomDownloadError("Credentials and fragments are not allowed in download URLs.")
    raw_host = parsed.hostname.rstrip(".")
    try:
        literal = ipaddress.ip_address(raw_host)
    except ValueError:
        host = raw_host.encode("idna").decode("ascii").lower()
        host_header = host
    else:
        host = str(literal)
        host_header = f"[{host}]" if literal.version == 6 else host
    port = port or (443 if parsed.scheme == "https" else 80)
    if port not in {80, 443} or (parsed.scheme == "https" and port != 443) or (parsed.scheme == "http" and port != 80):
        raise RomDownloadError("Only standard HTTP and HTTPS ports are allowed.")
    path = parsed.path or "/"
    if parsed.query:
        path += "?" + parsed.query
    return parsed.scheme, host, port, path, host_header


def fetch_rom(url: str, max_bytes: int = DEFAULT_MAX_BYTES, progress=None) -> tuple[bytes, str]:
    """Fetch with redirect-by-redirect DNS/IP validation and a pinned socket."""
    current = url
    for redirect_number in range(MAX_REDIRECTS + 1):
        scheme, host, port, path, host_header = _validated_url(current)
        address = _resolve_public(host, port)[0]
        connection_class = _PinnedHTTPSConnection if scheme == "https" else _PinnedHTTPConnection
        connection = connection_class(host, address, port, timeout=20)
        try:
            connection.request("GET", path, headers={
                "Host": host_header,
                "User-Agent": "NES-Cloud-ROM-Loader/1.0",
                "Accept": "application/octet-stream,*/*;q=0.5",
                "Accept-Encoding": "identity",
                "Connection": "close",
            })
            response = connection.getresponse()
            if response.status in REDIRECTS:
                location = response.getheader("Location")
                if not location:
                    raise RomDownloadError("The download server returned a redirect without a destination.")
                if redirect_number >= MAX_REDIRECTS:
                    raise RomDownloadError("The download URL redirected too many times.")
                current = urljoin(current, location)
                continue
            if response.status != 200:
                raise RomDownloadError(f"The download server returned HTTP {response.status}.")
            length = response.getheader("Content-Length")
            if length:
                try:
                    if int(length) > max_bytes:
                        raise RomDownloadError("The ROM exceeds the 32 MiB size limit.")
                except ValueError as exc:
                    raise RomDownloadError("The download server returned an invalid content length.") from exc
            chunks = bytearray()
            while True:
                block = response.read(min(64 * 1024, max_bytes + 1 - len(chunks)))
                if not block:
                    break
                chunks.extend(block)
                if len(chunks) > max_bytes:
                    raise RomDownloadError("The ROM exceeds the 32 MiB size limit.")
                if progress:
                    progress(len(chunks), int(length) if length and length.isdigit() else None)
            return bytes(chunks), current
        except (OSError, http.client.HTTPException, ssl.SSLError) as exc:
            raise RomDownloadError("Could not complete the ROM download.") from exc
        finally:
            connection.close()
    raise RomDownloadError("The download URL redirected too many times.")


def validate_ines(data: bytes, max_bytes: int = DEFAULT_MAX_BYTES) -> dict[str, object]:
    if len(data) > max_bytes:
        raise RomDownloadError("The ROM exceeds the 32 MiB size limit.")
    if len(data) < 16 + 16 * 1024 or data[:4] != b"NES\x1a":
        raise RomDownloadError("This file is not a valid iNES/NES 2.0 cartridge image.")
    flags6, flags7 = data[6], data[7]
    nes2 = (flags7 & 0x0C) == 0x08
    if nes2:
        def nes2_size(low_byte: int, upper_nibble: int, unit_size: int) -> int:
            if upper_nibble == 0x0F:
                exponent = low_byte >> 2
                multiplier = low_byte & 0x03
                return (1 << exponent) * (2 * multiplier + 1)
            return ((upper_nibble << 8) | low_byte) * unit_size

        prg_size = nes2_size(data[4], data[9] & 0x0F, 16 * 1024)
        chr_size = nes2_size(data[5], data[9] >> 4, 8 * 1024)
    else:
        prg_size = data[4] * 16 * 1024
        chr_size = data[5] * 8 * 1024
    if prg_size < 16 * 1024:
        raise RomDownloadError("The cartridge header declares no usable PRG program data.")
    trainer_size = 512 if flags6 & 0x04 else 0
    expected_size = 16 + trainer_size + prg_size + chr_size
    if len(data) < expected_size:
        raise RomDownloadError("The ROM is truncated; its declared PRG/CHR data is incomplete.")
    mapper = (flags6 >> 4) | (flags7 & 0xF0)
    if nes2:
        mapper |= (data[8] & 0x0F) << 8
    return {
        "format": "NES 2.0" if nes2 else "iNES",
        "mapper": mapper,
        "prgBytes": prg_size,
        "chrBytes": chr_size,
        "trainer": bool(trainer_size),
        "bytes": len(data),
    }


def extract_roms_from_zip(
    archive_data: bytes,
    max_rom_bytes: int = DEFAULT_MAX_BYTES,
    max_total_bytes: int = 128 * 1024 * 1024,
    max_files: int = 32,
) -> list[tuple[str, bytes, dict[str, object]]]:
    """Read and validate NES cartridges from a ZIP without extracting paths to disk."""
    if not archive_data or len(archive_data) > 64 * 1024 * 1024:
        raise RomDownloadError("The ZIP upload is empty or exceeds the 64 MiB upload limit.")
    try:
        archive = zipfile.ZipFile(io.BytesIO(archive_data), "r")
    except (OSError, zipfile.BadZipFile) as exc:
        raise RomDownloadError("This is not a readable ZIP archive.") from exc

    roms: list[tuple[str, bytes, dict[str, object]]] = []
    total_size = 0
    names: set[str] = set()
    with archive:
        candidates = [item for item in archive.infolist() if not item.is_dir() and item.filename.lower().endswith(".nes")]
        if not candidates:
            raise RomDownloadError("The ZIP archive does not contain any .nes games.")
        if len(candidates) > max_files:
            raise RomDownloadError(f"A ZIP can contain at most {max_files} NES games.")
        for item in candidates:
            if item.flag_bits & 0x1:
                raise RomDownloadError("Password-protected ZIP entries are not supported.")
            if item.file_size > max_rom_bytes:
                raise RomDownloadError("A game in the ZIP exceeds the 32 MiB ROM size limit.")
            total_size += item.file_size
            if total_size > max_total_bytes:
                raise RomDownloadError("The ZIP expands beyond the 128 MiB total import limit.")
            try:
                payload = archive.read(item)
            except (OSError, RuntimeError, NotImplementedError, zipfile.BadZipFile) as exc:
                raise RomDownloadError("A game in the ZIP is damaged or cannot be extracted.") from exc
            if len(payload) != item.file_size:
                raise RomDownloadError("A game in the ZIP has an invalid extracted size.")
            info = validate_ines(payload, max_rom_bytes)
            raw_name = item.filename.replace("\\", "/").rsplit("/", 1)[-1]
            filename = safe_filename(raw_name)
            stem = filename[:-4]
            candidate = filename
            suffix = 2
            while candidate.casefold() in names:
                candidate = f"{stem[:64]}-{suffix}.nes"
                suffix += 1
            names.add(candidate.casefold())
            roms.append((candidate, payload, info))
    return roms


def safe_filename(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value)
    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", normalized.encode("ascii", "ignore").decode("ascii"))
    safe = safe.strip(".-_")[:72]
    if not safe.lower().endswith(".nes"):
        safe = (safe.rsplit(".", 1)[0] if "." in safe else safe) + ".nes"
    if safe.lower() == ".nes":
        safe = "game.nes"
    return safe
