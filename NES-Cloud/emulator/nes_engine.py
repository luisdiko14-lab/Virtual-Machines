"""Runtime reporting for the locally bundled JSNES engine."""

from __future__ import annotations

import os
import resource
from pathlib import Path

ENGINE_NAME = "JSNES"
ENGINE_VERSION = "3.1.0"
MIB = 1024 * 1024
GIB = 1024 * MIB


def _read_int(path: Path) -> int | None:
    try:
        value = path.read_text(encoding="ascii").strip()
        return None if value == "max" else int(value)
    except (OSError, ValueError):
        return None


def detect_runtime_resources() -> dict[str, object]:
    """Report conservative resources visible to this process, never host claims."""
    affinity = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else (os.cpu_count() or 1)
    cpu_quota = None
    try:
        quota_text, period_text = Path("/sys/fs/cgroup/cpu.max").read_text(encoding="ascii").split()
        if quota_text != "max":
            cpu_quota = max(1, int(int(quota_text) / int(period_text)))
    except (OSError, ValueError, ZeroDivisionError):
        pass
    cpus = min(affinity, cpu_quota) if cpu_quota is not None else affinity

    total_bytes = None
    available_bytes = None
    try:
        for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
            if line.startswith("MemTotal:"):
                total_bytes = int(line.split()[1]) * 1024
            elif line.startswith("MemAvailable:"):
                available_bytes = int(line.split()[1]) * 1024
    except (OSError, ValueError):
        pass
    cgroup_max = _read_int(Path("/sys/fs/cgroup/memory.max"))
    cgroup_current = _read_int(Path("/sys/fs/cgroup/memory.current"))
    memory_limit = total_bytes
    if cgroup_max is not None:
        memory_limit = min(memory_limit, cgroup_max) if memory_limit is not None else cgroup_max
    if cgroup_max is not None and cgroup_current is not None:
        cgroup_available = max(0, cgroup_max - cgroup_current)
        available_bytes = min(available_bytes, cgroup_available) if available_bytes is not None else cgroup_available
    try:
        address_space_limit = resource.getrlimit(resource.RLIMIT_AS)[0]
        if address_space_limit != resource.RLIM_INFINITY:
            memory_limit = min(memory_limit, address_space_limit) if memory_limit is not None else address_space_limit
    except (OSError, ValueError):
        pass
    if available_bytes is None:
        available_bytes = 0
    if memory_limit is None:
        memory_limit = available_bytes

    render_nodes = sorted(Path("/dev/dri").glob("renderD*")) if Path("/dev/dri").exists() else []
    gpu_available = any(os.access(node, os.R_OK | os.W_OK) for node in render_nodes)
    return {
        "cpuCoresAvailable": cpus,
        "memoryAvailableBytes": available_bytes,
        "memoryAvailableGiB": round(available_bytes / GIB, 1),
        "memoryLimitBytes": memory_limit,
        "memoryLimitGiB": round(memory_limit / GIB, 1),
        "gpuDeviceAvailable": gpu_available,
        "gpuStatus": "GPU device available to server" if gpu_available else "No server GPU device detected",
    }


def resource_tier(tier: str, resources: dict[str, object]) -> dict[str, object]:
    requested = {"default": (6, 1), "premium": (14, 3)}.get(tier)
    if requested is None:
        raise ValueError("Unknown resource tier")
    ram_gib, cores = requested
    memory_limit_bytes = int(resources.get("memoryLimitBytes", float(resources.get("memoryLimitGiB", resources["memoryAvailableGiB"])) * GIB))
    memory_available_bytes = int(resources.get("memoryAvailableBytes", float(resources["memoryAvailableGiB"]) * GIB))
    ram_available_bytes = min(memory_limit_bytes, memory_available_bytes)
    enough_ram = ram_available_bytes >= ram_gib * GIB
    enough_cpu = int(resources["cpuCoresAvailable"]) >= cores
    return {
        "tier": tier,
        "requestedRamGiB": ram_gib,
        "requestedCores": cores,
        "available": enough_ram and enough_cpu,
        "reason": None if enough_ram and enough_cpu else "The current runner cannot provide the requested resources.",
        "hostRamAvailableGiB": round(ram_available_bytes / GIB, 1),
        "hostCoresAvailable": resources["cpuCoresAvailable"],
        "enforced": False,
    }


def engine_status(static_dir: Path) -> dict[str, object]:
    bundle = static_dir / "js" / "jsnes.bundle.js"
    return {
        "name": ENGINE_NAME,
        "version": ENGINE_VERSION,
        "ready": bundle.is_file() and bundle.stat().st_size > 1000,
        "runtime": "browser",
        "saveStates": True,
        "sram": True,
    }