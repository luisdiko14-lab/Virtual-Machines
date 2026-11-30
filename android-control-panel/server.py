#!/usr/bin/env python3
"""Public, allowlisted Android emulator control API. Never exposes arbitrary shell."""
import base64, json, os, re, shlex, subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

ADB = os.environ.get("ADB", "adb")
BLOCKED = {
    "android", "com.android.systemui", "com.android.settings",
    "com.android.packageinstaller", "com.google.android.packageinstaller",
    "com.android.permissioncontroller", "com.google.android.permissioncontroller",
    "com.android.providers.settings", "com.android.providers.media",
    "com.android.providers.telephony", "com.android.providers.contacts",
    "com.android.providers.downloads", "com.android.shell",
    "com.android.phone", "com.android.server.telecom",
    "com.android.launcher3", "com.google.android.apps.nexuslauncher",
    "com.google.android.setupwizard", "com.google.android.googlesdksetup",
    "com.google.android.gms", "com.google.android.gsf",
    "com.google.android.inputmethod.latin", "com.android.inputmethod.latin",
}
UNINSTALL_BLOCKED = BLOCKED | {"com.android.launcher3", "com.google.android.apps.nexuslauncher"}
PKG_RE = re.compile(r"^[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)+$")

def adb(*args, timeout=15, binary=False):
    p = subprocess.run([ADB, *map(str, args)], stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, timeout=timeout)
    out = p.stdout if binary else p.stdout.decode("utf-8", "replace")
    err = p.stderr.decode("utf-8", "replace")
    if p.returncode:
        raise RuntimeError((err or str(out))[-1200:])
    return out

def status():
    # Fail loudly when the emulator is not attached instead of presenting
    # empty properties as if a device were connected.
    state = adb("get-state", timeout=8).strip()
    if state != "device":
        raise RuntimeError(f"Android emulator is not ready (ADB state: {state or 'no device'}).")
    def shell(*args):
        try: return adb("shell", *args).strip()
        except Exception: return ""
    battery = shell("dumpsys", "battery")
    level = re.search(r"level:\s*(\d+)", battery)
    status_code = re.search(r"status:\s*(\d+)", battery)
    wifi = shell("cmd", "wifi", "status")
    airplane = shell("settings", "get", "global", "airplane_mode_on")
    mobile = shell("settings", "get", "global", "mobile_data")
    model = shell("getprop", "ro.product.model")
    android = shell("getprop", "ro.build.version.release")
    return {
        "model": model or "Android emulator", "android": android,
        "battery": int(level.group(1)) if level else None,
        "batteryStatus": int(status_code.group(1)) if status_code else None,
        "wifi": wifi, "airplane": airplane == "1",
        "mobileData": mobile == "1",
        "device": shell("getprop", "sys.boot_completed") == "1",
        "adbState": state,
        "root": shell("id").startswith("uid=0"),
    }

def packages(kind):
    flag = {"system": "-s", "user": "-3", "all": None}.get(kind, "-s")
    args = ["shell", "pm", "list", "packages", "-u"]
    if flag: args.append(flag)
    output = adb(*args)
    installed_args = ["shell", "pm", "list", "packages"]
    if flag: installed_args.append(flag)
    installed_output = adb(*installed_args)
    installed = {line.split(":", 1)[1].strip() for line in installed_output.splitlines()
                 if line.startswith("package:")}
    result = sorted({line.split(":", 1)[1].strip() for line in output.splitlines()
                     if line.startswith("package:")})
    return [{"package": p, "label": p.rsplit(".", 1)[-1].replace("_", " ").title(),
             "installed": p in installed, "protected": p in BLOCKED} for p in result]

