#!/usr/bin/env python3
"""Android 14 Web VM Control Server.

Provides a web UI and JSON API to configure RAM/CPU/resolution/graphics,
install QEMU & VNC dependencies, install Android 14 SDK, boot the emulator,
and stream live progress + debug logs to both the browser and workflow logs.
"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import re
import shutil
import socket
import subprocess
import threading
import time
import urllib.request
from urllib.parse import parse_qs, urlparse

HOST = "127.0.0.1"
PORT = int(os.environ.get("WEB_VM_PORT", "8090"))
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
INDEX_PATH = os.path.join(BASE_DIR, "index.html")
LOG_FILE = "/tmp/android14-web-vm.log"

VALID_RAM = {"2048", "3072", "4096", "6144", "8192", "12288", "14336"}
VALID_CPU = {"1", "2", "4"}
VALID_RES = {"480x800x240", "720x1280x320", "1080x1920x420", "1344x2992x480"}
VALID_GFX = {"swiftshader_indirect", "auto"}

APT_PACKAGES = [
    "qemu-system-x86",
    "qemu-utils",
    "nginx",
    "xvfb",
    "fluxbox",
    "x11vnc",
    "novnc",
    "websockify",
    "curl",
    "jq",
    "libpulse0",
    "pulseaudio",
    "pulseaudio-utils",
    "libnss3",
    "libxcomposite1",
    "libxcursor1",
    "libxi6",
    "libxtst6",
    "libxrandr2",
    "libxdamage1",
    "libxfixes3",
    "libxkbcommon0",
    "libxkbcommon-x11-0",
    "libdrm2",
    "libgbm1",
    "libxshmfence1",
    "libglu1-mesa",
    "libdbus-1-3",
]

STATE_LOCK = threading.Lock()
STATE = {
    "status": "idle",
    "busy": False,
    "progress": 0,
    "stage": "Ready — configure resources and install dependencies",
    "deps_installed": False,
    "sdk_installed": False,
    "vm_running": False,
    "vnc_ready": False,
    "config": {
        "ram_mb": "6144",
        "cpu_cores": "2",
        "resolution": "720x1280x320",
        "graphics": "swiftshader_indirect",
    },
    "logs": [],
}


def log(msg: str) -> None:
    ts = time.strftime("%H:%M:%S")
    line = f"[{ts}] {msg}"
    with STATE_LOCK:
        STATE["logs"].append(line)
        if len(STATE["logs"]) > 2000:
            STATE["logs"] = STATE["logs"][-1500:]
    print(line, flush=True)
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def set_progress(progress: int, stage: str, status: str | None = None) -> None:
    with STATE_LOCK:
        STATE["progress"] = max(0, min(100, int(progress)))
        STATE["stage"] = stage
        if status is not None:
            STATE["status"] = status


def find_sdkmanager() -> str | None:
    sdk_root = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT") or "/usr/local/lib/android/sdk"
    cmdline_dir = os.path.join(sdk_root, "cmdline-tools")
    if os.path.isdir(cmdline_dir):
        candidates = []
        for root, _dirs, files in os.walk(cmdline_dir):
            if "sdkmanager" in files:
                candidates.append(os.path.join(root, "sdkmanager"))
        if candidates:
            candidates.sort()
            return candidates[-1]
    return shutil.which("sdkmanager")


def find_sdk_root() -> str:
    return os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT") or "/usr/local/lib/android/sdk"


def detect_environment() -> dict:
    deps_ok = all(shutil.which(cmd) is not None for cmd in ("qemu-system-x86_64", "Xvfb", "x11vnc", "websockify"))
    sdk_root = find_sdk_root()
    sys_img = os.path.join(sdk_root, "system-images", "android-34", "google_apis_playstore", "x86_64")
    sdk_ok = os.path.isdir(sys_img) and (shutil.which("emulator") is not None or os.path.isfile(os.path.join(sdk_root, "emulator", "emulator")))
    with STATE_LOCK:
        if deps_ok:
            STATE["deps_installed"] = True
        if sdk_ok:
            STATE["sdk_installed"] = True
        emu_pid = "/tmp/emulator.pid"
        if os.path.isfile(emu_pid):
            try:
                pid = int(open(emu_pid).read().strip())
                os.kill(pid, 0)
                STATE["vm_running"] = True
            except Exception:
                STATE["vm_running"] = False
                STATE["vnc_ready"] = False
    cpu_count = os.cpu_count() or 1
    ram_gb = 0.0
    try:
        with open("/proc/meminfo", "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    kb = int(line.split()[1])
                    ram_gb = round(kb / 1048576.0, 1)
                    break
    except OSError:
        pass
    return {
        "cpu_count": cpu_count,
        "ram_gb": ram_gb,
        "kvm_available": os.path.exists("/dev/kvm"),
    }


def run_streamed(cmd: str, env: dict | None = None, on_line=None) -> int:
    log(f"$ {cmd}")
    proc = subprocess.Popen(
        ["bash", "-lc", cmd],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        env=env,
    )
    assert proc.stdout is not None
    for raw_line in proc.stdout:
        line = raw_line.rstrip("\r\n")
        if line:
            log(line)
            if on_line:
                on_line(line)
    return proc.wait()


def spawn_daemon(args: list[str], log_path: str, pid_path: str, env: dict) -> subprocess.Popen:
    log(f"Starting daemon: {' '.join(args)}")
    lf = open(log_path, "w", encoding="utf-8")
    proc = subprocess.Popen(
        args,
        stdin=subprocess.DEVNULL,
        stdout=lf,
        stderr=subprocess.STDOUT,
        env=env,
        start_new_session=True,
    )
    with open(pid_path, "w", encoding="utf-8") as pf:
        pf.write(str(proc.pid))
    return proc


def wait_for_tcp(host: str, port: int, timeout_s: int = 15) -> bool:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            with socket.create_connection((host, port), timeout=1):
                return True
        except OSError:
            time.sleep(0.5)
    return False


def find_novnc_dir() -> str | None:
    for root, _dirs, files in os.walk("/usr/share"):
        if "vnc.html" in files:
            return root
    return None


def task_install_deps() -> None:
    try:
        set_progress(5, "Updating APT package lists...", "installing-deps")
        rc = run_streamed("sudo apt-get update")
        if rc != 0:
            raise RuntimeError(f"apt-get update failed with exit code {rc}")

        set_progress(20, "Installing QEMU, Xvfb, x11vnc, noVNC, and PulseAudio...")
        pkg_str = " ".join(APT_PACKAGES)
        installed_count = 0

        def on_apt_line(line: str) -> None:
            nonlocal installed_count
            if line.startswith(("Get:", "Unpacking ", "Setting up ")):
                installed_count += 1
                pct = min(90, 20 + int(installed_count * 1.1))
                set_progress(pct, f"Installing QEMU & VNC packages... ({pct}%)")

        rc = run_streamed(
            f"sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -o APT::Keep-Downloaded-Packages=true {pkg_str}",
            on_line=on_apt_line,
        )
        if rc != 0:
            raise RuntimeError(f"apt-get install failed with exit code {rc}")

        set_progress(95, "Cleaning APT lock/partial directory for cache...")
        run_streamed("sudo rm -rf /var/cache/apt/archives/partial /var/cache/apt/archives/lock")
        run_streamed("qemu-system-x86_64 --version")

        with STATE_LOCK:
            STATE["deps_installed"] = True
        set_progress(100, "QEMU and VNC dependencies installed", "idle")
        log("QEMU and VNC dependencies installed successfully.")
    except Exception as exc:
        log(f"ERROR installing dependencies: {exc}")
        set_progress(0, f"Error: {exc}", "error")
    finally:
        with STATE_LOCK:
            STATE["busy"] = False


def task_install_sdk() -> None:
    try:
        set_progress(5, "Locating Android SDK command-line tools...", "installing-sdk")
        sdk_root = find_sdk_root()
        sdkmanager = find_sdkmanager()
        if not sdkmanager:
            raise RuntimeError(f"sdkmanager not found under {sdk_root}")
        log(f"Using sdkmanager: {sdkmanager}")

        env = os.environ.copy()
        env["ANDROID_HOME"] = sdk_root
        env["ANDROID_SDK_ROOT"] = sdk_root
        tools_dir = os.path.dirname(sdkmanager)
        env["PATH"] = f"{tools_dir}:{sdk_root}/platform-tools:{sdk_root}/emulator:{env.get('PATH', '')}"

        set_progress(15, "Accepting Android SDK licenses...", "installing-sdk")
        rc = run_streamed(f'yes | "{sdkmanager}" --licenses >/dev/null || true', env=env)
        if rc != 0:
            log(f"License acceptance returned {rc}, continuing to install...")

        set_progress(25, "Downloading & installing Android 14 SDK + system image...", "installing-sdk")

        def on_sdk_line(line: str) -> None:
            m = re.search(r"(\d{1,3})%", line)
            if m:
                pct = int(m.group(1))
                mapped = 25 + int(pct * 0.70)
                set_progress(mapped, f"Installing Android 14 SDK... ({pct}%)")

        rc = run_streamed(
            f'"{sdkmanager}" --install "platform-tools" "emulator" "platforms;android-34" "system-images;android-34;google_apis_playstore;x86_64"',
            env=env,
            on_line=on_sdk_line,
        )
        if rc != 0:
            raise RuntimeError(f"sdkmanager --install failed with exit code {rc}")

        set_progress(96, "Verifying adb and emulator binaries...")
        run_streamed("adb version && emulator -version", env=env)

        with STATE_LOCK:
            STATE["sdk_installed"] = True
        set_progress(100, "Android 14 SDK (API 34) installed", "idle")
        log("Android 14 SDK installation complete.")
    except Exception as exc:
        log(f"ERROR installing Android 14 SDK: {exc}")
        set_progress(0, f"Error: {exc}", "error")
    finally:
        with STATE_LOCK:
            STATE["busy"] = False


def stop_vm_processes() -> None:
    for pidfile in ("/tmp/emulator.pid", "/tmp/websockify.pid", "/tmp/x11vnc.pid", "/tmp/fluxbox.pid", "/tmp/xvfb.pid"):
        if os.path.isfile(pidfile):
            try:
                pid = int(open(pidfile).read().strip())
                os.kill(pid, 15)
                log(f"Sent SIGTERM to {pidfile} (PID {pid})")
            except Exception:
                pass
            try:
                os.remove(pidfile)
            except OSError:
                pass
    run_streamed("pkill -f 'emulator -avd VM_Android14_API34' || true")
    run_streamed("pkill -f 'websockify --web=' || true")
    run_streamed("pkill -f 'x11vnc -display :99' || true")
    run_streamed("pkill -f 'Xvfb :99' || true")
    with STATE_LOCK:
        STATE["vm_running"] = False
        STATE["vnc_ready"] = False


def task_start_vm() -> None:
    try:
        with STATE_LOCK:
            cfg = dict(STATE["config"])
        ram_mb = cfg["ram_mb"]
        cpu_cores = cfg["cpu_cores"]
        resolution = cfg["resolution"]
        graphics = cfg["graphics"]
        width, height, density = resolution.split("x")

        sdk_root = find_sdk_root()
        sdkmanager = find_sdkmanager()
        tools_dir = os.path.dirname(sdkmanager) if sdkmanager else f"{sdk_root}/cmdline-tools/latest/bin"
        env = os.environ.copy()
        env["ANDROID_HOME"] = sdk_root
        env["ANDROID_SDK_ROOT"] = sdk_root
        env["ANDROID_USER_HOME"] = os.path.expanduser("~/.android")
        env["ANDROID_AVD_HOME"] = os.path.expanduser("~/.android/avd")
        env["PATH"] = f"{tools_dir}:{sdk_root}/platform-tools:{sdk_root}/emulator:{env.get('PATH', '')}"

        set_progress(10, "Stopping any previous VM session...", "booting")
        stop_vm_processes()

        set_progress(20, "Starting PulseAudio virtual sink & checking KVM...")
        audio_cmd = """
