#!/usr/bin/env python3
"""Windows VM browser control panel. Sends keystrokes through QEMU's local monitor."""
import json, os, re, socket, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

TOKEN = os.environ.get("WINDOWS_PANEL_TOKEN", "")
MONITOR = "/tmp/win-monitor.sock"
HTML = Path(__file__).with_name("index.html")

# QEMU HMP key names. Only printable characters in this table can be typed.
KEYS = {
    **{chr(c): chr(c) for c in range(97, 123)},
    **{str(i): str(i) for i in range(10)},
    " ": "spc", "-": "minus", "_": "shift-minus", "=": "equal",
    "+": "shift-equal", ".": "dot", ",": "comma", "/": "slash",
    "\\": "backslash", ":": "shift-semicolon", ";": "semicolon",
    "'": "apostrophe", '"': "shift-apostrophe", "(": "shift-9",
    ")": "shift-0", "[": "bracket_left", "]": "bracket_right",
    "&": "shift-7", "%": "shift-5", "#": "shift-3", "@": "shift-2",
    "!": "shift-1", "?": "shift-slash", "$": "shift-4", "^": "shift-6",
    "*": "shift-8", "<": "shift-comma", ">": "shift-dot",
    "|": "shift-backslash", "~": "shift-grave", "`": "grave",
}
ACTIONS = {
    "restart": "Restart-Computer -Force",
    "shutdown": "Stop-Computer -Force",
    "lock": "rundll32.exe user32.dll,LockWorkStation",
    "taskmgr": "Start-Process taskmgr.exe",
    "explorer": "Start-Process explorer.exe",
    "ipconfig": "ipconfig /all",
    "systeminfo": "Get-ComputerInfo | Format-List WindowsProductName,WindowsVersion,OsBuildNumber,CsName,CsProcessors,CsTotalPhysicalMemory",
    "disk": "Get-PSDrive -PSProvider FileSystem | Format-Table -AutoSize",
}

def monitor(command):
    if not os.path.exists(MONITOR):
        raise RuntimeError("QEMU monitor socket is not available.")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(3)
        s.connect(MONITOR)
        s.sendall((command + "\n").encode("ascii"))
        try:
            return s.recv(4096).decode("utf-8", "replace")
        except socket.timeout:
            return ""

def type_text(value):
    if len(value) > 240:
        raise ValueError("Command is too long (maximum 240 characters).")
    if not value or any(ch not in KEYS for ch in value.lower()):
        raise ValueError("Use plain English letters, numbers and supported punctuation only.")
    # Open the Windows Run dialog, launch an interactive PowerShell window.
    monitor("sendkey meta_r-r")
    time.sleep(0.6)
    if '"' in value: raise ValueError('Double quotes are not supported in commands yet.')
    launch = 'powershell.exe -NoLogo -NoProfile -NoExit -Command "' + value + '"'
    if len(launch) > 300:
        raise ValueError("Expanded command is too long.")
    for ch in launch.lower():
        key = KEYS.get(ch)
        if not key:
            raise ValueError("Unsupported character: " + repr(ch))
        monitor("sendkey " + key)
        time.sleep(0.025)
    time.sleep(0.15)
    monitor("sendkey ret")
    return "Command typed into a new PowerShell window. View its output in the Windows desktop."

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_): pass
    def send_json(self, code, data):
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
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
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            return self.wfile.write(body)
        if path == "/api/status":
            return self.send_json(200, {"qemu": os.path.exists(MONITOR), "guest_input": os.path.exists(MONITOR)})
        return self.send_json(404, {"error": "Not found"})
    def do_POST(self):
        if not self.authorized():
            return self.send_json(403, {"error": "Control token missing or invalid. Reload the panel."})
        if urlparse(self.path).path != "/api/command":
            return self.send_json(404, {"error": "Not found"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length > 4096: return self.send_json(413, {"error": "Request too large"})
            data = json.loads(self.rfile.read(length) or b"{}")
            command = data.get("command", "")
            action = data.get("action")
            if action:
                if action not in ACTIONS: raise ValueError("Unknown action.")
                command = ACTIONS[action]
            if not isinstance(command, str): raise ValueError("Command must be text.")
            result = type_text(command)
            return self.send_json(200, {"ok": True, "message": result})
        except (ValueError, json.JSONDecodeError) as e:
            return self.send_json(400, {"error": str(e)})
        except Exception as e:
            return self.send_json(503, {"error": str(e)})

if __name__ == "__main__":
    if not TOKEN: raise SystemExit("WINDOWS_PANEL_TOKEN is required.")
    print("Windows Control Center listening on 127.0.0.1:8765", flush=True)
    ThreadingHTTPServer(("127.0.0.1", 8765), Handler).serve_forever()