def action(data):
    name = data.get("action")
    if name == "wifi":
        adb("shell", "svc", "wifi", "enable" if data.get("enabled") else "disable")
    elif name == "mobile":
        adb("shell", "svc", "data", "enable" if data.get("enabled") else "disable")
    elif name == "wifi_connect":
        ssid = str(data.get("ssid", ""))[:32]
        password = str(data.get("password", ""))[:63]
        if not ssid or any(ord(ch) < 32 for ch in ssid): raise ValueError("Enter a valid Wi-Fi network name")
        security = data.get("security", "wpa2")
        if security not in {"open", "wpa2", "wpa3", "owe"}: raise ValueError("Invalid Wi-Fi security type")
        if security in {"open", "owe"}:
            adb("shell", "cmd wifi connect-network " + shlex.quote(ssid) + " " + security)
        else:
            adb("shell", "cmd wifi connect-network " + shlex.quote(ssid) + " " + security + " " + shlex.quote(password))
    elif name == "wifi_disconnect":
        adb("shell", "cmd", "wifi", "disconnect")
    elif name == "airplane":
        enabled = bool(data.get("enabled"))
        adb("shell", "settings", "put", "global", "airplane_mode_on", "1" if enabled else "0")
        adb("shell", "am", "broadcast", "-a", "android.intent.action.AIRPLANE_MODE",
            "--ez", "state", "true" if enabled else "false")
    elif name == "battery":
        level = int(data.get("level", 100))
        if not 0 <= level <= 100: raise ValueError("Battery level must be 0–100")
        state = data.get("state", "discharging")
        codes = {"charging": "2", "discharging": "3", "full": "5", "not_charging": "4"}
        if state not in codes: raise ValueError("Invalid battery state")
        adb("shell", "dumpsys", "battery", "set", "level", str(level))
        adb("shell", "dumpsys", "battery", "set", "status", codes[state])
        adb("shell", "dumpsys", "battery", "set", "ac", "1" if state == "charging" else "0")
    elif name == "signal":
        strength = int(data.get("strength", 4))
        if not 0 <= strength <= 4: raise ValueError("Signal must be 0–4")
        adb("emu", "gsm", "signal", str([0, 5, 10, 20, 25][strength]), "0")
    elif name == "network_type":
        mode = data.get("mode")
        if mode not in {"lte", "nr", "hspa", "umts", "edge", "gprs"}: raise ValueError("Invalid network type")
        adb("emu", "gsm", "data", mode)
    elif name == "roaming":
        adb("emu", "gsm", "voice", "roaming" if data.get("enabled") else "home")
    elif name == "call":
        number = str(data.get("number", "5550100"))[:24]
        if not re.fullmatch(r"[0-9+*#]{1,24}", number): raise ValueError("Invalid phone number")
        adb("emu", "gsm", "call", number)
    elif name == "end_call":
        number = str(data.get("number", "5550100"))[:24]
        if not re.fullmatch(r"[0-9+*#]{1,24}", number): raise ValueError("Invalid phone number")
        adb("emu", "gsm", "cancel", number)
    elif name == "sms":
        number = str(data.get("number", "5550100"))[:24]
        message = str(data.get("message", "Hello from your Android VM!"))[:300].replace(chr(13), " ").replace(chr(10), " ")
        if not re.fullmatch(r"[0-9+*#]{1,24}", number): raise ValueError("Invalid phone number")
        adb("emu", "sms", "send", number, message)
    elif name == "notification":
        title = str(data.get("title", "VM Control Center"))[:80]
        message = str(data.get("message", "Hello from your VM!"))[:300]
        adb("shell", "cmd notification post -t " + shlex.quote(title) + " vm-control " + shlex.quote(message))
    elif name == "key":
        keys = {"home": "KEYCODE_HOME", "back": "KEYCODE_BACK", "recent": "KEYCODE_APP_SWITCH",
                "power": "KEYCODE_POWER", "volume_up": "KEYCODE_VOLUME_UP",
                "volume_down": "KEYCODE_VOLUME_DOWN", "mute": "KEYCODE_VOLUME_MUTE"}
        key = data.get("key")
        if key not in keys: raise ValueError("Unsupported key")
        adb("shell", "input", "keyevent", keys[key])
    elif name == "brightness":
        value = int(data.get("value", 128))
        if not 0 <= value <= 255: raise ValueError("Brightness must be 0–255")
        adb("shell", "settings", "put", "system", "screen_brightness", str(value))
    elif name == "rotation":
        value = int(data.get("value", 0))
        if value not in (0, 1, 2, 3): raise ValueError("Invalid rotation")
        adb("shell", "settings", "put", "system", "accelerometer_rotation", "0")
        adb("shell", "settings", "put", "system", "user_rotation", str(value))
    elif name == "launch":
        package = str(data.get("package", ""))
        if not PKG_RE.fullmatch(package): raise ValueError("Invalid package name")
        adb("shell", "monkey", "-p", package, "1")
    elif name in {"uninstall", "restore"}:
        package = str(data.get("package", ""))
        if not PKG_RE.fullmatch(package): raise ValueError("Invalid package name")
        if name == "uninstall":
            if package in UNINSTALL_BLOCKED: raise ValueError("This critical Android package is protected from removal")
            # Reversible per-user removal works for system apps too; the system image stays intact.
            result = adb("shell", "pm", "uninstall", "--user", "0", package, timeout=60)
            if "Success" not in result: raise RuntimeError(result.strip() or "Package Manager did not confirm removal")
        else:
            adb("shell", "cmd", "package", "install-existing", "--user", "0", package, timeout=45)
    elif name == "force_stop":
        package = str(data.get("package", ""))
        if not PKG_RE.fullmatch(package): raise ValueError("Invalid package name")
        if package in {"android", "com.android.systemui", "com.android.settings", "com.android.phone", "com.android.server.telecom"}: raise ValueError("This core Android service cannot be force-stopped from the panel")
        # Launchers are intentionally allowed; Android may automatically restart them.
        adb("shell", "am", "force-stop", package)
    elif name == "reboot":
        adb("shell", "reboot")
    elif name == "reset_battery":
        adb("shell", "dumpsys", "battery", "reset")
    else:
        raise ValueError("Unknown action")
    return {"ok": True, "action": name}

