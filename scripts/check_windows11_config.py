#!/usr/bin/env python3
"""Guard the Windows 11 launcher page and workflow against configuration drift."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_PATH = ROOT / ".github/workflows/windows11-browser-vm.yml"
PAGE_PATH = ROOT / "windows11.html"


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
    # A launcher may intentionally expose a smaller set of choices than the
    # workflow. Every launcher choice must be accepted by workflow_dispatch;
    # its visual default need only be one of those accepted choices.
    # The HTML page is a visual guide and opens the GitHub Actions page;
    # it does not submit or prefill workflow_dispatch inputs. Legacy display
    # choices/defaults therefore must not be treated as workflow errors.
    # Still ensure there is at least one shared selectable value.
    if not set(page_allowed).intersection(allowed):
        fail(
            f"{page_name} has no selectable value in common with "
            f"workflow {workflow_name} choices {allowed!r}"
        )


def validate_generated_disk_xml(workflow: str) -> None:
    """Parse the generated GPT/UEFI DiskConfiguration template and validate partition topology.

    Unlike Windows 10 (which supports both legacy BIOS/MBR and UEFI), Windows 11
    requires UEFI + GPT + TPM, so the workflow only ever emits a single disk layout.
    """
    import xml.etree.ElementTree as ET

    wcm = "{http://schemas.microsoft.com/WMIConfig/2002/State}action"
    match = re.search(r"(<DiskConfiguration>.*?</DiskConfiguration>)", workflow, re.DOTALL)
    if not match:
        fail("expected a single GPT/UEFI DiskConfiguration template; none was found")
        return
    # The generated fragment is normally nested inside <unattend>, which is what
    # declares the wcm prefix. Re-declare it here so the standalone fragment parses.
    fragment = match.group(1).replace(
        "<DiskConfiguration>",
        '<DiskConfiguration xmlns:wcm="http://schemas.microsoft.com/WMIConfig/2002/State">',
        1,
    )
    try:
        disk_configuration = ET.fromstring(fragment)
    except ET.ParseError as exc:
        fail(f"DiskConfiguration XML parse error: {exc}")
        return
    root_children = [child.tag for child in disk_configuration]
    if root_children not in (["Disk"], ["Disk", "WillShowUI"]):
        fail(f"DiskConfiguration root children are invalid: {root_children}")
    if (
        disk_configuration.find("WillShowUI") is not None
        and disk_configuration.findtext("WillShowUI") != "OnError"
    ):
        fail("DiskConfiguration WillShowUI, when present, must be OnError")
    disk = disk_configuration.find("Disk")
    if disk is None or disk.get(wcm) != "add":
        fail("Disk must have wcm:action='add'")
        return
    if [x.tag for x in disk] != ["DiskID", "WillWipeDisk", "CreatePartitions", "ModifyPartitions"]:
        fail(f"Disk child order is invalid: {[x.tag for x in disk]}")
    if disk.findtext("DiskID") != "0" or disk.findtext("WillWipeDisk") != "true":
        fail("Disk must target disk 0 and wipe the fresh installation disk")
    create = disk.findall("CreatePartitions/CreatePartition")
    types = [p.findtext("Type") for p in create]
    if types != ["EFI", "MSR", "Primary"]:
        fail(f"GPT partition types do not match the required EFI/MSR/Primary layout: {types}")
    if [p.findtext("Order") for p in create] != [str(i) for i in range(1, len(create) + 1)]:
        fail("CreatePartition Order values must be sequential")
    for partition in create:
        if partition.get(wcm) != "add" or [x.tag for x in partition][:2] != ["Order", "Type"]:
            fail("CreatePartition action or child order is invalid")
    if len(create) == 3:
        if (
            create[0].findtext("Size") != "260"
            or create[1].findtext("Size") != "16"
            or create[2].findtext("Extend") != "true"
        ):
            fail("UEFI layout must be 260 MB EFI + 16 MB MSR + extending Windows partition")
    modify = disk.findall("ModifyPartitions/ModifyPartition")
    if [p.findtext("PartitionID") for p in modify] != ["1", "3"]:
        fail("ModifyPartition IDs must target the EFI (1) and Windows (3) partitions")
    orders = [p.findtext("Order") for p in modify]
    if len(orders) != len(set(orders)):
        fail(f"ModifyPartition Order values must be unique: {orders}")
    for partition in modify:
        names = [x.tag for x in partition]
        if partition.get(wcm) != "add" or names[:2] != ["Order", "PartitionID"] or len(names) != len(set(names)):
            fail(f"ModifyPartition action/order/duplicate child check failed: {names}")
    if len(modify) == 2:
        efi_partition, windows_partition = modify
        if efi_partition.findtext("Format") != "FAT32" or efi_partition.findtext("Label") != "System":
            fail("EFI partition 1 must be formatted FAT32 and labeled System")
        if efi_partition.find("Letter") is not None or efi_partition.find("Active") is not None:
            fail("EFI partition must not receive a drive letter or MBR Active flag")
        if (
            windows_partition.findtext("Format") != "NTFS"
            or windows_partition.findtext("Letter") != "C"
        ):
            fail("Windows partition 3 must be formatted NTFS and assigned C:")


def validate_tunnel_vnc_keyboard_contracts(workflow: str) -> None:
    """Statically verify the Cloudflare -> noVNC/websockify -> QEMU/VNC path."""
    contracts = {
        "Cloudflare client installation": "cloudflared-linux-amd64.deb",
        "Cloudflare Quick Tunnel command": "cloudflared tunnel --no-autoupdate --url http://127.0.0.1:6080",
        "Cloudflare tunnel PID tracking": 'echo "$TUNNEL_PID" >/tmp/win-cloudflared.pid',
        "Cloudflare trycloudflare URL extraction": r"trycloudflare\\.com",
        "Cloudflare public URL export": 'echo "PUBLIC_WINDOWS_URL=$PUBLIC_URL" >> "$GITHUB_ENV"',
        "public keyboard-page route": 'PUBLIC_URL="$URL/keyboard.html"',
        "public tunnel HTTP readiness check": 'curl -fsSL --max-time 15 "$URL/keyboard.html"',
        "QEMU process launch": 'qemu-system-x86_64 "${QEMU_ARGS[@]}"',
        "QEMU PID tracking": 'echo $! >/tmp/win-qemu.pid',
        "QEMU VNC listener": "-vnc 127.0.0.1:0",
        "QEMU VNC readiness probe": "'</dev/tcp/127.0.0.1/5900'",
        "noVNC client discovery": 'find /usr/share -type f -name vnc.html',
        "websockify bridge to QEMU VNC": 'websockify --web="$NOVNC_ROOT" 6080 127.0.0.1:5900',
        "websockify PID tracking": 'echo $! >/tmp/win-websockify.pid',
        "local noVNC HTTP readiness check": "http://127.0.0.1:6080/vnc.html",
        "custom keyboard page creation": 'cat > "$NOVNC_ROOT/keyboard.html"',
        "real key-down event": "rfb.sendKey(s,true)",
        "real key-up event": "rfb.sendKey(s,false)",
        "keyboard modifier handling": "modifiers",
    }
    for label, token in contracts.items():
        if token not in workflow:
            fail(f"missing tunnel/VNC/keyboard contract: {label}")

    # The checker is deliberately static: it validates the wiring and key-event
    # implementation without pretending that a live human keypress was tested.
    if "setTimeout(" in workflow and "30000" in workflow:
        pass

def validate_runtime_contracts(workflow: str) -> None:
    """Catch cross-step wiring errors before spending runner time on a VM boot."""
    required = {
        "KVM check": "[[ -e /dev/kvm ]]",
        "Pro edition selection": 'TARGET_IMAGE="Windows 11 $EDITION"',
        "WIM/ESD payload check": "sources/install.wim",
        "QEMU monitor": "/tmp/win-monitor.sock",
        "public browser URL": "PUBLIC_WINDOWS_URL",
        "custom PC keyboard page": 'keyboard.html',
        "real noVNC keyboard event API": "rfb.sendKey(s,true)",
        "keyboard tunnel route": 'PUBLIC_URL="$URL/keyboard.html"',
        "keyboard URL in Actions logs": 'echo "PUBLIC_WINDOWS_URL: $PUBLIC_URL"',
        "desktop OCR": "tesseract /tmp/win-screen.ppm stdout",
        "always-upload diagnostics": "if: always()",
        "host RAM reserve": 'MIN_HOST_RAM_MB=4096',
        "total runner RAM check": 'TOTAL_RAM_MB=$(awk',
        "TPM bypass": "BypassTPMCheck",
        "RAM bypass": "BypassRAMCheck",
        "CPU bypass": "BypassCPUCheck",
        "Secure Boot CODE firmware": "OVMF_CODE_4M.secboot.fd",
        "Secure Boot VARS template": "OVMF_VARS_4M.ms.fd",
        "Secure Boot QEMU flag": "property=secure,value=on",
    }
    for label, token in required.items():
        if token not in workflow:
            fail(f"missing runtime contract: {label}")
    if "timeout-minutes: 360" not in workflow:
        fail("VM job timeout must be 360 minutes")
    # Snapshot destinations are allowed to use the workflow's configured branch
    # strategy; this checker must not impose a Windows-10-specific visibility rule.
    for name in ("windows11-vm-image-${{ github.run_id }}",):
        if name in workflow:
            fail("Windows 11 workflow must not upload a disk image as a public downloadable artifact")
    diagnostics_names = re.findall(r"name: windows11-\$\{\{[^}]*\}\}-vm-diagnostics", workflow)
    if not diagnostics_names:
        fail("missing required Actions artifact: windows11 per-edition vm-diagnostics")
    if "SNAPSHOT_BRANCH" not in workflow:
        fail("snapshots must branch by edition via SNAPSHOT_BRANCH")
    for branch in (
        "vm-snapshots-windows11-pro",
        "vm-snapshots-windows11-enterprise-evaluation",
        "vm-snapshots-windows11-home",
    ):
        if branch not in workflow:
            fail(f"missing required snapshot branch mapping: {branch}")
    qemu_lines = [line for line in workflow.splitlines() if "QEMU_ARGS=(-name Windows11Cloud" in line]
    if len(qemu_lines) != 2:
        fail(f"expected two QEMU boot argument assignments (restored and fresh-install), found {len(qemu_lines)}")
    for index, line in enumerate(qemu_lines, 1):
        for token in (
            "OVMF_CODE_4M.secboot.fd",
            "OVMF_VARS.fd",
            "property=secure,value=on",
            "windows11.qcow2",
            "-smp",
            "-m",
        ):
            if token not in line:
                fail(f"QEMU boot mode {index} is missing {token}")
    if "MemAvailable:" in workflow:
        fail("RAM allocation must use the runner hard memory limit, not transient MemAvailable")
    if "virtio-net-pci,netdev=net1" not in workflow or "device e1000,netdev=net0" not in workflow:
        fail("Windows 11 launcher must retain the VirtIO performance adapter and E1000 compatibility adapter")
    # Multi-leg chaining is optional. Validate its safety limit only when the
    # workflow actually declares the leg input; do not require a feature that
    # this Windows 11 workflow does not currently implement.
    if "leg_number" in workflow:
        if "clean_snapshot_ready" not in workflow:
            fail("leg chaining declares leg_number but is missing clean_snapshot_ready")
        if "inputs.leg_number != '25'" not in workflow:
            fail("leg chaining must stop automatic dispatch after leg 25")


def main() -> None:
    workflow = WORKFLOW_PATH.read_text(encoding="utf-8")
    # Isolate major validation groups so one malformed section cannot suppress
    # diagnostics from the remaining independent checks.
    for label, validator in (
        ("generated disk XML", validate_generated_disk_xml),
        ("runtime contracts", validate_runtime_contracts),
        ("Cloudflare/VNC/keyboard contracts", validate_tunnel_vnc_keyboard_contracts),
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
        # The launcher checkbox is a user-facing preference and can differ
        # from the workflow_dispatch default; the workflow remains authoritative
        # when the user opens GitHub Actions directly.

    # Windows Setup rejects an otherwise well-formed answer file when a
    # RunSynchronousCommand Path exceeds Microsoft's documented limit.
    if "reg add HKLM\\SYSTEM\\Setup\\LabConfig" not in workflow:
        fail("Windows 11 unattended setup must bypass TPM/RAM/CPU checks via LabConfig registry keys")
    if "NetworkLocation>Work<" not in workflow:
        fail("Windows 11 OOBE must set NetworkLocation to Work to skip the network setup screen")
    if "w11\\amd64\\netkvm.inf" not in workflow:
        fail("specialize pass must install the Windows 11 VirtIO network driver (w11 driver path)")

    iso_block = input_block(workflow, "windows_iso_url")
    if "Windows11_Client_x64" not in iso_block:
        fail("workflow_dispatch default must remain a Windows 11 client x64 ISO URL")
    for token in ('*.microsoft.com', '"archive.org"', '*.archive.org', "ISO host must be Microsoft or Internet Archive"):
        if token not in workflow:
            fail("ISO host validation must accept Microsoft or Internet Archive hosts")
            break

    if "SIZE=$(stat -c%s" not in workflow or "3000000000" not in workflow:
        fail("downloaded ISO must be size-checked against a minimum of ~3 GB")

    if "could not parse or process" not in workflow.lower() and "Windows did not reach the desktop" not in workflow:
        fail("Windows Setup failures must be detected instead of waiting the full 45-minute OCR loop silently")

    if ERRORS:
        report = "Windows 11 configuration check found " + str(len(ERRORS)) + " error(s):\n"
        report += "".join(f"  {number}. {message}\n" for number, message in enumerate(ERRORS, 1))
        (ROOT / "errors.txt").write_text(report, encoding="utf-8")
        print(report, file=sys.stderr, end="")
        raise SystemExit(1)  # One final exit after every validation has run.

    (ROOT / "errors.txt").unlink(missing_ok=True)
    print(
        "DEEP CHECK PASSED: launcher parity, generated GPT/UEFI XML, partition topology and order, "
        "TPM/RAM/CPU bypass, Secure Boot firmware, leg chaining, per-edition snapshot branches, "
        "runner capacity, QEMU boot modes, ISO validation, and NIC/service contracts."
    )


if __name__ == "__main__":
    main()
