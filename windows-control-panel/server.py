#!/usr/bin/env python3
"""Windows VM browser control panel. Sends keystrokes through QEMU's local monitor."""
import json, os, re, socket, time, shutil, subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, unquote, quote
from helper import (MAX_JSON_BODY, content_length, event_snapshot, guest_snapshot,
                    read_json, record_event, safe_filename, set_guest_state,
                    tail_text, validate_guest_payload)

TOKEN = os.environ.get("WINDOWS_PANEL_TOKEN", "")
MONITOR = "/tmp/win-monitor.sock"
HTML = Path(__file__).with_name("index.html")
TRANSFER_DIR = Path("/tmp/windows-vm-transfer")
MAX_UPLOAD = 64 * 1024 * 1024
DISK_DIR = Path(os.environ.get("WINDOWS_VM_DISK_DIR", "/tmp/win10"))
EVENTS = []
GUEST = {"updated": 0, "data": {}}
LAST_CPU = None
STARTED = time.monotonic()

# QEMU HMP key names. Only printable characters in this table can be typed.
KEYS = {
    **{chr(c): chr(c) for c in range(97, 123)},
    **{str(i): str(i) for i in range(10)},
    " ": "spc", "-": "minus", "_": "shift-minus", "=": "equal",
    "+": "shift-equal", ".": "dot", ",": "comma", "/": "slash",
    "\\": "backslash", ":": "shift-semicolon", ";": "semicolon",
    "'": "apostrophe", '"': "shift-apostrophe", "(": "shift-9",
    ")": "shift-0", "[": "bracket_left", "]": "bracket_right", "{": "shift-bracket_left", "}": "shift-bracket_right",
    "&": "shift-7", "%": "shift-5", "#": "shift-3", "@": "shift-2",
    "!": "shift-1", "?": "shift-slash", "$": "shift-4", "^": "shift-6",
    "*": "shift-8", "<": "shift-comma", ">": "shift-dot",
    "|": "shift-backslash", "~": "shift-grave", "`": "grave",
}
ACTIONS = {
    "restart": "Restart-Computer -Force",
    "shutdown": "Stop-Computer -Force",
    "lock": "Start-Process -FilePath rundll32.exe -ArgumentList 'user32.dll,LockWorkStation'",
    "taskmgr": "Start-Process taskmgr.exe",
    "explorer": "Start-Process explorer.exe",
    "ipconfig": "ipconfig /all",
    "systeminfo": "Get-ComputerInfo | Format-List WindowsProductName,WindowsVersion,OsBuildNumber,CsName,CsProcessors,CsTotalPhysicalMemory",
    "disk": "Get-PSDrive -PSProvider FileSystem | Format-Table -AutoSize",
    "performance": "powercfg.exe /setactive SCHEME_MIN",
    "balanced": "powercfg.exe /setactive SCHEME_BALANCED",
}
APP_COMMANDS = {"notepad":"notepad.exe","calculator":"calc.exe","paint":"mspaint.exe","taskmgr":"taskmgr.exe","explorer":"explorer.exe","settings":"ms-settings:","cmd":"cmd.exe","powershell":"powershell.exe"}

def _read_monitor_prompt(sock, timeout=8):
    """Read QEMU HMP output until its next prompt."""
    sock.settimeout(timeout)
    chunks = []
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            chunk = sock.recv(4096)
        except socket.timeout:
            break
        if not chunk:
            raise RuntimeError("QEMU monitor closed the connection.")
        chunks.append(chunk)
        output = b"".join(chunks)
        if b"(qemu)" in output:
            return output.decode("utf-8", "replace")
    output = b"".join(chunks).decode("utf-8", "replace")
    if "(qemu)" not in output:
        raise RuntimeError("QEMU monitor did not return its command prompt.")
    return output


def _monitor_command(sock, command):
    sock.sendall((command + "\n").encode("ascii"))
    return _read_monitor_prompt(sock)

def monitor(command):
    if not os.path.exists(MONITOR):
        raise RuntimeError("QEMU monitor socket is unavailable.")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(8)
        sock.connect(MONITOR)
        _read_monitor_prompt(sock)
        return _monitor_command(sock, command)


def _send_key_sequence(sock, keys):
    """Queue key presses in one monitor write instead of round-tripping per key."""
    if not keys:
        return
    commands = "".join("sendkey " + key + " 25\n" for key in keys)
    sock.sendall(commands.encode("ascii"))
    sock.settimeout(25)
    chunks = []
    prompts = 0
    deadline = time.monotonic() + 25
    while prompts < len(keys) and time.monotonic() < deadline:
        try:
            chunk = sock.recv(65536)
        except socket.timeout:
            break
        if not chunk:
            raise RuntimeError("QEMU monitor closed during keyboard input.")
        chunks.append(chunk)
        prompts = b"".join(chunks).count(b"(qemu)")
    if prompts < len(keys):
        raise RuntimeError("QEMU monitor timed out while processing keyboard input.")