set -euo pipefail
pulseaudio --start --exit-idle-time=-1 --log-target=file:/tmp/pulseaudio.log || true
if command -v pactl >/dev/null 2>&1; then
  if ! pactl list short sinks | awk '$2 == "vm_audio" { found=1 } END { exit !found }'; then
    pactl load-module module-null-sink sink_name=vm_audio sink_properties=device.description=VM_Audio >/tmp/vm-audio-module.id || true
  fi
  pactl set-default-sink vm_audio || true
fi
if [[ -e /dev/kvm ]]; then
  sudo chmod 0666 /dev/kvm || true
  echo "KVM acceleration available: $(ls -l /dev/kvm)"
else
  echo "WARNING: /dev/kvm not found; falling back to software/auto acceleration"
fi
"""
        run_streamed(audio_cmd, env=env)
        env["PULSE_SINK"] = "vm_audio"

        set_progress(35, f"Creating Android 14 AVD ({ram_mb} MB RAM, {cpu_cores} cores, {resolution})...")
        avd_cmd = f"""
set -euo pipefail
mkdir -p "$ANDROID_AVD_HOME"
AVD_DIR="$ANDROID_AVD_HOME/VM_Android14_API34.avd"
printf 'no\\n' | avdmanager create avd --name VM_Android14_API34 --package "system-images;android-34;google_apis_playstore;x86_64" --device pixel_2 --path "$AVD_DIR" --force
AVD_CONFIG="$AVD_DIR/config.ini"
cat >> "$AVD_CONFIG" <<EOF
hw.ramSize={ram_mb}
hw.cpu.ncore={cpu_cores}
hw.lcd.width={width}
hw.lcd.height={height}
hw.lcd.density={density}
hw.gpu.enabled=yes
hw.gpu.mode={graphics}
hw.keyboard=yes
disk.dataPartition.size=4G
EOF
grep -E '^(hw.ramSize|hw.cpu.ncore|hw.lcd.width|hw.lcd.height|hw.gpu.mode)=' "$AVD_CONFIG"
"""
        rc = run_streamed(avd_cmd, env=env)
        if rc != 0:
            raise RuntimeError(f"AVD creation failed with exit code {rc}")

        set_progress(50, "Starting Xvfb display, Fluxbox, x11vnc, and noVNC gateway...")
        xvfb_w = int(width) + 320
        xvfb_h = int(height) + 240
        disp_env = env.copy()
        disp_env["DISPLAY"] = ":99"

        xvfb_proc = spawn_daemon(
            ["Xvfb", ":99", "-screen", "0", f"{xvfb_w}x{xvfb_h}x24", "-ac", "+extension", "GLX", "+render", "-noreset"],
            "/tmp/xvfb.log",
            "/tmp/xvfb.pid",
            disp_env,
        )
        time.sleep(2)
        if xvfb_proc.poll() is not None:
            run_streamed("cat /tmp/xvfb.log || true")
            raise RuntimeError(f"Xvfb exited with code {xvfb_proc.returncode}")

        spawn_daemon(["fluxbox"], "/tmp/fluxbox.log", "/tmp/fluxbox.pid", disp_env)
        vnc_proc = spawn_daemon(
            ["x11vnc", "-display", ":99", "-forever", "-shared", "-nopw", "-rfbport", "5900", "-localhost"],
            "/tmp/x11vnc.log",
            "/tmp/x11vnc.pid",
            disp_env,
        )

        if not wait_for_tcp("127.0.0.1", 5900, timeout_s=15):
            run_streamed("cat /tmp/x11vnc.log || true")
            raise RuntimeError(f"x11vnc did not listen on port 5900 (rc={vnc_proc.poll()})")
        log("x11vnc listening on 127.0.0.1:5900")

        novnc_dir = find_novnc_dir()
        if not novnc_dir:
            raise RuntimeError("noVNC vnc.html not found under /usr/share")
        ws_proc = spawn_daemon(
            ["websockify", f"--web={novnc_dir}", "6080", "127.0.0.1:5900"],
            "/tmp/websockify.log",
            "/tmp/websockify.pid",
            disp_env,
        )

        novnc_ok = False
        for _ in range(20):
            if ws_proc.poll() is not None:
                run_streamed("cat /tmp/websockify.log || true")
                raise RuntimeError(f"websockify exited with code {ws_proc.returncode}")
            try:
                with urllib.request.urlopen("http://127.0.0.1:6080/vnc.html", timeout=2) as resp:
                    if resp.status == 200:
                        novnc_ok = True
                        break
            except Exception:
                time.sleep(1)

        if not novnc_ok:
            run_streamed("cat /tmp/websockify.log || true")
            raise RuntimeError("noVNC did not respond on port 6080 within 20s")

        log("noVNC + websockify ready on 127.0.0.1:6080 -> 127.0.0.1:5900")
        with STATE_LOCK:
            STATE["vnc_ready"] = True

        set_progress(60, "Launching Android 14 emulator...")
        accel_flag = "on" if os.path.exists("/dev/kvm") else "auto"
        emu_launch = f"""
