#!/usr/bin/env python3
"""Guard the Windows 10 launcher page and workflow against configuration drift."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_PATH = ROOT / ".github/workflows/windows10-browser-vm.yml"
PAGE_PATH = ROOT / "windows10.html"


def fail(message: str) -> None:
    print(f"Windows 10 configuration check failed: {message}", file=sys.stderr)
    raise SystemExit(1)


def input_block(workflow: str, name: str) -> str:
    marker = f"      {name}:\n"
    start = workflow.find(marker)
    if start < 0:
        fail(f"workflow_dispatch input {name!r} is missing")
    start += len(marker)
    match = re.search(r"(?m)^      [A-Za-z_][A-Za-z0-9_]*:\s*$", workflow[start:])
    end = start + match.start() if match else len(workflow)
    return workflow[start:end]


def workflow_options(workflow: str, name: str) -> tuple[list[str], str]:
    block = input_block(workflow, name)
    match = re.search(r"(?m)^\s+options:\s*\[([^\]]*)\]", block)
    if not match:
        fail(f"workflow input {name!r} has no inline options list")
    options = re.findall(r'"([^"]+)"|\'([^\']+)\'', match.group(1))
    values = [double or single for double, single in options]
    default_match = re.search(r"(?m)^\s+default:\s*(.+?)\s*$", block)
    if not default_match:
        fail(f"workflow input {name!r} has no default")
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


def main() -> None:
    workflow = WORKFLOW_PATH.read_text(encoding="utf-8")
    page = PAGE_PATH.read_text(encoding="utf-8")

    for workflow_name, page_name in (
        ("edition", "edition"),
        ("ram_mb", "ram"),
        ("cpu_cores", "cpu"),
        ("resolution", "resolution"),
        ("disk_gb", "disk"),
        ("session_minutes", "session"),
    ):
        check_choice(workflow, page, workflow_name, page_name)

    for workflow_name, page_name in (
        ("touch_controls", "touch"),
        ("fullscreen", "fullscreen"),
        ("fresh_install", "freshInstall"),
    ):
        block = input_block(workflow, workflow_name)
        match = re.search(r"(?m)^\s+default:\s*(true|false)\s*$", block)
        if not match:
            fail(f"workflow boolean input {workflow_name!r} has no true/false default")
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
    if "InitializeOptionalDataDisk.ps1" not in workflow or '"$WORK/answer/InitializeOptionalDataDisk.ps1"' not in workflow:
        fail("optional 1 TB data-disk script is not staged on the answer ISO")

    first_logon_lines = [
        line for line in workflow.splitlines()
        if "FIRST_LOGON_COMMANDS=" in line and "<CommandLine>" in line
    ]
    if len(first_logon_lines) != 2:
        fail(f"expected two FirstLogonCommands templates, found {len(first_logon_lines)}")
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
    expected_iso = "https://software.download.prss.microsoft.com/dbazure/Win10_22H2_English_x64v1.iso?t=71e0289d-b732-4558-beb0-f6530b878686&P1=1796547797&P2=602&P3=2&P4=xKwHY7BuCvC5yEGdCzjtmiIL7p9cXTkQjgXiBiqnUImOLzZfT81%2bOiST6KPQDA%2b4zYNqEbKTVSLY8mk88nNT3iY5Co%2b5Y9zTjacOv%2b6oPxhvUdnfc0FTH%2fcqorn15SvFdJzWLAhXi0sLdi0K2qWLC%2bqryTMyIbZq4EZmzO2n1lA%2bFH6RqsN51Zd1XCqNCj3tIwIwbPUEVGzJ62AMitkoe2bPh%2f1iU19Qo6%2f4cnz4t4RVV0uw5PRTtzB7XHBtBTKlqZM6XCX0zrzfR8%2bvGmUiOt0vuUhRt8b7ZjaafaPf7xswmtodsdGQwh0Am8sxBD6w2JQPyH%2fKzOrSvy%2flhz7W2g%3d%3d"
    if f"default: '{expected_iso}'" not in workflow:
        fail("workflow_dispatch must keep the requested Microsoft Windows 10 ISO URL as its default")
    if "REPOSITORY_PRIVATE:" not in workflow or "Snapshot upload skipped because this GitHub repository is public" not in workflow:
        fail("raw Windows snapshots must not be uploaded from a public repository")
    if "could not parse or process" not in workflow.lower():
        fail("Windows Setup answer-file errors must be detected instead of waiting 45 minutes")

    print("Windows 10 workflow, launcher choices, boolean defaults, answer-file limits, audio routes, and runtime NIC fallback checks passed.")


if __name__ == "__main__":
    main()
