"""
Autonomous Pip Package Manager & Environment Verifier
Allows Adeet AI to autonomously query, install, upgrade, or uninstall Python packages
with real-time stdout capture, dependency checking, and verification.
"""

import sys
import os
import subprocess
import importlib
from typing import Dict, Any, List


class PipManagerEngine:
    def __init__(self):
        self.python_exe = sys.executable

    def install_package(self, package_name: str, upgrade: bool = False, timeout: int = 120) -> Dict[str, Any]:
        """
        Runs `python -m pip install <package_name>` with optional upgrade flag.
        """
        pkg_clean = package_name.strip()
        if not pkg_clean:
            return {"status": "error", "message": "Package name cannot be empty."}

        cmd = [self.python_exe, "-m", "pip", "install"]
        if upgrade:
            cmd.append("--upgrade")
        cmd.extend(pkg_clean.split())

        try:
            res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout,
                encoding="utf-8",
                errors="replace"
            )
            is_success = (res.returncode == 0)
            primary_name = pkg_clean.split()[0].replace("-", "_").split("==")[0].split(">=")[0].split("<=")[0]

            # Verify if importable
            import_ok = False
            try:
                importlib.invalidate_caches()
                importlib.import_module(primary_name)
                import_ok = True
            except Exception:
                pass

            return {
                "status": "success" if is_success else "error",
                "package": package_name,
                "exit_code": res.returncode,
                "stdout": res.stdout.strip(),
                "stderr": res.stderr.strip(),
                "verified_importable": import_ok,
                "message": f"Successfully installed '{package_name}'." if is_success else f"Failed to install '{package_name}'."
            }
        except subprocess.TimeoutExpired:
            return {"status": "error", "message": f"Pip installation for '{package_name}' timed out after {timeout}s."}
        except Exception as e:
            return {"status": "error", "message": f"Pip installer exception: {str(e)}"}

    def uninstall_package(self, package_name: str, timeout: int = 60) -> Dict[str, Any]:
        """
        Runs `python -m pip uninstall -y <package_name>`.
        """
        cmd = [self.python_exe, "-m", "pip", "uninstall", "-y", package_name.strip()]
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")
            return {
                "status": "success" if res.returncode == 0 else "error",
                "package": package_name,
                "stdout": res.stdout.strip(),
                "message": f"Uninstalled '{package_name}'."
            }
        except Exception as e:
            return {"status": "error", "message": str(e)}

    def list_installed_packages(self, search: str = "") -> Dict[str, Any]:
        """
        Lists installed packages using pip list --format=json.
        """
        cmd = [self.python_exe, "-m", "pip", "list", "--format=json"]
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=15, encoding="utf-8", errors="replace")
            if res.returncode == 0:
                import json
                data = json.loads(res.stdout)
                if search:
                    q = search.lower().strip()
                    data = [p for p in data if q in p.get("name", "").lower()]
                return {"status": "success", "count": len(data), "packages": data}
            return {"status": "error", "stderr": res.stderr}
        except Exception as e:
            return {"status": "error", "message": str(e)}