def type_text(value):
    if not isinstance(value, str) or len(value) > 360:
        raise ValueError("Command is too long (maximum 360 characters).")
    if not value or any(ch not in KEYS for ch in value.lower()):
        raise ValueError("Use plain English letters, numbers and supported punctuation only.")
    if '"' in value:
        raise ValueError('Double quotes are not supported in commands yet.')

    launch = 'powershell.exe -NoLogo -NoProfile -NoExit -Command "' + value + '"'
    if len(launch) > 420:
        raise ValueError("Expanded command is too long (maximum 420 characters).")
    keys = []
    for ch in launch.lower():
        key = KEYS.get(ch)
        if not key:
            raise ValueError("Unsupported character: " + repr(ch))
        keys.append(key)

    if not os.path.exists(MONITOR):
        raise RuntimeError("QEMU monitor socket is not available.")

    # Use Start-menu search instead of the unreliable Windows-key + R shortcut.
    # Pipeline all key events in one socket write to avoid hundreds of
    # request/reply waits that left the browser spinner running indefinitely.
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(8)
        sock.connect(MONITOR)
        _read_monitor_prompt(sock)
        _monitor_command(sock, "sendkey ctrl-esc 50")
        time.sleep(0.5)
        _send_key_sequence(sock, keys)
        time.sleep(0.15)
        _monitor_command(sock, "sendkey ret 50")

    return "Keyboard input was sent to Windows. Check the desktop for PowerShell."

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_): pass
    def send_security_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")

    def send_json(self, code, data):
        body = json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store, max-age=0")
        self.send_security_headers()
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass
    def authorized(self):
        return bool(TOKEN) and self.headers.get("Authorization") == "Bearer " + TOKEN
    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/health":
            return self.send_json(200, {"ok": True, "monitor": os.path.exists(MONITOR)})
        if path in ("/", "/index.html"):
            body = HTML.read_text(encoding="utf-8").replace("__PANEL_TOKEN__", TOKEN).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store, max-age=0")
            self.send_security_headers()
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            return self.wfile.write(body)
        if path == "/api/status" and not self.authorized():
            return self.send_json(403, {"error": "Authentication required."})
        if path == "/api/status":
            try:
                mem = {}
                for line in Path("/proc/meminfo").read_text().splitlines():
                    if ":" in line:
                        k, v = line.split(":", 1)
                        if v.strip().split() and v.strip().split()[0].isdigit(): mem[k] = int(v.strip().split()[0]) * 1024
                disk = shutil.disk_usage("/")
                global LAST_CPU
                cpu = Path("/proc/stat").read_text().splitlines()[0].split()[1:]
                total = sum(map(int, cpu)); idle = int(cpu[3]) + (int(cpu[4]) if len(cpu) > 4 else 0)
                cpu_percent = None
                if LAST_CPU is not None:
                    delta_total, delta_idle = total - LAST_CPU[0], idle - LAST_CPU[1]
                    cpu_percent = round(100 * (1 - delta_idle / max(1, delta_total)), 1)
                LAST_CPU = (total, idle)
                network = {}
                for line in Path("/proc/net/dev").read_text().splitlines()[2:]:
                    if ":" in line:
                        name, raw = line.split(":", 1); values = list(map(int, raw.split()))
                        if name.strip() != "lo": network[name.strip()] = {"rx_bytes": values[0], "tx_bytes": values[8]}
                return self.send_json(200, {"qemu": os.path.exists(MONITOR), "guest_input": os.path.exists(MONITOR),
                    "cpu_percent": cpu_percent, "network": network,
                    "ram_total": mem.get("MemTotal", 0), "ram_available": mem.get("MemAvailable", 0),
                    "disk_total": disk.total, "disk_used": disk.used, "disk_free": disk.free,
                    "uptime_seconds": int(time.monotonic() - STARTED),
                    "guest": guest_snapshot(GUEST)[0],
                    "guest_age_seconds": guest_snapshot(GUEST)[1]})
            except Exception as e: return self.send_json(503, {"error": str(e)})
        bootstrap_prefix = "/api/guest-bootstrap/"
        if self.path.startswith(bootstrap_prefix):
            if self.path != bootstrap_prefix + TOKEN + ".ps1":
                return self.send_json(403, {"error": "Invalid bootstrap token."})
            body = Path(__file__).with_name("WindowsVmGuestBootstrap.ps1").read_text(encoding="utf-8").replace("__TOKEN__", TOKEN).encode()
            self.send_response(200); self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body))); self.end_headers(); return self.wfile.write(body)
        if not self.authorized():
            return self.send_json(403, {"error": "Authentication required."})
        if path == "/api/events": return self.send_json(200, {"events": event_snapshot(EVENTS)})
        if path == "/api/resolution.ps1":
            body = Path(__file__).with_name("WindowsVmSetResolution.ps1").read_bytes()
            self.send_response(200); self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body))); self.end_headers(); return self.wfile.write(body)
        if path == "/api/guest-agent.ps1":
            body = Path(__file__).with_name("WindowsVmTelemetry.ps1").read_text(encoding="utf-8").replace("__TOKEN__", TOKEN).encode()
            self.send_response(200); self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body))); self.end_headers(); return self.wfile.write(body)
        if path == "/api/storage":
            try: blocks = monitor("info block")
            except Exception as e: blocks = "QEMU monitor error: " + str(e)
            disks = []
            for name in ("windows10.qcow2", "windows10-data.qcow2"):
                target = DISK_DIR / name
                if target.is_file():
                    item = {"name": name, "allocated_bytes": target.stat().st_size}
                    try:
                        info = subprocess.run(["qemu-img", "info", "--output=json", str(target)], capture_output=True, text=True, timeout=15, check=True)
                        parsed = json.loads(info.stdout)
                        item["virtual_bytes"] = parsed.get("virtual-size")
                        item["format"] = parsed.get("format")
                    except Exception as e: item["inspection_error"] = str(e)
                    disks.append(item)
            usage = shutil.disk_usage("/")
            return self.send_json(200, {"qemu_blocks": blocks, "disk_files": disks, "runner_total_bytes": usage.total, "runner_used_bytes": usage.used, "runner_free_bytes": usage.free})
        if path == "/api/diagnostics":
            report = {"created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "events": event_snapshot(EVENTS), "logs": {}}
            report["guest_telemetry"], report["guest_telemetry_age_seconds"] = guest_snapshot(GUEST, freshness_seconds=10**9)
            report["network_interfaces"] = Path("/proc/net/dev").read_text(errors="replace")
            for name, file in {"qemu":"/tmp/win-qemu.log","websockify":"/tmp/win-websockify.log","control":"/tmp/windows-control.log","tunnel":"/tmp/cloudflared-1.log","windows_setup_text":"/tmp/win-screen.txt","nginx_error":"/var/log/nginx/error.log"}.items():
                report["logs"][name] = tail_text(file)
            return self.send_json(200, report)
        if path == "/api/files":
            TRANSFER_DIR.mkdir(parents=True, exist_ok=True)
            files = [{"name": p.name, "size": p.stat().st_size} for p in TRANSFER_DIR.iterdir() if p.is_file()]
            return self.send_json(200, {"files": files, "max_upload_bytes": MAX_UPLOAD})
        if path.startswith("/api/download/"):
            name = Path(unquote(path[len("/api/download/"):])).name
            try:
                name = safe_filename(name)
            except ValueError:
                return self.send_json(400, {"error": "Invalid filename."})
            target = TRANSFER_DIR / name
            if target.is_symlink() or not target.is_file():
                return self.send_json(404, {"error": "File not found."})
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_security_headers()
            self.send_header("Content-Disposition", 'attachment; filename="' + name + '"')
            self.send_header("Content-Length", str(target.stat().st_size))
            self.end_headers()
            try:
                with target.open("rb") as source: shutil.copyfileobj(source, self.wfile)
            except (BrokenPipeError, ConnectionResetError):
                return
            record_event(EVENTS, {"time": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime()), "kind": "download", "detail": name})
            return
        return self.send_json(404, {"error": "Not found"})
    def do_POST(self):
        if not self.authorized():
            return self.send_json(403, {"error": "Control token missing or invalid. Reload the panel."})
        path = urlparse(self.path).path
        if path == "/api/guest-telemetry":
            global GUEST
            length = content_length(self.headers, MAX_JSON_BODY, allow_empty=True)
            data = validate_guest_payload(read_json(self.rfile, length))
            set_guest_state(data, GUEST, time.time())
            return self.send_json(200, {"ok": True})
        if path == "/api/upload":
            name = safe_filename(self.headers.get("X-File-Name", ""))
            length = content_length(self.headers, MAX_UPLOAD)
            TRANSFER_DIR.mkdir(parents=True, exist_ok=True)
            target = TRANSFER_DIR / name
            remaining = length
            try:
                if target.is_symlink():
                    raise ValueError("Refusing to overwrite a symbolic link.")
                temporary = target.with_name(target.name + ".upload-" + str(os.getpid()) + "-" + str(time.monotonic_ns()))
                try:
                    with temporary.open("xb") as output:
                        while remaining:
                            chunk = self.rfile.read(min(1024 * 1024, remaining))
                            if not chunk: raise RuntimeError("Upload ended early.")
                            output.write(chunk); remaining -= len(chunk)
                        output.flush()
                        os.fsync(output.fileno())
                    os.replace(temporary, target)
                finally:
                    temporary.unlink(missing_ok=True)
                record_event(EVENTS, {"time": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime()), "kind": "upload", "detail": name})
                return self.send_json(200, {"ok": True, "name": name, "size": length})
            except Exception as e:
                target.unlink(missing_ok=True)
                return self.send_json(500, {"error": str(e)})
        if path != "/api/command":
            return self.send_json(404, {"error": "Not found"})
        try:
            length = content_length(self.headers, 4096, allow_empty=True)
            data = read_json(self.rfile, length, 4096)
            command = data.get("command", "")
            action = data.get("action")
            if action in ("reset", "ctrlaltdel", "eject"):
                monitor_command = {"reset": "system_reset", "ctrlaltdel": "sendkey ctrl-alt-delete", "eject": "eject ide1-cd0"}[action]
                if not os.path.exists(MONITOR): raise RuntimeError("QEMU monitor socket is not available.")
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
                    sock.settimeout(8); sock.connect(MONITOR); _read_monitor_prompt(sock)
                    _monitor_command(sock, monitor_command)
                record_event(EVENTS, {"time": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime()), "kind": "control", "detail": action})
                return self.send_json(200, {"ok": True, "message": action + " requested."})
            if action in ("deliver", "deliver_hostonly"):
                name = safe_filename(str(data.get("name", "")))
                if not (TRANSFER_DIR / name).is_file():
                    raise ValueError("Choose a staged file.")
                public_url = os.environ.get("PUBLIC_WINDOWS_URL", "").strip().rstrip("/")
                parsed_url = urlparse(public_url)
                if parsed_url.scheme != "https" or not parsed_url.netloc or parsed_url.username or parsed_url.password or parsed_url.query or parsed_url.fragment:
                    raise RuntimeError("The public Windows tunnel URL is missing or invalid; restart the workflow so the tunnel URL is available to the control panel.")
                # Type only the hostname/path. PowerShell builds https:// with
                # character codes, avoiding QEMU's broken colon-key mapping.
                download_target = parsed_url.netloc + "/api/download/" + quote(name, safe="")
                uri_expression = "('https'+[char]58+'//'+'" + download_target + "')"
                command = "Invoke-WebRequest -UseBasicParsing -Uri " + uri_expression + " -Headers @{Authorization='Bearer " + TOKEN + "'} -OutFile (Join-Path $env:USERPROFILE 'Downloads\\" + name + "')"
            elif action == "app":
                app = str(data.get("app", ""))
                if app not in APP_COMMANDS: raise ValueError("Choose an application from the approved launcher list.")
                command = "Start-Process -FilePath '" + APP_COMMANDS[app] + "'"
            elif action == "resolution":
                width, height = int(data.get("width", 1280)), int(data.get("height", 720))
                if (width, height) not in ((1280, 720), (1920, 1080)): raise ValueError("Unsupported resolution.")
                command = "Invoke-WebRequest -UseBasicParsing -Uri 'http://10.0.2.2:8765/api/resolution.ps1' -Headers @{Authorization='Bearer " + TOKEN + "'} -OutFile $env:TEMP\\vm-resolution.ps1; powershell.exe -NoProfile -ExecutionPolicy Bypass -File $env:TEMP\\vm-resolution.ps1 -Width " + str(width) + " -Height " + str(height)
            elif action == "guestmonitor":
                command = "iex (iwr -UseBasicParsing 'http://10.0.2.2:8765/api/guest-bootstrap/" + TOKEN + ".ps1').Content"
            elif action:
                if action not in ACTIONS: raise ValueError("Unknown action.")
                command = ACTIONS[action]
            if not isinstance(command, str): raise ValueError("Command must be text.")
            result = type_text(command)
            record_event(EVENTS, {"time": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime()), "kind": "command", "detail": action or command[:100]})
            return self.send_json(200, {"ok": True, "message": result})
        except (ValueError, json.JSONDecodeError) as e:
            return self.send_json(400, {"error": str(e)})
        except Exception as e:
            return self.send_json(503, {"error": str(e)})

class ControlCenterHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 64


if __name__ == "__main__":
    if not TOKEN: raise SystemExit("WINDOWS_PANEL_TOKEN is required.")
    TRANSFER_DIR.mkdir(parents=True, exist_ok=True)
    record_event(EVENTS, {"time": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime()), "kind": "boot", "detail": "Windows VM Control Center API started"})
    print("Windows Control Center listening on 0.0.0.0:8765", flush=True)
    ControlCenterHTTPServer(("0.0.0.0", 8765), Handler).serve_forever()
