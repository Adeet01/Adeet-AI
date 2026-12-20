"""
Tool: get_system_stats
Returns live CPU, RAM, and Disk metrics. Returns null when unavailable, never NaN.
"""

from typing import Dict, Any
import psutil

TOOL_NAME = "get_system_stats"
TOOL_DESCRIPTION = "Retrieves live CPU percent, memory usage (MB/GB), and disk metrics."
TOOL_RISK = "safe"

TOOL_SCHEMA = {
    "name": TOOL_NAME,
    "description": TOOL_DESCRIPTION,
    "parameters": {},
    "required": []
}

def run(**kwargs) -> Dict[str, Any]:
    try:
        cpu = psutil.cpu_percent(interval=0.1)
        mem = psutil.virtual_memory()
        disk = psutil.disk_usage('/')

        return {
            "status": "success",
            "cpu_percent": float(cpu) if cpu is not None else None,
            "ram_total_gb": round(mem.total / (1024**3), 2) if mem else None,
            "ram_used_gb": round(mem.used / (1024**3), 2) if mem else None,
            "ram_percent": float(mem.percent) if mem else None,
            "disk_free_gb": round(disk.free / (1024**3), 2) if disk else None,
            "disk_percent": float(disk.percent) if disk else None
        }
    except Exception as e:
        return {
            "status": "error",
            "error": str(e),
            "cpu_percent": None,
            "ram_percent": None
        }