class Handler(BaseHTTPRequestHandler):
    server_version = "AndroidVMControl/1.0"
    def log_message(self, fmt, *args): print("[control-api] " + (fmt % args), flush=True)
    def send_json(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store"); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        try:
            path = urlparse(self.path)
            if path.path == "/api/status": self.send_json(200, status())
            elif path.path == "/api/apps":
                kind = parse_qs(path.query).get("kind", ["system"])[0]
                self.send_json(200, {"apps": packages(kind)})
            elif path.path == "/api/logs":
                logs = adb("logcat", "-d", "-t", "250", "*:E", timeout=20)
                self.send_json(200, {"logs": logs[-18000:]})
            elif path.path == "/api/processes":
                processes = adb("shell", "ps", "-A", timeout=15)
                self.send_json(200, {"processes": processes[-18000:]})
            elif path.path == "/api/screenshot":
                shot = adb("exec-out", "screencap", "-p", binary=True, timeout=20)
                self.send_json(200, {"image": base64.b64encode(shot).decode("ascii")})
            elif path.path == "/health": self.send_json(200, {"ok": True})
            elif path.path == "/" or path.path == "/index.html":
                with open(os.path.join(os.path.dirname(__file__), "index.html"), "rb") as f: body=f.read()
                self.send_response(200); self.send_header("Content-Type","text/html; charset=utf-8")
                self.send_header("Content-Length",str(len(body))); self.end_headers(); self.wfile.write(body)
            else: self.send_json(404, {"error":"Not found"})
        except Exception as e: self.send_json(500, {"error":str(e)})
    def do_POST(self):
        try:
            if urlparse(self.path).path != "/api/action": return self.send_json(404, {"error":"Not found"})
            length = int(self.headers.get("Content-Length", "0"))
            if length > 8192: return self.send_json(413, {"error":"Request too large"})
            data = json.loads(self.rfile.read(length) or b"{}")
            self.send_json(200, action(data))
        except (ValueError, json.JSONDecodeError) as e: self.send_json(400, {"error":str(e)})
        except Exception as e: self.send_json(500, {"error":str(e)})

if __name__ == "__main__":
    print("PUBLIC Android control API listening on 127.0.0.1:8765; allowlisted actions only.", flush=True)
    ThreadingHTTPServer(("127.0.0.1", 8765), Handler).serve_forever()
