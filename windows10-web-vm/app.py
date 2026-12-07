#!/usr/bin/env python3
"""Windows 10 Web VM Control Server.

Provides a web UI and JSON API to configure RAM/CPU/resolution/disk,
install QEMU & VNC dependencies, prepare Windows 10 ISO/QCOW2/autounattend,
boot Windows 10 in QEMU + noVNC, send PowerShell commands via QEMU monitor,
and stream live progress + debug logs to both the browser and workflow logs.
"""

import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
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
LOG_FILE = "/tmp/windows10-web-vm.log"
WORK_DIR = "/tmp/win10-work"
MONITOR_SOCK = "/tmp/win-monitor.sock"

DEFAULT_ISO_URL = (
    "https://software.download.prss.microsoft.com/dbazure/Win10_22H2_English_x64v1.iso"
    "?t=608c9d19-203a-4784-ad76-7c695a8701eb"
    "&P1=1796191010&P2=601&P3=2"
    "&P4=jN3t1rR0uH3d3jJ6H4yV4wZ8uT1w3cE2hN6R8B5yL5P9qD2dW0zB4dJ4nM9wB3N1yB0X0gS5J8qH4kM8cA=="
)

VALID_RAM = {"4096", "6144", "8192", "12288", "14336"}
VALID_CPU = {"1", "2", "4"}
VALID_RES = {"1280x720", "1920x1080"}
VALID_DISK = {"40", "64", "100"}

APT_PACKAGES = [
    "qemu-system-x86",
    "qemu-system-gui",
    "qemu-utils",
    "ovmf",
    "wimtools",
    "genisoimage",
    "novnc",
    "websockify",
    "nginx",
    "curl",
    "socat",
    "pulseaudio",
    "pulseaudio-utils",
]

