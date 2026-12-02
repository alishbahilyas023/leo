"""Read system status without collecting process arguments or file contents."""

import os
from pathlib import Path

from security.permissions import PROJECT, ToolError


def system_info(metric: str) -> str:
    """Read a permitted snapshot of CPU, RAM, battery, storage or processes."""
    import psutil

    if metric == "battery":
        battery = psutil.sensors_battery()
        if battery is None:
            return "Windows did not report a battery."
        power = "plugged in" if battery.power_plugged else "on battery"
        return f"Battery: {battery.percent:.0f}% ({power})."
    if metric == "storage":
        windows = Path(os.environ.get("SystemRoot", PROJECT.anchor))
        drives = dict.fromkeys((windows.anchor, PROJECT.anchor))
        return "\n".join(
            f"{drive} {_gib(psutil.disk_usage(drive).free):.1f} GiB available"
            for drive in drives
        )
    if metric == "processes":
        names = sorted({
            proc.info["name"] for proc in psutil.process_iter(["name"]) if proc.info["name"]
        }, key=str.casefold)
        if not names:
            return "Windows did not return any process names."
        shown = ", ".join(names[:30])
        suffix = f" ({len(names) - 30} more)" if len(names) > 30 else ""
        return f"Running process names: {shown}{suffix}"
    if metric == "health":
        memory = psutil.virtual_memory()
        cpu = psutil.cpu_percent(interval=0.25)
        return (
            f"CPU usage: {cpu:.0f}%. "
            f"RAM available: {_gib(memory.available):.1f} of {_gib(memory.total):.1f} GiB."
        )
    raise ToolError("Unsupported system metric.")


def _gib(value: int) -> float:
    return value / (1024 ** 3)
