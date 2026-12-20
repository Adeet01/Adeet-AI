"""
Tier 3 Executor — Safe Allowlisted Windows Desktop & OS Automation.
Uses official CLI commands, URI schemes, OS APIs, and restricted read-only queries.
Never runs arbitrary unsanitized shell strings or disables confirmation gates.
"""

import os
import shutil
import subprocess
from typing import Any, Dict, Optional

from core.paths import resolve_safe_path


URI_LAUNCHERS = {
    "spotify": "spotify:",
    "whatsapp": "whatsapp:",
    "telegram": "tg:",
    "discord": "discord:",
    "slack": "slack:",
    "zoom": "zoommtg:",
    "microsoft_teams": "msteams:",
    "obsidian": "obsidian://",
    "windows_settings": "ms-settings:",
}

ALLOWED_CLIS = {
    "vscode": ("code", os.path.expandvars(r"%LOCALAPPDATA%\Programs\Microsoft VS Code\Code.exe")),
    "chrome": ("chrome", r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    "edge": ("msedge", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    "brave": ("brave", r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe"),
    "firefox": ("firefox", r"C:\Program Files\Mozilla Firefox\firefox.exe"),
    "vlc": ("vlc", r"C:\Program Files\VideoLAN\VLC\vlc.exe"),
    "obs_studio": ("obs64", r"C:\Program Files\obs-studio\bin\64bit\obs64.exe"),
    "pycharm": ("pycharm64",),
    "windows_terminal": ("wt",),
    "file_explorer": ("explorer",),
}

SAFE_PS_COMMANDS = {
    "system_info": "Get-ComputerInfo | Select-Object CsName,OsName,OsVersion | ConvertTo-Json",
    "running_processes": "Get-Process | Sort-Object WorkingSet64 -Descending | Select-Object -First 10 Name,Id | ConvertTo-Json",
    "disk_space": "Get-PSDrive -PSProvider FileSystem | Select-Object Name,Used,Free | ConvertTo-Json",
}


class DesktopExecutor:
    def __init__(self, system_controller=None):
        self.sys = system_controller

    def _find_exe(self, app_id: str) -> Optional[str]:
        for cand in ALLOWED_CLIS.get(app_id, ()):
            if os.path.isabs(cand):
                if os.path.exists(cand):
                    return cand
            else:
                found = shutil.which(cand)
                if found:
                    return found
        return None

    def execute(self, user_id: Any, app_id: str, action: str, args: Dict[str, Any]) -> Dict[str, Any]:
        act = str(action or "").lower()
        args = dict(args or {})

        if os.name != "nt":
            return {"status": "error", "code": "UNSUPPORTED", "message": "Tier 3 Windows Desktop execution requires Windows."}

        # Clipboard / Screenshot OS APIs
        if app_id == "clipboard" and self.sys is not None:
            if act == "read_clipboard" and hasattr(self.sys, "get_clipboard"):
                val = self.sys.get_clipboard()
                return {"status": "success", "verified": True, "clipboard_text": val}
            if act == "write_clipboard" and hasattr(self.sys, "set_clipboard"):
                txt = str(args.get("content") or args.get("title") or "")
                ok = self.sys.set_clipboard(txt)
                return {"status": "success" if ok else "error", "verified": bool(ok)}

        if app_id == "screenshots" and act == "capture_screenshot" and self.sys is not None:
            if hasattr(self.sys, "capture_screenshot"):
                res = self.sys.capture_screenshot()
                return {"status": "success", "verified": True, "result": res}

        # Safe PowerShell allowlisted diagnostics
        if app_id == "powershell":
            if act == "run_safe_query":
                key = str(args.get("query") or "system_info").strip().lower()
                ps_script = SAFE_PS_COMMANDS.get(key)
                if not ps_script:
                    return {"status": "error", "code": "PERMISSION_DENIED", "message": f"Only allowlisted read-only queries are permitted: {list(SAFE_PS_COMMANDS.keys())}"}
                p = subprocess.run(["powershell", "-NoProfile", "-Command", ps_script], capture_output=True, text=True, timeout=12)
                return {"status": "success" if p.returncode == 0 else "error", "verified": p.returncode == 0, "output": p.stdout[:2000], "error": p.stderr[:400]}
            if act == "run_command":
                if not args.get("confirmed"):
                    return {"status": "error", "code": "CONFIRMATION_REQUIRED", "message": "Explicit confirmation required before executing custom PowerShell."}
                return {"status": "error", "code": "UNSUPPORTED", "message": "Arbitrary PowerShell strings require an explicit script path in approved workspace."}

        # File Explorer / VS Code project path (strictly boundary-checked!)
        if app_id in ("vscode", "file_explorer") and act in ("open_project", "open_folder", "open_app"):
            target_path = str(args.get("target") or args.get("query") or "").strip()
            cli = self._find_exe(app_id)
            if not cli:
                return {"status": "error", "code": "UNSUPPORTED", "message": f"{app_id} binary is not installed on this Windows machine."}
            cmd = [cli]
            resolved = ""
            if target_path:
                try:
                    resolved = str(resolve_safe_path(target_path))
                    cmd.append(resolved)
                except Exception as exc:
                    return {"status": "error", "code": "PERMISSION_DENIED", "message": f"Path blocked by security boundary: {exc}"}
            proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return {
                "status": "success",
                "verified": proc.pid > 0,
                "pid": proc.pid,
                "target": resolved,
                "message": f"Launched {app_id}" + (f" at {resolved}" if resolved else ""),
            }

        # Standard allowlisted desktop CLI launch (browsers, VLC, OBS, PyCharm, WT)
        if app_id in ALLOWED_CLIS:
            cli = self._find_exe(app_id)
            if not cli:
                return {"status": "error", "code": "UNSUPPORTED", "message": f"{app_id} is not installed locally."}
            cmd = [cli]
            url = str(args.get("url") or "").strip()
            if url and url.startswith(("https://", "http://")):
                cmd.append(url)
            proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return {"status": "success", "verified": proc.pid > 0, "pid": proc.pid, "message": f"Launched {app_id} (PID {proc.pid})."}

        # Official URI Scheme launchers (Spotify, WhatsApp, Obsidian, ms-settings:, etc.)
        if app_id in URI_LAUNCHERS:
            uri = URI_LAUNCHERS[app_id]
            if app_id == "windows_settings" and args.get("target"):
                sub = str(args["target"]).strip().lower().replace(" ", "")
                if sub in ("wifi", "network-wifi"):
                    uri = "ms-settings:network-wifi"
                elif sub in ("bluetooth",):
                    uri = "ms-settings:bluetooth"
                elif sub in ("display",):
                    uri = "ms-settings:display"
            os.startfile(uri)
            return {"status": "success", "verified": True, "uri": uri, "message": f"Opened URI scheme {uri}."}

        return {"status": "error", "code": "UNSUPPORTED", "message": f"Desktop automation for '{app_id}.{action}' is not supported."}
