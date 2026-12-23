#!/usr/bin/env python3
"""Guard the Windows 10 launcher page and workflow against configuration drift."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_PATH = ROOT / ".github/workflows/windows10-browser-vm.yml"
PAGE_PATH = ROOT / "windows10.html"


ERRORS: list[str] = []


def fail(message: str) -> None:
    """Record a validation error; main() performs the only final exit."""
    if message not in ERRORS:
        ERRORS.append(message)


def input_block(workflow: str, name: str) -> str:
    marker = f"      {name}:\n"
    start = workflow.find(marker)
    if start < 0:
        fail(f"workflow_dispatch input {name!r} is missing")
        return ""
    start += len(marker)
    match = re.search(r"(?m)^      [A-Za-z_][A-Za-z0-9_]*:\s*$", workflow[start:])
    end = start + match.start() if match else len(workflow)
    return workflow[start:end]


def workflow_options(workflow: str, name: str) -> tuple[list[str], str]:
    block = input_block(workflow, name)
    match = re.search(r"(?m)^\s+options:\s*\[([^\]]*)\]", block)
    if not match:
        fail(f"workflow input {name!r} has no inline options list")
        return [], ""
    options = re.findall(r'"([^"]+)"|\'([^\']+)\'', match.group(1))
    values = [double or single for double, single in options]
    default_match = re.search(r"(?m)^\s+default:\s*(.+?)\s*$", block)
    if not default_match:
        fail(f"workflow input {name!r} has no default")
        return values, ""
    default = default_match.group(1).strip().strip('"\'')
    return values, default


def page_radio_values(page: str, name: str) -> tuple[list[str], str]:
    tags = re.findall(r"<input\b[^>]*>", page, flags=re.IGNORECASE)
    values: list[str] = []
    checked: list[str] = []
    for tag in tags:
        name_match = re.search(r'\bname="([^"]+)"', tag)
        value_match = re.search(r'\bvalue="([^"]+)"', tag)
        if name_match and value_match and name_match.group(1) == name:
            values.append(value_match.group(1))
            if re.search(r"\bchecked(?:\s|>|$)", tag):
                checked.append(value_match.group(1))
    if not values:
        fail(f"launcher page has no radio controls for {name!r}")
    if len(checked) != 1:
        fail(f"launcher page must have exactly one checked {name!r} value")
        return values, checked[0] if checked else ""
    return values, checked[0]


def page_checkbox_checked(page: str, element_id: str) -> bool:
    for tag in re.findall(r"<input\b[^>]*>", page, flags=re.IGNORECASE):
        found_id = re.search(r'\bid="([^"]+)"', tag)
        if found_id and found_id.group(1) == element_id:
            return bool(re.search(r"\bchecked(?:\s|>|$)", tag))
    fail(f"launcher page checkbox {element_id!r} is missing")
    return False


def check_choice(workflow: str, page: str, workflow_name: str, page_name: str) -> None:
    allowed, default = workflow_options(workflow, workflow_name)
    page_allowed, page_default = page_radio_values(page, page_name)
    if page_allowed != allowed:
        fail(
            f"{page_name} choices {page_allowed!r} do not match "
            f"workflow {workflow_name} choices {allowed!r}"
        )
    if page_default != default:
        fail(
            f"{page_name} page default {page_default!r} does not match "
            f"workflow default {default!r}"
        )



def validate_generated_disk_xml(workflow: str) -> None:
    """Parse both generated DiskConfiguration templates and validate partition topology."""
    import xml.etree.ElementTree as ET
    wcm = "{http://schemas.microsoft.com/WMIConfig/2002/State}action"
    templates = re.findall(r"DISK_CONFIGURATION='(<DiskConfiguration>.*?</DiskConfiguration>)'", workflow)
    if len(templates) != 2:
        fail(f"expected UEFI and BIOS DiskConfiguration templates; found {len(templates)}")
    expected = ((["EFI", "MSR", "Primary"], ["1", "3"], ["FAT32", "NTFS"], "3"),
                (["Primary", "Primary"], ["1", "2"], ["NTFS", "NTFS"], "2"))
    for index, xml in enumerate(templates):
        mode = "UEFI" if index == 0 else "BIOS"
        try:
            root = ET.fromstring(xml)
        except ET.ParseError as exc:
            fail(f"{mode} DiskConfiguration XML parse error: {exc}")
        root_children = [x.tag for x in root]
        if root_children not in (["Disk"], ["Disk", "WillShowUI"]):
            fail(f"{mode} DiskConfiguration root children are invalid: {root_children}")
        if root.find("WillShowUI") is not None and root.findtext("WillShowUI") != "OnError":
            fail(f"{mode} DiskConfiguration WillShowUI, when present, must be OnError")
        disk = root.find("Disk")
        if disk is None or disk.get(wcm) != "add":
            fail(f"{mode} Disk must have wcm:action='add'")
        if [x.tag for x in disk] != ["DiskID", "WillWipeDisk", "CreatePartitions", "ModifyPartitions"]:
            fail(f"{mode} Disk child order is invalid: {[x.tag for x in disk]}")
        if disk.findtext("DiskID") != "0" or disk.findtext("WillWipeDisk") != "true":
            fail(f"{mode} must target disk 0 and wipe the fresh installation disk")
        create = disk.findall("CreatePartitions/CreatePartition")
        types, ids, formats, install_id = expected[index]
        if [p.findtext("Type") for p in create] != types:
            fail(f"{mode} partition types do not match expected layout")
        if [p.findtext("Order") for p in create] != [str(i) for i in range(1, len(create)+1)]:
            fail(f"{mode} CreatePartition Order values must be sequential")
        for p in create:
            if p.get(wcm) != "add" or [x.tag for x in p][:2] != ["Order", "Type"]:
                fail(f"{mode} CreatePartition action or child order is invalid")
        if index == 0:
            if create[0].findtext("Size") != "100" or create[1].findtext("Size") != "16" or create[2].findtext("Extend") != "true":
                fail("UEFI layout must be 100 MB EFI + 16 MB MSR + extending Windows partition")
        elif create[0].findtext("Size") != "500" or create[1].findtext("Extend") != "true":
            fail("BIOS layout must be 500 MB active system partition + extending Windows partition")
        modify = disk.findall("ModifyPartitions/ModifyPartition")
        if [p.findtext("PartitionID") for p in modify] != ids:
            fail(f"{mode} ModifyPartition IDs must be {ids}")
        if [p.findtext("Order") for p in modify] != [str(i) for i in range(1, len(modify)+1)]:
            fail(f"{mode} ModifyPartition Order values must be sequential")
        for p in modify:
            names = [x.tag for x in p]
            if p.get(wcm) != "add" or names[:2] != ["Order", "PartitionID"] or len(names) != len(set(names)):
                fail(f"{mode} ModifyPartition action/order/duplicate child check failed: {names}")
        if [p.findtext("Format") for p in modify] != formats:
            fail(f"{mode} partition filesystem formats must be {formats}")
        windows = modify[-1]
        if windows.findtext("Label") != "Windows" or windows.findtext("Letter") != "C":
            fail(f"{mode} Windows partition must be labeled Windows and assigned C:")
        if index == 0:
            if modify[0].findtext("Label") != "System" or modify[0].findtext("Format") != "FAT32":
                fail("UEFI partition 1 must be the FAT32 EFI System partition")
            if modify[0].find("Letter") is not None or modify[0].find("Active") is not None:
                fail("UEFI EFI partition must not receive a drive letter or MBR Active flag")
        elif modify[0].findtext("Label") != "System" or modify[0].findtext("Active") != "true":
            fail("BIOS system partition must be labeled System and marked Active")


def validate_runtime_contracts(workflow: str) -> None:
    """Catch cross-step wiring errors before spending runner time on a VM boot."""
    required = {
        "KVM check": "[[ -e /dev/kvm ]]",
        "ISO redirect validation": "EFFECTIVE_ISO_HOST",
        "Pro edition selection": 'image_name == "Windows 10 Pro"',
        "WIM/ESD payload check": "sources/install.wim",
        "1 PB USB disk": "USB_BYTES=1000000000000000",
        "E: snapshot inclusion": "SNAPSHOT_FILES+=(windows10-data.qcow2)",
        "QEMU monitor": "/tmp/win-monitor.sock",
        "public browser URL": "PUBLIC_WINDOWS_URL",
        "control health endpoint": "/health",
        "nginx syntax validation": "sudo nginx -t",
        "desktop OCR": "tesseract /tmp/win-screen.ppm stdout",
        "always-upload diagnostics": "if: always()",
        "host RAM reserve": "reserve_mb = 1024",
        "total runner RAM check": 'line.startswith("MemTotal:")',
    }
    for label, token in required.items():
        if token not in workflow:
            fail(f"missing runtime contract: {label}")
    if "timeout-minutes: 360" not in workflow:
        fail("VM job timeout must be 360 minutes")
    if "timeout --foreground 30m" not in workflow:
        fail("Git snapshot push must have a 30-minute timeout")
    if "curl --fail --location --proto '=https' --proto-redir --proto '=https'" in workflow:
        fail("unexpected malformed curl protocol options")
    if "curl --fail --location --proto '=https' --proto-redir '=https'" not in workflow:
        fail("ISO download must reject HTTP redirects")
    if "REPOSITORY_PRIVATE" not in workflow:
        fail("snapshot storage must branch on repository visibility")
    for name in ("windows10-vm-image-${{ github.run_id }}", "windows10-vm-state", "windows10-vm-diagnostics"):
        if name not in workflow:
            fail(f"missing required Actions artifact: {name}")
    for step in ("Publish compact Windows 10 VM snapshot as a downloadable artifact", "Upload Windows 10 VM state for the next workflow run"):
        match = re.search(r"(?ms)^      - name: " + re.escape(step) + r"\n(.*?)(?=^      - name: |\Z)", workflow)
        if not match or not re.search(r"(?m)^        if: success\(\)\s*$", match.group(1)):
            fail(f"{step} must publish on successful public-repository runs")
    if re.search(r"echo .*WINDOWS_PANEL_TOKEN.*GITHUB_STEP_SUMMARY", workflow):
        fail("Control Center bearer token must never be printed to the public job summary")
    qemu_lines = [line for line in workflow.splitlines() if "QEMU_ARGS=" in line]
    if len(qemu_lines) != 4:
        fail(f"expected four QEMU boot-mode argument assignments, found {len(qemu_lines)}")
    # UEFI boot modes inherit CPU, RAM and the Windows disk from UEFI_ARGS;
    # BIOS modes spell those options out directly in QEMU_ARGS.
    uefi_base = next((line for line in workflow.splitlines() if "UEFI_ARGS=(" in line), "")
    for token in ("-smp", "-m", "-drive", "windows10.qcow2"):
        if token not in uefi_base:
            fail(f"shared UEFI QEMU arguments are missing {token}")
    for index, line in enumerate(qemu_lines, 1):
        # UEFI assignments inherit the OS disk, CPU and RAM from UEFI_ARGS.
        # BIOS assignments contain those arguments inline.
        inherited_uefi = "UEFI_ARGS" in line
        for token in ("AUDIO_ARGS", "netdev=net0"):
            if token not in line:
                fail(f"QEMU boot mode {index} is missing {token}")
        if not inherited_uefi:
            for token in ("-drive", "windows10.qcow2", "-m", "-smp"):
                if token not in line:
                    fail(f"QEMU boot mode {index} is missing {token} (not inherited from UEFI_ARGS)")
    if "MemAvailable:" in workflow:
        fail("RAM allocation must use the runner hard memory limit, not transient MemAvailable")
    if "usb-storage,drive=usbdata,removable=on" not in workflow or "accel=kvm" not in workflow:
        fail("QEMU must attach the USB data disk and use KVM acceleration")
    if "OVMF_CODE_FD" not in workflow or "OVMF_VARS.fd" not in workflow:
        fail("UEFI boot must use OVMF code and persistent NVRAM variables")

def validate_control_center(workflow: str) -> None:
    """Validate the live control API, guest agent and dashboard wiring."""
    helper_path = ROOT / "windows-control-panel/helper.py"
    server_path = ROOT / "windows-control-panel/server.py"
    panel_path = ROOT / "windows-control-panel/index.html"
    agent_path = ROOT / "windows-control-panel/WindowsVmTelemetry.ps1"
    bootstrap_path = ROOT / "windows-control-panel/WindowsVmGuestBootstrap.ps1"
    resolution_path = ROOT / "windows-control-panel/WindowsVmSetResolution.ps1"
    try:
        helper = helper_path.read_text(encoding="utf-8")
        server = server_path.read_text(encoding="utf-8")
        panel = panel_path.read_text(encoding="utf-8")
        agent = agent_path.read_text(encoding="utf-8")
        bootstrap = bootstrap_path.read_text(encoding="utf-8")
        resolution = resolution_path.read_text(encoding="utf-8")
    except Exception as exc:
        fail(f"Control Center source file could not be read: {type(exc).__name__}: {exc}")
        return
    for label, token in {
        "authenticated guest telemetry endpoint": "/api/guest-telemetry",
        "guest agent endpoint": "/api/guest-agent.ps1",
        "guest bootstrap endpoint": "/api/guest-bootstrap/",
        "file upload endpoint": "/api/upload",
        "file download endpoint": "/api/download/",
        "guest file delivery": 'action in ("deliver", "deliver_hostonly")',
        "reliable workstation lock action": "Start-Process -FilePath rundll32.exe -ArgumentList",
        "storage manager endpoint": "/api/storage",
        "diagnostics endpoint": "/api/diagnostics",
        "resolution action": 'action == "resolution"',
        "approved app launcher": "APP_COMMANDS",
        "Settings launcher uses executable path rather than a URI scheme": "C:\\\\Windows\\\\ImmersiveControlPanel\\\\SystemSettings.exe",
        "app launch action": 'action == "app"',
        "QEMU reset action": '"system_reset"',
        "QEMU ISO eject action": '"eject ide1-cd0"',
        "event log": "EVENTS",
        "QEMU disk inspection": "qemu-img",
    }.items():
        if token not in server:
            fail(f"Control Center is missing {label}")
    for label, token in {
        "guest CPU telemetry": "cpu_percent",
        "guest RAM telemetry": "ram_total",
        "guest disk telemetry": "Get-CimInstance Win32_LogicalDisk",
        "telemetry heartbeat": "Start-Sleep -Seconds 15",
    }.items():
        if token not in agent:
            fail(f"Windows guest agent is missing {label}")
    for label, token in {
        "guest agent install": "WindowsVmTelemetry.ps1",
        "startup persistence": "New-ScheduledTaskTrigger -AtStartup",
        "guest agent start": "Start-ScheduledTask",
    }.items():
        if token not in bootstrap:
            fail(f"Windows guest bootstrap is missing {label}")
    if "ChangeDisplaySettings" not in resolution or "EnumDisplaySettings" not in resolution:
        fail("Windows resolution helper must call the native display settings API")
    for label, token in {
        "guest CPU/RAM display": "guestcpu",
        "upload progress": "upload-progress",
        "send-to-Windows action": "deliverFile",
        "hostname-only delivery fallback": "Send (no https://)",
        "hostname-only delivery handler": "deliverFileHostOnly",
        "automatic connection probe": "connectionProbe",
        "storage display": "storage-status",
        "diagnostic download": "windows-vm-diagnostics.json",
        "activity timeline": "refreshEvents",
        "resolution controls": "setResolution",
        "Windows app launcher UI": "Windows App Launcher",
        "app launcher handler": "launchApp(app)",
        "folder sync UI": "Folder Sync to Windows",
        "folder picker": "webkitdirectory",
        "folder sync handler": "syncFolder()",
        "folder sync progress": "sync-progress",
        "folder sync unique destination names": "String(index+1).padStart(4,'0')",
        "folder sync bounded unique filenames": "100-prefix.length-ext.length",
        "folder sync delivers renamed staged files": "name:entry.name",

    }.items():
        if token not in panel:
            fail(f"Control Center dashboard is missing {label}")
    if "WINDOWS_VM_DISK_DIR" not in workflow:
        fail("Control Center disk manager is not pointed at the current VM disk directory")
    if 'python3 -m py_compile "$GITHUB_WORKSPACE/windows-control-panel/server.py" "$GITHUB_WORKSPACE/windows-control-panel/helper.py"' not in workflow:
        fail("Control Center server and helper must be syntax-checked before launch")

    # Verify the actual implementation contracts, not just a few UI labels.
    helper_contracts = {
        "safe filename validation": "def safe_filename(",
        "bounded Content-Length parsing": "def content_length(",
        "bounded JSON object parsing": "def read_json(",
        "thread-safe event recording": "def record_event(",
        "bounded event snapshots": "def event_snapshot(",
        "thread-safe guest state updates": "def set_guest_state(",
        "guest telemetry freshness": "def guest_snapshot(",
        "guest telemetry schema/range validation": "def validate_guest_payload(",
        "bounded diagnostic log reading": "def tail_text(",
        "human-readable byte formatting": "def human_bytes(",
        "event history cap": "MAX_EVENTS = 100",
        "telemetry JSON size policy": "MAX_JSON_BODY = 16 * 1024",
    }
    for label, token in helper_contracts.items():
        if token not in helper:
            fail(f"Control Center helper.py is missing {label}")
    server_contracts = {
        "API bearer authentication": 'self.headers.get("Authorization") == "Bearer " + TOKEN',
        "empty-token startup refusal": 'if not TOKEN: raise SystemExit',
        "helper module integration": "from helper import",
        "thread-safe event integration": "record_event(EVENTS,",
        "guest telemetry schema validation": "validate_guest_payload(read_json",
        "safe upload filename handling": "safe_filename(",
        "bounded JSON request parsing": "read_json(self.rfile",
        "guest telemetry freshness helper": "guest_snapshot(GUEST)",
        "upload size limit": "MAX_UPLOAD = 64 * 1024 * 1024",
        "download path basename protection": 'Path(unquote(path[len("/api/download/"):])).name',
        "QEMU reset command": '"reset": "system_reset"',
        "Ctrl+Alt+Delete command": '"ctrlaltdel": "sendkey ctrl-alt-delete"',
        "ISO eject command": '"eject ide1-cd0"',
        "guest download gateway uses public tunnel": 'os.environ.get("PUBLIC_WINDOWS_URL", "")',
        "guest download URL validation": "parsed_url.scheme != \"https\"",
        "encoded guest download filename": "quote(name, safe=\"\")",
        "guest URL avoids literal colon key": "'https'+[char]58+'//'",
        "guest download authorization": "Authorization='Bearer ",
        "supported resolution allow-list": "(1280, 720), (1920, 1080)",
        "guest monitoring bootstrap": "/api/guest-bootstrap/",
        "guest agent download endpoint": "/api/guest-agent.ps1",
        "storage QEMU block inspection": 'monitor("info block")',
        "virtual disk inspection": '["qemu-img", "info", "--output=json"',
        "diagnostic QEMU log": '"/tmp/win-qemu.log"',
        "diagnostic websockify log": '"/tmp/win-websockify.log"',
        "diagnostic tunnel log": '"/tmp/cloudflared-1.log"',
        "diagnostic Windows setup capture": '"/tmp/win-screen.txt"',
        "upload activity event": '"kind": "upload"',
        "download activity event": '"kind": "download"',
        "command activity event": '"kind": "command"',
        "control activity event": '"kind": "control"',
        "control API bind address": '("0.0.0.0", 8765)',
    }
    for label, token in server_contracts.items():
        if token not in server:
            fail(f"Control Center server is missing or changed {label}")
    upload_handler = server.split('        if path == "/api/upload":', 1)[1].split('        if path != "/api/command":', 1)[0]
    if "target.unlink(missing_ok=True)" in upload_handler:
        fail("failed staged uploads must not delete an existing completed file")
    if 'APP_COMMANDS = ' not in server or '"settings":"ms-settings:"' in server:
        fail("Settings launcher must use the direct SystemSettings.exe path without a colon URI")

    for label, token in {
        "guest CPU sampling": "Win32_Processor",
        "guest OS memory sampling": "Win32_OperatingSystem",
        "guest disk capacity sampling": "Win32_LogicalDisk",
        "guest telemetry bearer token": 'Authorization="Bearer $token"',
        "guest telemetry POST": "-Method Post",
        "guest telemetry interval": "Start-Sleep -Seconds 15",
        "guest telemetry uptime": "LastBootUpTime",
    }.items():
        if token not in agent:
            fail(f"Windows guest telemetry agent is missing {label}")
    for label, token in {
        "guest agent stored under ProgramData": "$env:ProgramData",
        "guest agent startup scheduled task": "New-ScheduledTaskTrigger -AtStartup",
        "guest agent runs as SYSTEM": "-User 'SYSTEM'",
        "guest agent elevated task": "-RunLevel Highest",
        "guest agent immediate launch": "Start-ScheduledTask",
    }.items():
        if token not in bootstrap:
            fail(f"Windows guest bootstrap is missing {label}")
    for label, token in {
        "resolution width argument": "$Width",
        "resolution height argument": "$Height",
        "native display mode enumeration": "EnumDisplaySettings",
        "native display mode change": "ChangeDisplaySettings",
    }.items():
        if token not in resolution:
            fail(f"Windows resolution helper is missing {label}")
    for label, token in {
        "runner CPU display": "s.cpu_percent",
        "runner RAM display": "s.ram_total-s.ram_available",
        "runner disk display": "s.disk_free",
        "network RX/TX display": "x.rx_bytes",
        "guest CPU display": "s.guest.cpu_percent",
        "guest RAM display": "s.guest.ram_total-s.guest.ram_free",
        "guest uptime display": "s.guest.uptime_seconds",
        "upload progress events": "xhr.upload.onprogress",
        "upload progress percentage": "e.loaded/e.total*100",
        "download request": "fetch('/api/download/'+name",
        "send file to Windows": "action:'deliver',name",
        "automatic connection retry": "reconnectTimer=setTimeout",
        "connection latency display": "API latency",
        "storage endpoint call": "getApi('/api/storage')",
        "diagnostics endpoint call": "getApi('/api/diagnostics')",
        "JSON diagnostics download": "windows-vm-diagnostics.json",
        "activity endpoint call": "getApi('/api/events')",
        "resolution request": "action:'resolution',width,height",
        "high performance power plan": "action('performance')",
        "balanced power plan": "action('balanced')",
        "QEMU reset UI": "action('reset'",
        "Ctrl+Alt+Delete UI": "action('ctrlaltdel')",
        "ISO eject UI": "action('eject'",
        "guest monitoring activation UI": "startGuestMonitor()",
        "telemetry polling": "setInterval(refreshTelemetry,5000)",
        "connection polling": "setInterval(connectionProbe,10000)",
    }.items():
        if token not in panel:
            fail(f"Control Center dashboard is missing or changed {label}")
    if "async async function" in panel:
        fail("Control Center dashboard contains a duplicated async function keyword")
    if panel.count("async function downloadDiagnostics()") != 1:
        fail("Control Center must define exactly one diagnostics download function")
    for label, token in {
        "safe DOM-based staged file rendering": "list.replaceChildren()",
        "filename text rendering": "name.textContent=file.name",
        "file actions use event listeners": "addEventListener('click'",
        "session health badge": "session-indicator",
        "authenticated diagnostic API download": "getApi('/api/diagnostics')",
        "single reconnect retry timer": "reconnectTimer",
        "responsive file list styling": ".file-row",
    }.items():
        if token not in panel:
            fail(f"Control Center dashboard is missing {label}")
    if "innerHTML=j.files.map" in panel:
        fail("Staged filenames must not be interpolated into innerHTML")
    if re.search(r"(?<!async )function\s+refreshEvents\s*\(", panel):
        fail("Activity refresh must be async because it awaits the API")


def main() -> None:
    workflow = WORKFLOW_PATH.read_text(encoding="utf-8")
    # Isolate major validation groups so one malformed section cannot suppress
    # diagnostics from the remaining independent checks.
    for label, validator in (
        ("generated disk XML", validate_generated_disk_xml),
        ("runtime contracts", validate_runtime_contracts),
        ("Control Center", validate_control_center),
    ):
        try:
            validator(workflow)
        except Exception as exc:
            fail(f"{label} validator could not complete: {type(exc).__name__}: {exc}")
    try:
        page = PAGE_PATH.read_text(encoding="utf-8")
    except Exception as exc:
        fail(f"could not read launcher page: {type(exc).__name__}: {exc}")
        page = ""

    for workflow_name, page_name in (
        ("edition", "edition"),
        ("ram_mb", "ram"),
        ("cpu_cores", "cpu"),
        ("resolution", "resolution"),
        ("disk_gb", "disk"),
        ("session_minutes", "session"),
    ):
        try:
            check_choice(workflow, page, workflow_name, page_name)
        except Exception as exc:
            fail(f"{page_name} choice validation could not complete: {type(exc).__name__}: {exc}")

    for workflow_name, page_name in (
        ("touch_controls", "touch"),
        ("fullscreen", "fullscreen"),
        ("fresh_install", "freshInstall"),
    ):
        block = input_block(workflow, workflow_name)
        match = re.search(r"(?m)^\s+default:\s*(true|false)\s*$", block)
        if not match:
            fail(f"workflow boolean input {workflow_name!r} has no true/false default")
            continue
        expected = match.group(1) == "true"
        actual = page_checkbox_checked(page, page_name)
        if actual != expected:
            fail(
                f"{page_name} page checkbox default {actual} does not match "
                f"workflow {workflow_name} default {expected}"
            )

    # Windows Setup rejects an otherwise well-formed answer file when a
    # FirstLogonCommands CommandLine exceeds this documented character limit.
    if "if len(command_line) > 1024:" not in workflow:
        fail("unattend validator no longer checks the 1024-character CommandLine limit")
    if "DATA_DISK_B64" in workflow:
        fail("large inline Base64 data-disk command returned to the answer file")
    if "<NetworkLocation>" in workflow:
        fail("deprecated Windows 10 OOBE NetworkLocation setting must stay removed")
    if "WindowsVmBootstrap.ps1" not in workflow or 'cp "$GITHUB_WORKSPACE/windows-control-panel/WindowsVmBootstrap.ps1" "$WORK/answer/WindowsVmBootstrap.ps1"' not in workflow:
        fail("Windows startup bootstrap script is not staged on the answer ISO")
    if "USB_BYTES=1000000000000000" not in workflow or "SNAPSHOT_FILES+=(windows10-data.qcow2)" not in workflow:
        fail("the sparse 1 PB USB disk must be created and included in persistent snapshots")

    first_logon_lines = [
        line for line in workflow.splitlines()
        if "FIRST_LOGON_COMMANDS=" in line and "<CommandLine>" in line
    ]
    if len(first_logon_lines) != 1:
        fail(f"expected one FirstLogonCommands template, found {len(first_logon_lines)}")
    for line in first_logon_lines:
        command = re.search(r"<CommandLine>(.*?)</CommandLine>", line)
        if not command or len(command.group(1)) > 1024:
            size = len(command.group(1)) if command else 0
            fail(f"FirstLogonCommands template is missing or exceeds 1024 characters ({size})")

    # The Control Center nginx config overwrites the earlier server config.
    if workflow.count("location /audio/ {") != 2:
        fail("both the initial and final nginx configs must retain the /audio/ route")
    qemu_lines = [
        line for line in workflow.splitlines()
        if "QEMU_ARGS=" in line
    ]
    audio_array = '"' + chr(36) + '{AUDIO_ARGS[@]}"'
    if len(qemu_lines) != 4 or any(audio_array not in line for line in qemu_lines):
        fail("all four QEMU boot modes must use the optional audio-device array")
    if "-device ixgbe,netdev=net2" in workflow:
        fail("ixgbe must not be passed unconditionally; some QEMU builds do not provide this model")
    if 'QEMU_DEVICE_HELP="$(qemu-system-x86_64 -device help 2>&1 || true)"' not in workflow:
        fail("Windows 10 launcher must query QEMU's available network device models")
    if 'EXT_NIC_MODEL=ixgbe' not in workflow or 'EXT_NIC_MODEL=e1000e' not in workflow:
        fail("Windows 10 launcher must prefer ixgbe only when available and provide an e1000e fallback")
    if 'virtio-net-pci,netdev=net1' not in workflow or 'device e1000,netdev=net0' not in workflow:
        fail("Windows 10 launcher must retain the VirtIO performance adapter and E1000 compatibility adapter")
    if 'Using the Intel e1000e Gigabit fallback' not in workflow:
        fail("Windows 10 launcher must clearly report when the 10GbE model is unavailable")
    if 'sudo sed -i "s/__AUDIO_ENABLED__/$AUDIO_ENABLED/g; s/__PREFER_FULLSCREEN__/$FULLSCREEN/g" "$NOVNC_WEB_DIR/index.html"' not in workflow:
        fail("noVNC index.html is root-owned via sudo tee and must be updated with sudo sed")
    iso_block = input_block(workflow, "windows_iso_url")
    if "https://software.download.prss.microsoft.com/dbazure/Win10_22H2_English_x64v1.iso" not in iso_block:
        fail("workflow_dispatch must keep the Microsoft Windows 10 22H2 x64 ISO URL as its default")
    if "REPOSITORY_PRIVATE:" not in workflow or "will be published as downloadable Actions artifacts" not in workflow:
        fail("public repositories must announce downloadable Windows VM snapshot artifacts")
    artifact_steps = re.findall(
        r"(?ms)^      - name: (?:Publish compact Windows 10 VM snapshot as a downloadable artifact|Upload Windows 10 VM state for the next workflow run)\n(.*?)(?=^      - name: |\Z)",
        workflow,
    )
    if len(artifact_steps) != 2 or any(
        not re.search(r"(?m)^        if: success\(\)\s*$", step)
        for step in artifact_steps
    ):
        fail("both Windows VM snapshot artifacts must upload on successful public-repository runs")
    if 'gh api --method DELETE "repos/$GITHUB_REPOSITORY/actions/artifacts/$ARTIFACT_ID"' in workflow:
        fail("restored Windows VM artifacts must be retained for public download")
    if "could not parse or process" not in workflow.lower():
        fail("Windows Setup answer-file errors must be detected instead of waiting 45 minutes")

    if ERRORS:
        report = "Windows 10 configuration check found " + str(len(ERRORS)) + " error(s):\n"
        report += "".join(f"  {number}. {message}\n" for number, message in enumerate(ERRORS, 1))
        (ROOT / "errors.txt").write_text(report, encoding="utf-8")
        print(report, file=sys.stderr, end="")
        raise SystemExit(1)  # One final exit after every validation has run.

    (ROOT / "errors.txt").unlink(missing_ok=True)
    print("DEEP CHECK PASSED: launcher parity, generated UEFI/BIOS XML, partition topology and order, answer-file limits, runner capacity, QEMU boot modes, storage restore/snapshots, public artifacts, ISO validation, audio routes, NIC fallback, and service health contracts.")


if __name__ == "__main__":
    main()