# QEMU HMP sendkey map for ASCII characters
KEYS = {
    **{c: c for c in "abcdefghijklmnopqrstuvwxyz0123456789"},
    **{c: f"shift-{c.lower()}" for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"},
    " ": "spc",
    "-": "minus",
    "_": "shift-minus",
    "=": "equal",
    "+": "shift-equal",
    "/": "slash",
    "?": "shift-slash",
    "\\": "backslash",
    "|": "shift-backslash",
    ".": "dot",
    ">": "shift-dot",
    ",": "comma",
    "<": "shift-comma",
    ":": "shift-semicolon",
    ";": "semicolon",
    "'": "apostrophe",
    '"': "shift-apostrophe",
    "(": "shift-9",
    ")": "shift-0",
    "[": "bracket_left",
    "{": "shift-bracket_left",
    "]": "bracket_right",
    "}": "shift-bracket_right",
    "!": "shift-1",
    "@": "shift-2",
    "#": "shift-3",
    "$": "shift-4",
    "%": "shift-5",
    "^": "shift-6",
    "&": "shift-7",
    "*": "shift-8",
    "`": "grave_accent",
    "~": "shift-grave_accent",
}

STATE_LOCK = threading.Lock()
STATE = {
    "status": "idle",
    "busy": False,
    "progress": 0,
    "stage": "Ready — configure resources and install QEMU & VNC",
    "deps_installed": False,
    "win_prepared": False,
    "vm_running": False,
    "vnc_ready": False,
    "config": {
        "ram_mb": "14336",
        "cpu_cores": "4",
        "resolution": "1280x720",
        "disk_gb": "64",
        "iso_url": DEFAULT_ISO_URL,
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


def detect_environment() -> dict:
    deps_ok = all(shutil.which(cmd) is not None for cmd in ("qemu-system-x86_64", "qemu-img", "websockify", "genisoimage"))
    disk_ok = os.path.isfile(os.path.join(WORK_DIR, "windows10.qcow2"))
    with STATE_LOCK:
        if deps_ok:
            STATE["deps_installed"] = True
        if disk_ok:
            STATE["win_prepared"] = True
        qemu_pid = "/tmp/win-qemu.pid"
        if os.path.isfile(qemu_pid):
            try:
                pid = int(open(qemu_pid).read().strip())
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
        "monitor_ready": os.path.exists(MONITOR_SOCK),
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


def wait_for_tcp(host: str, port: int, timeout_s: int = 20, proc: subprocess.Popen | None = None) -> bool:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if proc is not None and proc.poll() is not None:
            return False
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

        set_progress(20, "Installing QEMU, OVMF, genisoimage, noVNC, and websockify...")
        pkg_str = " ".join(APT_PACKAGES)
        installed_count = 0

        def on_apt_line(line: str) -> None:
            nonlocal installed_count
            if line.startswith(("Get:", "Unpacking ", "Setting up ")):
                installed_count += 1
                pct = min(90, 20 + int(installed_count * 1.4))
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


def task_prepare_win10() -> None:
    try:
        with STATE_LOCK:
            cfg = dict(STATE["config"])
        iso_url = cfg["iso_url"].strip()
        disk_gb = cfg["disk_gb"]
        if not iso_url.startswith("https://"):
            raise RuntimeError("Windows 10 ISO URL must start with https://")

        os.makedirs(WORK_DIR, exist_ok=True)
        iso_path = os.path.join(WORK_DIR, "windows10.iso")
        qcow_path = os.path.join(WORK_DIR, "windows10.qcow2")
        virtio_path = os.path.join(WORK_DIR, "virtio-win.iso")
        answer_iso = os.path.join(WORK_DIR, "answer.iso")
        answer_dir = os.path.join(WORK_DIR, "answer")
        os.makedirs(answer_dir, exist_ok=True)

        set_progress(10, "Downloading Windows 10 ISO...", "preparing")
        if not os.path.isfile(iso_path) or os.path.getsize(iso_path) < 3_000_000_000:
            rc = run_streamed(f'curl -fL --progress-bar "{iso_url}" -o "{iso_path}"')
            if rc != 0:
                raise RuntimeError("Failed to download Windows 10 ISO")
            if os.path.getsize(iso_path) < 3_000_000_000:
                raise RuntimeError("Downloaded ISO is smaller than 3 GB (likely expired Microsoft link)")
        else:
            log("Reusing existing Windows 10 ISO in /tmp/win10-work/windows10.iso")

        set_progress(55, "Downloading VirtIO Windows drivers ISO...", "preparing")
        if not os.path.isfile(virtio_path):
            rc = run_streamed(
                f'curl -fL "https://fedorapeople.org/groups/virt/virtio-win/direct-downloads/stable-virtio/virtio-win.iso" -o "{virtio_path}"'
            )
            if rc != 0:
                raise RuntimeError("Failed to download virtio-win.iso")

        set_progress(70, "Detecting Windows 10 Pro image index in ISO...", "preparing")
        mnt_dir = "/tmp/win10-mnt"
        detect_cmd = f"""
set -euo pipefail
sudo mkdir -p "{mnt_dir}"
sudo umount "{mnt_dir}" 2>/dev/null || true
sudo mount -o loop,ro "{iso_path}" "{mnt_dir}"
trap 'sudo umount "{mnt_dir}" 2>/dev/null || true' EXIT
WIM="$(find "{mnt_dir}/sources" -maxdepth 1 -type f \\( -iname 'install.wim' -o -iname 'install.esd' \\) | head -n 1 || true)"
[[ -n "$WIM" ]] || {{ echo "install.wim/esd not found in {mnt_dir}/sources"; ls -la "{mnt_dir}/sources" || true; exit 1; }}
wiminfo "$WIM" > /tmp/wiminfo.txt
IDX="$(awk '
  /^Index:/ {{ idx=$2 }}
  /^Name:/ && tolower($0) ~ /windows 10 pro$/ {{ print idx; exit }}
' /tmp/wiminfo.txt || true)"
echo "${{IDX:-6}}" > "{WORK_DIR}/wim_index.txt"
echo "Selected WIM index: $(cat "{WORK_DIR}/wim_index.txt")"
"""
        rc = run_streamed(detect_cmd)
        if rc != 0:
            raise RuntimeError("Failed to inspect Windows 10 ISO")

        wim_index = open(os.path.join(WORK_DIR, "wim_index.txt")).read().strip() or "6"

        set_progress(82, f"Creating {disk_gb} GB QCOW2 disk & autounattend.xml...", "preparing")
        autounattend = f"""<?xml version="1.0" encoding="utf-8"?>
<unattend xmlns="urn:schemas-microsoft-com:unattend">
  <settings pass="windowsPE">
    <component name="Microsoft-Windows-International-Core-WinPE" processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS" xmlns:wcm="http://schemas.microsoft.com/WMIConfig/2002/State">
      <SetupUILanguage><UILanguage>en-US</UILanguage></SetupUILanguage>
      <InputLocale>en-US</InputLocale>
      <SystemLocale>en-US</SystemLocale>
      <UILanguage>en-US</UILanguage>
      <UserLocale>en-US</UserLocale>
    </component>
    <component name="Microsoft-Windows-Setup" processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS" xmlns:wcm="http://schemas.microsoft.com/WMIConfig/2002/State">
      <DiskConfiguration>
        <Disk wcm:action="add">
          <DiskID>0</DiskID>
          <WillWipeDisk>true</WillWipeDisk>
          <CreatePartitions>
            <CreatePartition wcm:action="add"><Order>1</Order><Type>Primary</Type><Size>500</Size></CreatePartition>
            <CreatePartition wcm:action="add"><Order>2</Order><Type>Primary</Type><Extend>true</Extend></CreatePartition>
          </CreatePartitions>
          <ModifyPartitions>
            <ModifyPartition wcm:action="add"><Order>1</Order><PartitionID>1</PartitionID><Format>NTFS</Format><Label>System Reserved</Label><Active>true</Active></ModifyPartition>
            <ModifyPartition wcm:action="add"><Order>2</Order><PartitionID>2</PartitionID><Format>NTFS</Format><Label>Windows</Label><Letter>C</Letter></ModifyPartition>
          </ModifyPartitions>
        </Disk>
      </DiskConfiguration>
      <ImageInstall>
        <OSImage>
          <InstallFrom>
            <MetaData wcm:action="add">
              <Key>/IMAGE/INDEX</Key>
              <Value>{wim_index}</Value>
            </MetaData>
          </InstallFrom>
          <InstallTo><DiskID>0</DiskID><PartitionID>2</PartitionID></InstallTo>
        </OSImage>
      </ImageInstall>
      <UserData>
        <AcceptEula>true</AcceptEula>
        <FullName>CloudUser</FullName>
        <Organization>CloudVM</Organization>
      </UserData>
    </component>
  </settings>
  <settings pass="specialize">
    <component name="Microsoft-Windows-Shell-Setup" processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS">
      <ComputerName>WIN10-CLOUD</ComputerName>
      <TimeZone>UTC</TimeZone>
    </component>
  </settings>
  <settings pass="oobeSystem">
    <component name="Microsoft-Windows-International-Core" processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS">
      <InputLocale>en-US</InputLocale>
      <SystemLocale>en-US</SystemLocale>
      <UILanguage>en-US</UILanguage>
      <UserLocale>en-US</UserLocale>
    </component>
    <component name="Microsoft-Windows-Shell-Setup" processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS" xmlns:wcm="http://schemas.microsoft.com/WMIConfig/2002/State">
      <OOBE>
        <HideEULAPage>true</HideEULAPage>
        <HideLocalAccountScreen>true</HideLocalAccountScreen>
        <HideOEMRegistrationScreen>true</HideOEMRegistrationScreen>
        <HideOnlineAccountScreens>true</HideOnlineAccountScreens>
        <HideWirelessSetupInOOBE>true</HideWirelessSetupInOOBE>
        <NetworkLocation>Work</NetworkLocation>
        <ProtectYourPC>3</ProtectYourPC>
      </OOBE>
      <UserAccounts>
        <LocalAccounts>
          <LocalAccount wcm:action="add">
            <Password><Value></Value><PlainText>true</PlainText></Password>
            <Description>Cloud VM User</Description>
            <DisplayName>CloudUser</DisplayName>
            <Group>Administrators</Group>
            <Name>CloudUser</Name>
          </LocalAccount>
        </LocalAccounts>
      </UserAccounts>
      <AutoLogon>
        <Password><Value></Value><PlainText>true</PlainText></Password>
        <Enabled>true</Enabled>
        <LogonCount>999</LogonCount>
        <Username>CloudUser</Username>
      </AutoLogon>
    </component>
  </settings>
</unattend>
"""
        with open(os.path.join(answer_dir, "autounattend.xml"), "w", encoding="utf-8") as f:
            f.write(autounattend)

        rc = run_streamed(f'genisoimage -J -r -o "{answer_iso}" "{answer_dir}"')
        if rc != 0:
            raise RuntimeError("genisoimage failed to build answer.iso")

        if not os.path.isfile(qcow_path):
            rc = run_streamed(f'qemu-img create -f qcow2 "{qcow_path}" "{disk_gb}G"')
            if rc != 0:
                raise RuntimeError("qemu-img create failed")

        with STATE_LOCK:
            STATE["win_prepared"] = True
        set_progress(100, "Windows 10 disk & unattended media ready", "idle")
        log("Windows 10 disk and unattended ISO prepared.")
    except Exception as exc:
        log(f"ERROR preparing Windows 10: {exc}")
        set_progress(0, f"Error: {exc}", "error")
    finally:
        with STATE_LOCK:
            STATE["busy"] = False


def stop_vm_processes() -> None:
    for pidfile in ("/tmp/win-qemu.pid", "/tmp/websockify.pid"):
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
    run_streamed("pkill -f 'qemu-system-x86_64' || true")
    run_streamed("pkill -f 'websockify --web=' || true")
    if os.path.exists(MONITOR_SOCK):
        try:
            os.remove(MONITOR_SOCK)
        except OSError:
            pass
    with STATE_LOCK:
        STATE["vm_running"] = False
        STATE["vnc_ready"] = False


def task_start_vm() -> None:
    try:
        with STATE_LOCK:
            cfg = dict(STATE["config"])
        ram_mb = cfg["ram_mb"]
        cpu_cores = cfg["cpu_cores"]

        qcow_path = os.path.join(WORK_DIR, "windows10.qcow2")
        iso_path = os.path.join(WORK_DIR, "windows10.iso")
        answer_iso = os.path.join(WORK_DIR, "answer.iso")
        virtio_path = os.path.join(WORK_DIR, "virtio-win.iso")

        if not os.path.isfile(qcow_path):
            raise RuntimeError("Windows 10 disk not prepared yet. Click '2. Prepare Windows 10' first.")

        set_progress(15, "Stopping any previous QEMU session...", "booting")
        stop_vm_processes()

        set_progress(30, "Configuring KVM & PulseAudio...")
        run_streamed("if [[ -e /dev/kvm ]]; then sudo chmod 0666 /dev/kvm || true; fi")
        run_streamed("pulseaudio --start --exit-idle-time=-1 --log-target=file:/tmp/pulseaudio.log || true")

        set_progress(50, f"Launching Windows 10 QEMU VM ({ram_mb} MB RAM, {cpu_cores} cores)...")
        qemu_args = [
            "qemu-system-x86_64",
            "-m", ram_mb,
            "-smp", cpu_cores,
            "-cpu", "host" if os.path.exists("/dev/kvm") else "qemu64",
            "-machine", "type=pc,accel=kvm" if os.path.exists("/dev/kvm") else "type=pc",
            "-drive", f"file={qcow_path},format=qcow2,if=ide,index=0",
            "-boot", "order=cd,menu=on",
            "-vga", "std",
            "-vnc", "127.0.0.1:0",
            "-monitor", f"unix:{MONITOR_SOCK},server,nowait",
            "-device", "qemu-xhci",
            "-device", "usb-tablet",
            "-netdev", "user,id=net0",
            "-device", "e1000,netdev=net0",
        ]
        if os.path.isfile(iso_path):
            qemu_args.extend(["-drive", f"file={iso_path},if=ide,media=cdrom,index=1"])
        if os.path.isfile(answer_iso):
            qemu_args.extend(["-drive", f"file={answer_iso},if=ide,media=cdrom,index=2"])
        if os.path.isfile(virtio_path):
            qemu_args.extend(["-drive", f"file={virtio_path},if=ide,media=cdrom,index=3"])

        qemu_proc = spawn_daemon(qemu_args, "/tmp/win-qemu.log", "/tmp/win-qemu.pid", os.environ.copy())

        if not wait_for_tcp("127.0.0.1", 5900, timeout_s=20, proc=qemu_proc):
            run_streamed("cat /tmp/win-qemu.log || true")
            raise RuntimeError(f"QEMU VNC did not listen on port 5900 (rc={qemu_proc.poll()})")
        log("QEMU VNC listening on 127.0.0.1:5900")

        set_progress(75, "Starting noVNC + websockify gateway on port 6080...")
        novnc_dir = find_novnc_dir()
        if not novnc_dir:
            raise RuntimeError("noVNC vnc.html not found under /usr/share")
        ws_proc = spawn_daemon(
            ["websockify", f"--web={novnc_dir}", "6080", "127.0.0.1:5900"],
            "/tmp/websockify.log",
            "/tmp/websockify.pid",
            os.environ.copy(),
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
            raise RuntimeError("noVNC did not respond on port 6080")

        with STATE_LOCK:
            STATE["vnc_ready"] = True
            STATE["vm_running"] = True

        set_progress(100, "Windows 10 VM is live in noVNC!", "running")
        log("Windows 10 QEMU VM and noVNC viewer are live.")
    except Exception as exc:
        log(f"ERROR starting Windows 10 VM: {exc}")
        set_progress(0, f"Error: {exc}", "error")
    finally:
        with STATE_LOCK:
            STATE["busy"] = False


def _read_monitor_prompt(sock: socket.socket, timeout: float = 8.0) -> str:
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
    return b"".join(chunks).decode("utf-8", "replace")


def _monitor_command(sock: socket.socket, command: str) -> str:
    sock.sendall((command + "\n").encode("ascii"))
    return _read_monitor_prompt(sock)


def send_powershell_command(command: str) -> str:
    if not isinstance(command, str) or not command.strip():
        raise ValueError("PowerShell command cannot be empty.")
    if len(command) > 1000:
        raise ValueError("PowerShell command is too long (max 1000 chars).")
    if not os.path.exists(MONITOR_SOCK):
        raise RuntimeError("QEMU monitor socket (/tmp/win-monitor.sock) is not available. Start the Windows 10 VM first.")

    encoded = base64.b64encode(command.encode("utf-16le")).decode("ascii")
    launch = f"powershell.exe -NoLogo -NoProfile -NoExit -EncodedCommand {encoded}"

    keys = []
    for ch in launch:
        key = KEYS.get(ch)
        if not key:
            raise ValueError(f"Unsupported character in encoded launch string: {ch!r}")
        keys.append(key)

    log(f"Sending PowerShell via QEMU monitor: {command}")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(8)
        sock.connect(MONITOR_SOCK)
        _read_monitor_prompt(sock)
        _monitor_command(sock, "sendkey meta-r")
        time.sleep(0.6)
        for key in keys:
            _monitor_command(sock, f"sendkey {key}")
            time.sleep(0.018)
        time.sleep(0.15)
        _monitor_command(sock, "sendkey ret")

    return "PowerShell command sent to Windows 10 (Win+R). Check the VM screen for output."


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
        return json.loads(self.rfile.read(length).decode("utf-8"))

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
                    "win_prepared": STATE["win_prepared"],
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
                ram = str(body.get("ram_mb", "14336"))
                cpu = str(body.get("cpu_cores", "4"))
                res = str(body.get("resolution", "1280x720"))
                disk = str(body.get("disk_gb", "64"))
                iso_url = str(body.get("iso_url", DEFAULT_ISO_URL)).strip()
                if ram not in VALID_RAM or cpu not in VALID_CPU or res not in VALID_RES or disk not in VALID_DISK:
                    self._send_json(400, {"error": "Invalid configuration value"})
                    return
                with STATE_LOCK:
                    STATE["config"] = {
                        "ram_mb": ram,
                        "cpu_cores": cpu,
                        "resolution": res,
                        "disk_gb": disk,
                        "iso_url": iso_url,
                    }
                log(f"Updated Windows 10 config: RAM={ram}MB, CPU={cpu}, Res={res}, Disk={disk}GB")
                self._send_json(200, {"ok": True, "config": STATE["config"]})
            except Exception as exc:
                self._send_json(400, {"error": str(exc)})
            return

        if parsed.path == "/api/powershell":
            try:
                body = self._read_json()
                cmd = str(body.get("command", ""))
                msg = send_powershell_command(cmd)
                self._send_json(200, {"ok": True, "message": msg})
            except Exception as exc:
                log(f"PowerShell bridge error: {exc}")
                self._send_json(400, {"error": str(exc)})
            return

        if parsed.path == "/api/clear-logs":
            with STATE_LOCK:
                STATE["logs"] = []
            self._send_json(200, {"ok": True})
            return

        if parsed.path == "/api/stop-vm":
            stop_vm_processes()
            set_progress(0, "Windows 10 VM stopped", "idle")
            self._send_json(200, {"ok": True})
            return

        if parsed.path in ("/api/install-deps", "/api/prepare-win10", "/api/start-vm"):
            with STATE_LOCK:
                if STATE["busy"]:
                    self._send_json(409, {"error": "Another task is already running"})
                    return
                STATE["busy"] = True
            target = {
                "/api/install-deps": task_install_deps,
                "/api/prepare-win10": task_prepare_win10,
                "/api/start-vm": task_start_vm,
            }[parsed.path]
            threading.Thread(target=target, daemon=True).start()
            self._send_json(202, {"ok": True})
            return

        self.send_error(404, "Not Found")


if __name__ == "__main__":
    detect_environment()
    log(f"Windows 10 Web VM server listening on http://{HOST}:{PORT}")
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