set -euo pipefail
export DISPLAY=:99
adb start-server
emulator -avd VM_Android14_API34 -accel {accel_flag} -gpu "{graphics}" -no-boot-anim -no-snapshot -no-metrics -memory "{ram_mb}" -cores "{cpu_cores}" -skin "{width}x{height}" >/tmp/emulator.log 2>&1 &
echo $! >/tmp/emulator.pid
echo "Emulator started with PID $(cat /tmp/emulator.pid)"
"""
        rc = run_streamed(emu_launch, env=env)
        if rc != 0:
            raise RuntimeError("Failed to launch emulator process")

        set_progress(68, "Waiting for ADB device connection...")
        rc = run_streamed("timeout 180 adb wait-for-device", env=env)
        if rc != 0:
            run_streamed("tail -100 /tmp/emulator.log || true", env=env)
            raise RuntimeError("ADB did not detect emulator within 3 minutes")

        set_progress(75, "Booting Android 14 OS (waiting for sys.boot_completed=1)...")
        booted = False
        for attempt in range(1, 301):
            if os.path.isfile("/tmp/emulator.pid"):
                pid = int(open("/tmp/emulator.pid").read().strip())
                try:
                    os.kill(pid, 0)
                except OSError:
                    run_streamed("tail -120 /tmp/emulator.log || true", env=env)
                    raise RuntimeError("Emulator process exited during boot")
            out = subprocess.run(["adb", "shell", "getprop", "sys.boot_completed"], env=env, capture_output=True, text=True)
            if out.stdout.strip() == "1":
                booted = True
                break
            pct = min(98, 75 + int(attempt * 0.25))
            set_progress(pct, f"Booting Android 14 OS... ({attempt * 2}s)")
            if attempt % 5 == 0:
                log(f"Waiting for Android 14 boot completion... ({attempt * 2}s)")
            time.sleep(2)

        if not booted:
            run_streamed("tail -120 /tmp/emulator.log || true", env=env)
            raise RuntimeError("Android 14 did not finish booting in 10 minutes")

        run_streamed("adb shell settings put system accelerometer_rotation 0 || true", env=env)
        with STATE_LOCK:
            STATE["vm_running"] = True
        set_progress(100, "Android 14 VM is booted and live!", "running")
        log("Android 14 VM booted and ready in noVNC viewer.")
    except Exception as exc:
        log(f"ERROR starting VM: {exc}")
        set_progress(0, f"Error: {exc}", "error")
    finally:
        with STATE_LOCK:
            STATE["busy"] = False


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def _send_json(self, code: int, payload: dict) -> None:
        data = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path in ("/", "/index.html"):
            with open(INDEX_PATH, "rb") as f:
                body = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if parsed.path == "/healthz":
            self._send_json(200, {"ok": True})
            return

        if parsed.path == "/api/state":
            env_info = detect_environment()
            qs = parse_qs(parsed.query)
            since = int(qs.get("since", ["0"])[0])
            with STATE_LOCK:
                logs = STATE["logs"]
                total = len(logs)
                slice_logs = logs[since:] if since <= total else logs
                payload = {
                    "status": STATE["status"],
                    "busy": STATE["busy"],
                    "progress": STATE["progress"],
                    "stage": STATE["stage"],
                    "deps_installed": STATE["deps_installed"],
                    "sdk_installed": STATE["sdk_installed"],
                    "vm_running": STATE["vm_running"],
                    "vnc_ready": STATE["vnc_ready"],
                    "config": dict(STATE["config"]),
                    "runner": env_info,
                    "log_offset": total,
                    "logs": slice_logs,
                }
            self._send_json(200, payload)
            return

        self.send_error(404, "Not Found")

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/config":
            try:
                body = self._read_json()
                ram = str(body.get("ram_mb", "6144"))
                cpu = str(body.get("cpu_cores", "2"))
                res = str(body.get("resolution", "720x1280x320"))
                gfx = str(body.get("graphics", "swiftshader_indirect"))
                if ram not in VALID_RAM or cpu not in VALID_CPU or res not in VALID_RES or gfx not in VALID_GFX:
                    self._send_json(400, {"error": "Invalid configuration value"})
                    return
                with STATE_LOCK:
                    STATE["config"] = {
                        "ram_mb": ram,
                        "cpu_cores": cpu,
                        "resolution": res,
                        "graphics": gfx,
                    }
                log(f"Updated VM config: RAM={ram}MB, CPU={cpu}, Resolution={res}, Graphics={gfx}")
                self._send_json(200, {"ok": True, "config": STATE["config"]})
            except Exception as exc:
                self._send_json(400, {"error": str(exc)})
            return

        if parsed.path == "/api/clear-logs":
            with STATE_LOCK:
                STATE["logs"] = []
            self._send_json(200, {"ok": True})
            return

        if parsed.path == "/api/stop-vm":
            stop_vm_processes()
            set_progress(0, "VM stopped", "idle")
            self._send_json(200, {"ok": True})
            return

        if parsed.path in ("/api/install-deps", "/api/install-sdk", "/api/start-vm"):
            with STATE_LOCK:
                if STATE["busy"]:
                    self._send_json(409, {"error": "Another task is already running"})
                    return
                STATE["busy"] = True
            target = {
                "/api/install-deps": task_install_deps,
                "/api/install-sdk": task_install_sdk,
                "/api/start-vm": task_start_vm,
            }[parsed.path]
            threading.Thread(target=target, daemon=True).start()
            self._send_json(202, {"ok": True})
            return

        self.send_error(404, "Not Found")


if __name__ == "__main__":
    detect_environment()
    log(f"Android 14 Web VM server listening on http://{HOST}:{PORT}")
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
