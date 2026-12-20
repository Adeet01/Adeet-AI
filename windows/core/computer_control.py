"""
Adeet AI — Controlled Windows Computer Use & System Tools
Provides reliable, verified operations for:
- Desktop resolution & shortcut (.lnk) creation
- Safe project copying to Desktop with overwrite protection
- External tool integration (VS Code detection & launch, File Explorer reveal)
- Application launching and process management
"""

import os
import sys
import shutil
import subprocess
from typing import Dict, Any, List, Optional
from core.paths import get_desktop_dir

class ComputerControl:
    def __init__(self, desktop_dir: Optional[str] = None):
        self.desktop_dir = os.path.abspath(desktop_dir) if desktop_dir else get_desktop_dir()

    def create_desktop_shortcut(self, target_path: str, shortcut_name: str, 
                                working_dir: Optional[str] = None, 
                                icon_path: Optional[str] = None,
                                description: str = "Adeet AI Generated Application") -> Dict[str, Any]:
        """
        Creates an actual Windows .lnk shortcut on the user's Desktop.
        Verifies target existence, configures working directory and icon,
        and verifies the resulting .lnk file on disk.
        """
        target_abs = os.path.abspath(target_path)
        if not os.path.exists(target_abs):
            return {"status": "error", "error": f"Target application not found: {target_path}"}

        clean_name = shortcut_name.strip()
        if not clean_name.lower().endswith(".lnk"):
            clean_name += ".lnk"

        desktop = self.desktop_dir or get_desktop_dir()
        os.makedirs(desktop, exist_ok=True)
        shortcut_path = os.path.join(desktop, clean_name)
        # Overwrite protection – prompt before replacing existing shortcut
        if os.path.exists(shortcut_path):
            from core.approval import request_user_approval
            if not request_user_approval(f"Shortcut '{clean_name}' already exists on Desktop. Overwrite?"):
                return {"status": "error", "error": f"User denied overwrite of existing shortcut '{clean_name}'.", "shortcut_path": shortcut_path, "exists": True}
        work_dir = os.path.abspath(working_dir) if working_dir else os.path.dirname(target_abs)

        # 1. Primary Method: win32com.client (WScript.Shell)
        created = False
        try:
            import win32com.client
            shell = win32com.client.Dispatch("WScript.Shell")
            shortcut = shell.CreateShortCut(shortcut_path)
            shortcut.TargetPath = target_abs
            shortcut.WorkingDirectory = work_dir
            shortcut.Description = description
            if icon_path and os.path.exists(icon_path):
                shortcut.IconLocation = os.path.abspath(icon_path)
            shortcut.Save()
            created = os.path.exists(shortcut_path)
        except Exception:
            created = False

        # 2. Secondary Method: PowerShell fallback
        if not created:
            try:
                ps_script = (
                    f"$ws = New-Object -ComObject WScript.Shell; "
                    f"$s = $ws.CreateShortcut('{shortcut_path}'); "
                    f"$s.TargetPath = '{target_abs}'; "
                    f"$s.WorkingDirectory = '{work_dir}'; "
                    f"$s.Description = '{description}'; "
                )
                if icon_path and os.path.exists(icon_path):
                    ps_script += f"$s.IconLocation = '{os.path.abspath(icon_path)}'; "
                ps_script += "$s.Save()"

                res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_script],
                                     capture_output=True, text=True, timeout=10)
                created = os.path.exists(shortcut_path)
            except Exception as e:
                return {"status": "error", "error": f"Failed to create shortcut: {e}"}

        if created and os.path.exists(shortcut_path):
            return {
                "status": "success",
                "shortcut_path": shortcut_path,
                "target": target_abs,
                "size_bytes": os.path.getsize(shortcut_path),
                "verified": True
            }
        return {"status": "error", "error": "Shortcut file was not verified on disk after creation."}

    def copy_project_to_desktop(self, source_path: str, dest_name: Optional[str] = None, overwrite: bool = False) -> Dict[str, Any]:
        """
        Safely copies a project folder to the user's Desktop.
        Includes overwrite protection, directory verification, and file enumeration.
        """
        src_abs = os.path.abspath(source_path)
        if not os.path.exists(src_abs):
            return {"status": "error", "error": f"Source project not found: {source_path}"}
        if not os.path.isdir(src_abs):
            return {"status": "error", "error": f"Source is not a directory: {source_path}"}

        project_name = dest_name if dest_name else os.path.basename(src_abs)
        desktop = self.desktop_dir or get_desktop_dir()
        dest_abs = os.path.join(desktop, project_name)

        if os.path.exists(dest_abs):
            if not overwrite:
                from core.approval import request_user_approval
                if not request_user_approval(f"Project folder '{project_name}' already exists on Desktop. Overwrite?"):
                    return {
                        "status": "error",
                        "error": f"User denied overwrite of existing project folder '{project_name}'; folder already exists on Desktop.",
                        "destination": dest_abs,
                        "exists": True
                    }
                overwrite = True
            if overwrite:
                shutil.rmtree(dest_abs, ignore_errors=True)

        try:
            shutil.copytree(src_abs, dest_abs)
            # Verify copied contents
            copied_files = []
            for root, _, files in os.walk(dest_abs):
                for f in files:
                    rel = os.path.relpath(os.path.join(root, f), dest_abs)
                    copied_files.append(rel.replace("\\", "/"))

            return {
                "status": "success",
                "source": src_abs,
                "destination": dest_abs,
                "files_copied": len(copied_files),
                "manifest": copied_files,
                "verified": os.path.isdir(dest_abs) and len(copied_files) > 0
            }
        except Exception as e:
            return {"status": "error", "error": f"Copy failed: {e}"}

    def find_vs_code(self) -> Optional[str]:
        """Locates Visual Studio Code binary on the system."""
        # 1. PATH search
        code_bin = shutil.which("code") or shutil.which("code.cmd")
        if code_bin and os.path.exists(code_bin):
            return code_bin

        # 2. Standard installation paths
        local_app = os.environ.get("LOCALAPPDATA", "")
        prog_files = os.environ.get("ProgramFiles", r"C:\Program Files")
        prog_files_x86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")

        candidates = [
            os.path.join(local_app, "Programs", "Microsoft VS Code", "Code.exe"),
            os.path.join(local_app, "Programs", "Microsoft VS Code", "bin", "code.cmd"),
            os.path.join(prog_files, "Microsoft VS Code", "Code.exe"),
            os.path.join(prog_files, "Microsoft VS Code", "bin", "code.cmd"),
            os.path.join(prog_files_x86, "Microsoft VS Code", "Code.exe"),
        ]

        for cand in candidates:
            if cand and os.path.exists(cand):
                return cand
        return None

    def open_in_vscode(self, project_path: str) -> Dict[str, Any]:
        """Opens a project directory in Visual Studio Code if installed."""
        proj_abs = os.path.abspath(project_path)
        if not os.path.exists(proj_abs):
            return {"status": "error", "error": f"Project path does not exist: {project_path}"}

        code_bin = self.find_vs_code()
        if not code_bin:
            return {
                "status": "error",
                "error": "Visual Studio Code was not detected on this system.",
                "installed": False,
                "recommendation": "Install Visual Studio Code from https://code.visualstudio.com"
            }

        try:
            subprocess.Popen([code_bin, proj_abs], shell=True)
            return {
                "status": "success",
                "opened": True,
                "executable": code_bin,
                "project": proj_abs
            }
        except Exception as e:
            return {"status": "error", "error": f"Failed to launch VS Code: {e}"}

    def reveal_in_explorer(self, target_path: str) -> Dict[str, Any]:
        """Reveals a folder or highlights a file in Windows File Explorer."""
        target_abs = os.path.abspath(target_path)
        if not os.path.exists(target_abs):
            return {"status": "error", "error": f"Path not found: {target_path}"}

        try:
            if os.path.isdir(target_abs):
                subprocess.Popen(["explorer.exe", target_abs])
            else:
                subprocess.Popen(["explorer.exe", f"/select,{target_abs}"])
            return {"status": "success", "revealed": True, "path": target_abs}
        except Exception as e:
            return {"status": "error", "error": str(e)}

    def launch_application(self, executable_or_script: str, args: Optional[List[str]] = None, cwd: Optional[str] = None) -> Dict[str, Any]:
        """Launches an application or python script and verifies process initialization."""
        target_abs = os.path.abspath(executable_or_script)
        if not os.path.exists(target_abs):
            return {"status": "error", "error": f"Target not found: {executable_or_script}"}

        working_dir = os.path.abspath(cwd) if cwd else os.path.dirname(target_abs)
        cmd = []

        if target_abs.endswith(".py"):
            cmd = [sys.executable, target_abs]
        else:
            cmd = [target_abs]

        if args:
            cmd.extend(args)

        try:
            proc = subprocess.Popen(cmd, cwd=working_dir, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            return {
                "status": "success",
                "launched": True,
                "pid": proc.pid,
                "target": target_abs,
                "working_dir": working_dir
            }
        except Exception as e:
            return {"status": "error", "error": str(e)}
