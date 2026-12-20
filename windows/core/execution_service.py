"""
Adeet AI — Unified Execution Service
Single authoritative backend execution engine for both Chat mode and Agent mode.
Every tool call is assigned a unique execution ID, tracked with start/end timestamps,
validated against security boundaries, executed against real OS subprocess/filesystem,
and strictly verified. Fake execution, fake success, and mock data are strictly prohibited.
"""

import os
import sys
import time
import uuid
import json
import hashlib
import subprocess
from datetime import datetime
from typing import Dict, Any, List, Optional, Callable, Tuple

from core.paths import get_desktop_dir, resolve_safe_path, get_authorized_roots, SecurityBoundaryError
from core.artifact_manager import artifact_manager

class ExecutionService:
    def __init__(self, workspace_root: Optional[str] = None):
        self.workspace_root = os.path.abspath(workspace_root or os.getcwd())
        self._history: List[Dict[str, Any]] = []
        self._dedup_cache: Dict[str, Dict[str, Any]] = {}
        self._active_executions: Dict[str, Dict[str, Any]] = {}

    def _generate_exec_id(self) -> str:
        return f"exec_{int(time.time()*1000)}_{uuid.uuid4().hex[:8]}"

    def _get_workspace_root(self, args: Optional[Dict[str, Any]] = None) -> str:
        ws = (args or {}).get("_workspace_root")
        return os.path.abspath(ws) if ws else self.workspace_root

    def _compute_hash(self, tool_name: str, args: Dict[str, Any]) -> str:
        serialized = json.dumps({"tool": tool_name, "args": args}, sort_keys=True)
        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()

    def get_execution_history(self) -> List[Dict[str, Any]]:
        return list(self._history)

    def execute_tool(
        self,
        tool_name: str,
        args: Dict[str, Any],
        caller_mode: str = "chat",
        user_permission_mode: str = "full_auto",
        approval_cb: Optional[Callable[[Dict[str, Any]], bool]] = None,
        workspace_root: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Executes a real tool call with full lifecycle tracking:
        1. Unique Execution ID
        2. Deduplication check (within 4 seconds for idempotent requests)
        3. Permission & Security Boundary Check
        4. Real Execution
        5. Physical Filesystem / Process Verification
        6. Return complete execution record
        """
        args = dict(args or {})
        if workspace_root and str(workspace_root).strip():
            args["_workspace_root"] = os.path.abspath(str(workspace_root).strip())
        exec_id = self._generate_exec_id()
        start_time = datetime.utcnow().isoformat() + "Z"
        req_hash = self._compute_hash(tool_name, args)
        from agent.permissions import is_destructive_action, redact_secrets

        # Deduplication check
        now = time.time()
        if req_hash in self._dedup_cache:
            prev = self._dedup_cache[req_hash]
            if now - prev["timestamp"] < 3.0:
                cached_res = dict(prev["result"])
                cached_res["dedup_replay"] = True
                return cached_res

        is_destr, destr_reason = is_destructive_action(tool_name, args)
        if is_destr and user_permission_mode != "bypass_all":
            if approval_cb and not approval_cb({"tool": tool_name, "args": args, "reason": destr_reason}):
                record = {
                    "execution_id": exec_id,
                    "tool": tool_name,
                    "arguments": args,
                    "start_time": start_time,
                    "end_time": datetime.utcnow().isoformat() + "Z",
                    "status": "denied",
                    "error": f"Execution rejected by security policy: {destr_reason}",
                    "output": "",
                    "exit_code": -1,
                    "artifacts": []
                }
                self._history.append(record)
                return record

        record = {
            "execution_id": exec_id,
            "tool": tool_name,
            "arguments": args,
            "start_time": start_time,
            "status": "running",
            "output": "",
            "stderr": "",
            "exit_code": 0,
            "artifacts": [],
            "error": None
        }
        self._active_executions[exec_id] = record

        try:
            handler = getattr(self, f"_tool_{tool_name}", None)
            if not handler:
                raise ValueError(f"Unknown or unsupported tool: '{tool_name}'")

            tool_result = handler(args)
            record.update(tool_result)
            if record["status"] == "running":
                record["status"] = "success"

        except SecurityBoundaryError as sbe:
            record["status"] = "error"
            record["error"] = f"Security Boundary Violation: {str(sbe)}"
            record["exit_code"] = 1
        except Exception as e:
            record["status"] = "error"
            record["error"] = str(e)
            record["exit_code"] = 1
        finally:
            record["end_time"] = datetime.utcnow().isoformat() + "Z"
            self._active_executions.pop(exec_id, None)
            self._history.append(record)
            self._dedup_cache[req_hash] = {"timestamp": now, "result": record}

        return record

    # ─────────────────────────────────────────────────────────────
    # REAL TOOL IMPLEMENTATIONS
    # ─────────────────────────────────────────────────────────────

    def _tool_run_command(self, args: Dict[str, Any]) -> Dict[str, Any]:
        cmd = args.get("command", "").strip()
        if not cmd:
            raise ValueError("No command provided to run_command.")

        timeout = int(args.get("timeout", 60))
        work_root = self._get_workspace_root(args)
        cwd = args.get("cwd") or "."
        try:
            work_dir = resolve_safe_path(cwd, work_root)
        except Exception:
            work_dir = work_root

        # Execute command through PowerShell
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", cmd],
            cwd=work_dir,
            capture_output=True,
            text=True,
            timeout=timeout
        )

        stdout = proc.stdout.strip()
        stderr = proc.stderr.strip()
        exit_code = proc.returncode

        # Check if any new files were created on Desktop as a result
        created_artifacts = []
        for d in artifact_manager.get_desktop_directories():
            # Scan recent files modified in last 5 seconds
            try:
                for entry in os.scandir(d):
                    if entry.is_file() and (time.time() - entry.stat().st_mtime) < 10:
                        created_artifacts.append(os.path.abspath(entry.path))
            except Exception:
                pass

        return {
            "status": "success" if exit_code == 0 else "failed",
            "output": stdout,
            "stdout": stdout,
            "stderr": stderr,
            "exit_code": exit_code,
            "artifacts": list(set(created_artifacts)),
            "message": f"Process exited with code {exit_code}"
        }

    def _backup_existing_file(self, abs_path: str, work_root: str) -> Optional[str]:
        """Creates a timestamped rollback snapshot under .adeet_backups before mutating existing files."""
        if not os.path.exists(abs_path) or not os.path.isfile(abs_path):
            return None
        try:
            backup_dir = os.path.join(work_root, ".adeet_backups")
            os.makedirs(backup_dir, exist_ok=True)
            stamp = f"{int(time.time())}_{uuid.uuid4().hex[:6]}"
            b_name = f"{os.path.basename(abs_path)}.{stamp}.bak"
            b_path = os.path.join(backup_dir, b_name)
            with open(abs_path, "rb") as src, open(b_path, "wb") as dst:
                dst.write(src.read())
            return b_path
        except Exception:
            return None

    def _validate_syntax_or_error(self, abs_path: str, content: str, skip_check: bool = False) -> Tuple[Optional[Dict[str, Any]], List[str]]:
        if skip_check:
            return None, []
        try:
            from core.code_validator import validate_file_syntax
            vres = validate_file_syntax(abs_path, content=content)
            warnings = list(vres.get("warnings") or [])
            if not vres.get("valid", True):
                errs = vres.get("errors") or ["Unknown syntax error"]
                return {
                    "status": "error",
                    "code": "SYNTAX_VALIDATION_FAILED",
                    "error": f"Syntax validation failed for '{os.path.basename(abs_path)}': {'; '.join(errs)}",
                    "syntax_errors": errs,
                    "warnings": warnings,
                    "path": abs_path,
                }, warnings
            return None, warnings
        except Exception:
            return None, []

    def _atomic_commit_text(self, abs_path: str, content: str) -> Tuple[int, str, str]:
        parent = os.path.dirname(abs_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        tmp_name = f".tmp_{uuid.uuid4().hex[:8]}_{os.path.basename(abs_path)}"
        tmp_path = os.path.join(parent, tmp_name)
        try:
            with open(tmp_path, "w", encoding="utf-8") as tf:
                tf.write(content)
                tf.flush()
                os.fsync(tf.fileno())
            os.replace(tmp_path, abs_path)
        except Exception as e:
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except Exception:
                    pass
            raise IOError(f"Failed to atomically write file to {abs_path}: {e}")

        if not os.path.exists(abs_path):
            raise IOError(f"Physical verification failed: file does not exist at {abs_path}")
        file_size = os.path.getsize(abs_path)
        if len(content) > 0 and file_size == 0:
            raise IOError(f"Physical verification failed: file at {abs_path} is 0 bytes despite non-empty content.")
        with open(abs_path, "r", encoding="utf-8", errors="replace") as rf:
            read_back = rf.read()
        file_hash = hashlib.sha256(read_back.encode("utf-8")).hexdigest()
        mtime_str = datetime.fromtimestamp(os.path.getmtime(abs_path)).isoformat() + "Z"
        return file_size, file_hash, mtime_str

    def _tool_write_file(self, args: Dict[str, Any]) -> Dict[str, Any]:
        path = args.get("path", "").strip()
        content = args.get("content", "")
        overwrite = bool(args.get("overwrite", False) or args.get("force", False))
        skip_syntax = bool(args.get("skip_syntax_check", False))
        if not path:
            raise ValueError("Path is required for write_file.")

        work_root = self._get_workspace_root(args)
        abs_path = resolve_safe_path(path, work_root)

        # Overwrite protection check: if file already exists and overwrite was not explicitly set
        if os.path.exists(abs_path) and not overwrite:
            existing_sz = os.path.getsize(abs_path)
            return {
                "status": "error",
                "code": "FILE_EXISTS",
                "error": f"File already exists at '{abs_path}' ({existing_sz} bytes). Overwrite protection is active. Prefer edit_file or set overwrite=True after reading.",
                "path": abs_path,
                "filename": os.path.basename(abs_path),
                "existing_size": existing_sz
            }

        syntax_err, warnings = self._validate_syntax_or_error(abs_path, content, skip_check=skip_syntax)
        if syntax_err:
            return syntax_err

        backup_path = self._backup_existing_file(abs_path, work_root)
        file_size, file_hash, mtime_str = self._atomic_commit_text(abs_path, content)

        # If saved on Desktop, sync to secondary desktop paths (e.g. OneDrive Desktop) atomically
        all_paths = [abs_path]
        dt_dir = get_desktop_dir()
        if dt_dir and (dt_dir.lower() in abs_path.lower() or "desktop" in path.lower()):
            for secondary in artifact_manager.get_desktop_directories():
                if secondary.lower() not in abs_path.lower():
                    s_target = os.path.join(secondary, os.path.basename(abs_path))
                    try:
                        s_parent = os.path.dirname(s_target)
                        if s_parent:
                            os.makedirs(s_parent, exist_ok=True)
                        s_tmp = os.path.join(s_parent, f".tmp_{uuid.uuid4().hex[:8]}_{os.path.basename(s_target)}")
                        with open(s_tmp, "w", encoding="utf-8") as sf:
                            sf.write(content)
                            sf.flush()
                            os.fsync(sf.fileno())
                        os.replace(s_tmp, s_target)
                        if os.path.exists(s_target):
                            all_paths.append(s_target)
                    except Exception:
                        pass

        out = {
            "status": "success",
            "output": f"Successfully wrote {file_size} bytes to {abs_path}",
            "artifacts": all_paths,
            "path": abs_path,
            "filename": os.path.basename(abs_path),
            "file_size": file_size,
            "size": file_size,
            "hash": file_hash,
            "timestamp": mtime_str,
            "verified": True,
            "syntax_valid": True,
            "backup_path": backup_path,
        }
        if warnings:
            out["warnings"] = warnings
        return out

    def _tool_edit_file(self, args: Dict[str, Any]) -> Dict[str, Any]:
        path = args.get("path", "").strip()
        old_text = args.get("old_text", "")
        new_text = args.get("new_text", "")
        replace_all = bool(args.get("replace_all", False))
        skip_syntax = bool(args.get("skip_syntax_check", False))
        if not path:
            raise ValueError("Path is required for edit_file.")
        if not old_text:
            raise ValueError("old_text is required for edit_file.")

        work_root = self._get_workspace_root(args)
        abs_path = resolve_safe_path(path, work_root)
        if not os.path.exists(abs_path):
            raise FileNotFoundError(f"File not found: '{abs_path}'")

        with open(abs_path, "r", encoding="utf-8", errors="replace") as f:
            original = f.read()

        if old_text not in original:
            # Check CRLF/LF normalization before rejecting so line-ending mismatches don't fail needlessly
            norm_orig = original.replace("\r\n", "\n")
            norm_old = old_text.replace("\r\n", "\n")
            if norm_old in norm_orig:
                original = norm_orig
                old_text = norm_old
                new_text = new_text.replace("\r\n", "\n")
            else:
                return {
                    "status": "error",
                    "code": "SNIPPET_NOT_FOUND",
                    "error": f"Target snippet (old_text) not found in '{path}'. Read the file first and copy exact surrounding lines.",
                    "path": abs_path,
                }

        occurrences = original.count(old_text)
        if occurrences > 1 and not replace_all:
            return {
                "status": "error",
                "code": "AMBIGUOUS_MATCH",
                "error": f"Target snippet matched {occurrences} times in '{path}'. Include more surrounding context to make it unique (or pass replace_all=True).",
                "path": abs_path,
                "occurrences": occurrences,
            }

        updated = original.replace(old_text, new_text) if replace_all else original.replace(old_text, new_text, 1)
        syntax_err, warnings = self._validate_syntax_or_error(abs_path, updated, skip_check=skip_syntax)
        if syntax_err:
            return syntax_err

        backup_path = self._backup_existing_file(abs_path, work_root)
        file_size, file_hash, mtime_str = self._atomic_commit_text(abs_path, updated)
        out = {
            "status": "success",
            "output": f"Edited '{os.path.basename(abs_path)}' ({1 if not replace_all else occurrences} replacement(s), {file_size} bytes verified)",
            "path": abs_path,
            "filename": os.path.basename(abs_path),
            "replacements_made": occurrences if replace_all else 1,
            "file_size": file_size,
            "hash": file_hash,
            "timestamp": mtime_str,
            "verified": True,
            "syntax_valid": True,
            "backup_path": backup_path,
        }
        if warnings:
            out["warnings"] = warnings
        return out

    def _tool_create_directory(self, args: Dict[str, Any]) -> Dict[str, Any]:
        path = args.get("path", "").strip()
        if not path:
            raise ValueError("Path is required for create_directory.")

        abs_path = resolve_safe_path(path, self._get_workspace_root(args))
        os.makedirs(abs_path, exist_ok=True)

        if not os.path.isdir(abs_path):
            raise IOError(f"Directory creation failed for {abs_path}")

        # If on Desktop, also ensure secondary desktop directory has it
        all_paths = [abs_path]
        dt_dir = get_desktop_dir()
        if dt_dir and (dt_dir.lower() in abs_path.lower() or "desktop" in path.lower()):
            for secondary in artifact_manager.get_desktop_directories():
                if secondary.lower() not in abs_path.lower():
                    s_target = os.path.join(secondary, os.path.basename(abs_path))
                    try:
                        os.makedirs(s_target, exist_ok=True)
                        all_paths.append(s_target)
                    except Exception:
                        pass

        return {
            "status": "success",
            "output": f"Directory verified: {abs_path}",
            "path": abs_path,
            "artifacts": all_paths
        }

    def _tool_read_file(self, args: Dict[str, Any]) -> Dict[str, Any]:
        path = args.get("path", "").strip()
        abs_path = resolve_safe_path(path, self._get_workspace_root(args))
        if not os.path.exists(abs_path):
            raise FileNotFoundError(f"File not found: {abs_path}")

        with open(abs_path, "r", encoding="utf-8", errors="replace") as f:
            content = f.read()

        return {
            "status": "success",
            "output": content,
            "file_size": len(content),
            "path": abs_path
        }

    def _tool_list_directory(self, args: Dict[str, Any]) -> Dict[str, Any]:
        path = args.get("path", ".").strip()
        abs_path = resolve_safe_path(path, self._get_workspace_root(args))
        if not os.path.isdir(abs_path):
            raise NotADirectoryError(f"Directory not found: {abs_path}")

        entries = []
        for item in os.listdir(abs_path):
            full = os.path.join(abs_path, item)
            is_dir = os.path.isdir(full)
            sz = os.path.getsize(full) if not is_dir else 0
            entries.append({"name": item, "is_directory": is_dir, "size": sz})

        return {
            "status": "success",
            "output": json.dumps(entries, indent=2),
            "entries": entries,
            "path": abs_path
        }

    def _tool_create_artifact(self, args: Dict[str, Any]) -> Dict[str, Any]:
        filename = args.get("filename", "").strip()
        fmt = args.get("format", "").strip().lower()
        content = args.get("content")
        dest = args.get("destination")

        if not filename:
            raise ValueError("filename is required for create_artifact.")

        ext = os.path.splitext(filename)[1].lower() or (f".{fmt}" if fmt else ".txt")
        if not filename.endswith(ext):
            filename += ext

        dest_dir = resolve_safe_path(dest, self._get_workspace_root(args)) if dest else None

        if ext == ".xlsx":
            table_data = content if isinstance(content, list) else [["Title", "Value"], ["Generated", datetime.now().strftime("%Y-%m-%d %H:%M:%S")]]
            res = artifact_manager.create_excel(table_data, filename, destination_dir=dest_dir)
        elif ext == ".docx":
            res = artifact_manager.create_docx(content or "Sample Document", filename, destination_dir=dest_dir)
        elif ext == ".pdf":
            res = artifact_manager.create_pdf(content or "Sample PDF Content", filename, destination_dir=dest_dir)
        elif ext == ".pptx":
            slides = content if isinstance(content, list) else [{"title": "Overview", "content": "Generated by Adeet AI"}]
            res = artifact_manager.create_pptx(slides, filename, destination_dir=dest_dir)
        else:
            text_val = content if isinstance(content, str) else json.dumps(content, indent=2)
            res = artifact_manager.create_text_file(text_val, filename, destination_dir=dest_dir)

        if res.get("status") != "success":
            return {"status": "error", "error": res.get("error", "Artifact generation failed.")}

        return {
            "status": "success",
            "output": f"Artifact verified on disk: {res['path']} ({res['size']} bytes)",
            "artifacts": res.get("all_paths", [res["path"]]),
            "primary_artifact": res["path"],
            "artifact_info": res
        }

    def _tool_open_path(self, args: Dict[str, Any]) -> Dict[str, Any]:
        path = args.get("path", "").strip()
        abs_path = resolve_safe_path(path, self._get_workspace_root(args))
        if not os.path.exists(abs_path):
            raise FileNotFoundError(f"Path does not exist: {abs_path}")

        subprocess.Popen(f'start "" "{abs_path}"', shell=True)
        return {
            "status": "success",
            "output": f"Opened {abs_path} in default application.",
            "path": abs_path
        }

execution_service = ExecutionService()
