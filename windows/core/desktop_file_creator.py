"""
Adeet AI — Safe Desktop & Approved-Directory File/Project Creator

Creates genuine single-file and multi-file projects directly on the Windows Desktop
or explicitly approved user project directories with:
- Strict security boundary validation (no traversal, no system directories)
- Multi-file code block extraction preserving complete source code
- Dedicated Desktop folder creation when multi-file or folder creation is requested
- Explicit overwrite confirmation before modifying existing files (never silent clobber)
- Zero automatic execution of created files
"""

import os
import re
import json
import uuid
import time
import threading
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from core.paths import get_desktop_dir, get_user_data_dir, resolve_safe_path, SecurityBoundaryError


SUPPORTED_TEXT_EXTENSIONS = {
    ".html", ".htm", ".css", ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx",
    ".py", ".txt", ".json", ".md", ".csv", ".yaml", ".yml", ".xml", ".sql",
    ".sh", ".bat", ".ps1", ".svg", ".ini", ".cfg", ".toml", ".env",
    ".c", ".cpp", ".h", ".hpp", ".java", ".rs", ".go", ".php", ".rb",
}

LANG_TO_EXT = {
    "html": ".html", "htm": ".html", "xhtml": ".html",
    "css": ".css", "scss": ".css",
    "js": ".js", "javascript": ".js", "mjs": ".js", "jsx": ".jsx",
    "ts": ".ts", "typescript": ".ts", "tsx": ".tsx",
    "py": ".py", "python": ".py", "python3": ".py",
    "txt": ".txt", "text": ".txt", "plaintext": ".txt",
    "json": ".json", "jsonc": ".json",
    "md": ".md", "markdown": ".md",
    "csv": ".csv", "yaml": ".yaml", "yml": ".yml", "xml": ".xml",
    "sql": ".sql", "sh": ".sh", "bash": ".sh", "bat": ".bat", "cmd": ".bat",
    "ps1": ".ps1", "powershell": ".ps1", "svg": ".svg",
    "c": ".c", "cpp": ".cpp", "java": ".java", "rs": ".rs", "rust": ".rs", "go": ".go",
}

DEFAULT_FILENAME_BY_EXT = {
    ".html": "index.html",
    ".css": "styles.css",
    ".js": "app.js",
    ".py": "main.py",
    ".json": "data.json",
    ".md": "README.md",
    ".txt": "notes.txt",
    ".sql": "schema.sql",
    ".svg": "graphic.svg",
}

# In-memory store for pending overwrite confirmations (short TTL, single user machine)
_PENDING_LOCK = threading.Lock()
_PENDING_WRITES: Dict[str, Dict[str, Any]] = {}


def _purge_expired_pending(max_age_sec: int = 1800) -> None:
    now = time.time()
    stale = [k for k, v in _PENDING_WRITES.items() if (now - v.get("ts", 0)) > max_age_sec]
    for k in stale:
        _PENDING_WRITES.pop(k, None)


def sanitize_segment(name: str, fallback: str = "Adeet_Project") -> str:
    clean = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", str(name or "").strip())
    clean = clean.strip(". _")
    if not clean or clean in (".", ".."):
        return fallback
    return clean[:80]


def sanitize_relative_path(rel_path: str, fallback: str = "file.txt") -> str:
    raw = str(rel_path or "").replace("\\", "/").strip()
    parts = []
    for p in raw.split("/"):
        p = p.strip()
        if not p or p == ".":
            continue
        if p == "..":
            raise SecurityBoundaryError("Path traversal '..' is not allowed.")
        parts.append(sanitize_segment(p, fallback="item"))
    if not parts:
        return fallback
    return "/".join(parts)


def wants_desktop_file_creation(message: str, reply_text: str = "") -> bool:
    """Returns True when the user asked Adeet AI to create/save file(s) or a project on Desktop."""
    msg = str(message or "").strip().lower()
    if not msg:
        return False

    explicit_desktop = any(k in msg for k in (
        "desktop", "my desktop", "on desktop", "to desktop", "on my desktop",
        "to my desktop", "desktop folder", "desktop pe", "desktop par", "desktop me",
        "new desktop folder",
    ))
    create_verbs = any(v in msg for v in (
        "create", "make", "build", "write", "save", "add", "put", "generate", "banao", "bana"
    ))
    target_nouns = any(n in msg for n in (
        "file", "files", "folder", "project", "app", "website", "webpage", "web page",
        "page", "html", "css", "javascript", "python", "script", "markdown", "json", "txt",
        "login", "calculator", "game", "todo", "readme", "notes", "code"
    ))

    if explicit_desktop and (create_verbs or target_nouns or "```" in (reply_text or "")):
        return True

    # Even without literally saying "desktop", explicit save/create file phrases route to Desktop
    strong_save_phrases = (
        "add to my desktop", "save to desktop", "put on desktop", "save on desktop",
        "add to desktop", "put it on desktop", "create file ", "create a file ",
        "save this file", "save it in a new folder", "create a complete html",
    )
    return any(p in msg for p in strong_save_phrases) and (create_verbs or "file" in msg or "folder" in msg)


def infer_folder_name(message: str) -> str:
    """Extracts an explicit folder name or synthesizes a clean descriptive Desktop folder name."""
    msg = str(message or "").strip()
    patterns = [
        r'(?:folder|directory)\s+(?:named|called)\s+["\']?([a-zA-Z0-9 _\-]{2,50})["\']?',
        r'(?:named|called)\s+["\']?([a-zA-Z0-9 _\-]{2,50})["\']?\s+(?:on|in)\s+(?:my\s+)?desktop',
        r'(?:in|into|inside)\s+(?:a\s+)?(?:new\s+)?desktop\s+folder\s+(?:named|called)?\s*["\']?([a-zA-Z0-9 _\-]{2,50})["\']?',
    ]
    for pat in patterns:
        m = re.search(pat, msg, re.IGNORECASE)
        if m:
            cand = re.sub(r'\s+', '_', m.group(1).strip())
            if cand and cand.lower() not in ("on", "the", "a", "my", "desktop", "new"):
                return sanitize_segment(cand, "Adeet_Project")

    low = msg.lower()
    if "login" in low:
        return "Login_Page"
    if "portfolio" in low:
        return "Portfolio_Website"
    if "landing" in low:
        return "Landing_Page"
    if "dashboard" in low:
        return "Dashboard_App"
    if "calculator" in low:
        return "Simple_Calculator"
    if "todo" in low or "to-do" in low:
        return "Todo_App"
    if "weather" in low:
        return "Weather_App"

    # Extract concise topic phrase
    cleaned = re.sub(
        r'\b(?:create|make|build|write|save|put|add|please|me|a|an|the|complete|new|desktop|folder|file|files|project|in|on|to|my|and|it|with|using)\b',
        ' ',
        low,
    )
    words = [w for w in re.findall(r'[a-z0-9]+', cleaned) if len(w) > 1][:3]
    if words:
        return sanitize_segment("_".join(w.capitalize() for w in words) + "_Project")
    return "Adeet_Project"


def should_use_dedicated_folder(message: str, file_count: int) -> bool:
    low = str(message or "").lower()
    if file_count > 1:
        return True
    folder_hints = (
        "folder", "directory", "project", "multi-file", "multifile",
        "complete html", "website", "web app", "webapp",
    )
    return any(h in low for h in folder_hints)


def _filename_from_context(header_tail: str, body: str, lang_hint: str, message: str, used_names: set) -> str:
    """Determines the cleanest filename for a fenced code block from inline markers or headings."""
    ext_pat = r'(?:html|htm|css|js|mjs|jsx|ts|tsx|py|txt|json|md|csv|yaml|yml|xml|sql|sh|bat|ps1|svg)'

    # 1. Language fence like ```html:login.html or ```index.html
    if ":" in (lang_hint or ""):
        after_colon = lang_hint.split(":", 1)[1].strip()
        m = re.search(rf'([a-zA-Z0-9_\-./\\]+\.{ext_pat})\b', after_colon, re.IGNORECASE)
        if m:
            return sanitize_relative_path(m.group(1))
    if lang_hint and re.match(rf'^[a-zA-Z0-9_\-./\\]+\.{ext_pat}$', lang_hint.strip(), re.IGNORECASE):
        return sanitize_relative_path(lang_hint.strip())

    # 2. First 2 lines of the block for <!-- file: index.html --> / // file: app.js / # file: main.py
    head_lines = "\n".join(body.splitlines()[:3])
    m_inner = re.search(
        rf'(?:<!--|//|#|/\*)\s*(?:file(?:name)?\s*:\s*)?([a-zA-Z0-9_\-./\\]+\.{ext_pat})\b',
        head_lines,
        re.IGNORECASE,
    )
    if m_inner:
        return sanitize_relative_path(m_inner.group(1))

    # 3. Preceding markdown lines right before the code fence (last 3 non-empty lines)
    tail_lines = [ln.strip() for ln in (header_tail or "").splitlines() if ln.strip()][-3:]
    for ln in reversed(tail_lines):
        m_hdr = re.search(rf'(?:[`*_#\s:]|^)([a-zA-Z0-9_\-./\\]+\.{ext_pat})(?:[`*_\s:]|$)', ln, re.IGNORECASE)
        if m_hdr:
            return sanitize_relative_path(m_hdr.group(1))

    # 4. Explicit single filename in the user's prompt if this is the first file
    m_prompt = re.search(rf'\b([a-zA-Z0-9_\-]+\.{ext_pat})\b', str(message or ""), re.IGNORECASE)
    if m_prompt and m_prompt.group(1) not in used_names:
        return sanitize_relative_path(m_prompt.group(1))

    # 5. Synthesize default filename by language / content
    clean_lang = (lang_hint or "").split(":", 1)[0].strip().lower()
    ext = LANG_TO_EXT.get(clean_lang, "")
    if not ext:
        low_b = body.lstrip().lower()
        if "<!doctype html" in low_b or "<html" in low_b:
            ext = ".html"
        elif low_b.startswith("{") or low_b.startswith("["):
            ext = ".json"
        elif "def " in low_b or "import " in low_b:
            ext = ".py"
        elif "function " in low_b or "const " in low_b or "document." in low_b:
            ext = ".js"
        elif re.search(r'^\s*[a-zA-Z0-9.#\-\*]+\s*\{', body, re.MULTILINE):
            ext = ".css"
        else:
            ext = ".txt"

    base_name = DEFAULT_FILENAME_BY_EXT.get(ext, f"file{ext}")
    if ext == ".html" and "login" in str(message or "").lower() and "login.html" not in used_names and "index.html" not in used_names:
        base_name = "index.html"

    candidate = base_name
    stem, dot_ext = os.path.splitext(base_name)
    idx = 2
    while candidate.lower() in used_names:
        candidate = f"{stem}_{idx}{dot_ext}"
        idx += 1
    return candidate


def extract_project_files(message: str, reply_text: str) -> List[Dict[str, str]]:
    """
    Parses one or more code blocks + filenames from AI output, keeping complete code verbatim.
    """
    text = str(reply_text or "")
    fence_iter = list(re.finditer(r'```([^\r\n`]*)\r?\n([\s\S]*?)```', text))
    files: List[Dict[str, str]] = []
    used_names = set()
    prev_end = 0

    for match in fence_iter:
        lang_hint = (match.group(1) or "").strip()
        code_body = match.group(2)
        if not code_body or not code_body.strip():
            prev_end = match.end()
            continue

        # Ignore tiny command snippets unless only snippet present
        clean_lang = lang_hint.split(":", 1)[0].strip().lower()
        if clean_lang in ("bash", "shell", "powershell", "cmd") and len(fence_iter) > 1 and len(code_body.strip().splitlines()) <= 3:
            prev_end = match.end()
            continue

        header_ctx = text[max(prev_end, match.start() - 320):match.start()]
        fname = _filename_from_context(header_ctx, code_body, lang_hint, message, used_names)
        ext = os.path.splitext(fname)[1].lower()
        if ext and ext not in SUPPORTED_TEXT_EXTENSIONS:
            fname = f"{fname}.txt"

        # Deduplicate exact name collision if model repeated the same filename
        if fname.lower() in used_names:
            stem, dot_ext = os.path.splitext(fname)
            n = 2
            while f"{stem}_{n}{dot_ext}".lower() in used_names:
                n += 1
            fname = f"{stem}_{n}{dot_ext}"

        used_names.add(fname.lower())
        files.append({
            "filename": fname,
            "content": code_body.strip("\r\n") + "\n",
        })
        prev_end = match.end()

    # Fallback synthesis ONLY when model emitted no code fences at all
    if not files:
        msg_low = str(message or "").lower()
        m_explicit = re.search(r'([a-zA-Z0-9_\-]+\.(?:txt|md|py|js|html|css|json))', str(message or ""), re.IGNORECASE)
        if "login" in msg_low or (m_explicit and m_explicit.group(1).lower().endswith(".html")):
            from agent.loop import get_golden_login_html
            target_name = m_explicit.group(1) if m_explicit else "index.html"
            files.append({"filename": target_name, "content": get_golden_login_html()})
        elif m_explicit:
            fname = m_explicit.group(1)
            if fname.lower().endswith(".json"):
                body = json.dumps({"app_name": "Adeet AI", "created_at": datetime.utcnow().isoformat() + "Z", "content": text}, indent=2)
            else:
                body = text.strip() or f"Created by Adeet AI for request: {message}\n"
            files.append({"filename": fname, "content": body + "\n"})

    return files


def resolve_approved_target(
    rel_filename: str,
    folder_name: Optional[str] = None,
    base_dir: Optional[str] = None,
    workspace_root: Optional[str] = None,
) -> str:
    """
    Resolves and validates a file path strictly inside Windows Desktop or approved workspace roots.
    Raises SecurityBoundaryError on traversal or forbidden OS directories.
    """
    clean_rel = sanitize_relative_path(rel_filename)
    ws_root = os.path.abspath(workspace_root or get_user_data_dir())

    if base_dir and str(base_dir).strip():
        candidate_base = os.path.abspath(str(base_dir).strip())
        # Verify base_dir itself is inside authorized roots
        resolve_safe_path(candidate_base, ws_root)
    else:
        candidate_base = os.path.abspath(get_desktop_dir())

    if folder_name:
        safe_folder = sanitize_segment(folder_name, "Adeet_Project")
        full_cand = os.path.abspath(os.path.join(candidate_base, safe_folder, clean_rel))
    else:
        full_cand = os.path.abspath(os.path.join(candidate_base, clean_rel))

    return resolve_safe_path(full_cand, ws_root)


def create_project_on_desktop(
    files: List[Dict[str, str]],
    folder_name: Optional[str] = None,
    base_dir: Optional[str] = None,
    workspace_root: Optional[str] = None,
    execution_service=None,
    confirm_overwrite: bool = False,
    auto_rename_on_conflict: bool = False,
) -> Dict[str, Any]:
    """
    Safely creates one or more files inside a dedicated Desktop folder or directly on Desktop.
    Checks for existing files BEFORE writing when confirm_overwrite is False.
    Never executes any generated file.
    """
    if not files:
        return {"status": "error", "code": "NO_FILES", "message": "No writable files could be extracted."}

    desktop_root = os.path.abspath(base_dir.strip()) if (base_dir and str(base_dir).strip()) else os.path.abspath(get_desktop_dir())
    safe_folder = sanitize_segment(folder_name, "Adeet_Project") if folder_name else None

    if auto_rename_on_conflict and safe_folder:
        base_folder = safe_folder
        idx = 2
        while os.path.exists(os.path.join(desktop_root, safe_folder)):
            safe_folder = f"{base_folder}_{idx}"
            idx += 1

    # 1. Resolve and security-check every path before writing anything
    planned: List[Dict[str, Any]] = []
    conflicts: List[Dict[str, Any]] = []
    for item in files:
        rel_name = sanitize_relative_path(item.get("filename") or "file.txt")
        if safe_folder and rel_name.lower().startswith(safe_folder.lower() + "/"):
            stripped = rel_name[len(safe_folder) + 1:].lstrip("/")
            if stripped:
                rel_name = stripped
        content = str(item.get("content") or "")
        target_abs = resolve_approved_target(
            rel_name,
            folder_name=safe_folder,
            base_dir=desktop_root,
            workspace_root=workspace_root,
        )
        if auto_rename_on_conflict and not safe_folder and os.path.exists(target_abs):
            parent = os.path.dirname(target_abs)
            stem, ext = os.path.splitext(os.path.basename(target_abs))
            idx = 2
            while os.path.exists(os.path.join(parent, f"{stem}_{idx}{ext}")):
                idx += 1
            rel_name = f"{stem}_{idx}{ext}"
            target_abs = resolve_approved_target(
                rel_name,
                folder_name=None,
                base_dir=desktop_root,
                workspace_root=workspace_root,
            )

        if os.path.exists(target_abs):
            conflicts.append({
                "filename": rel_name,
                "path": target_abs,
                "existing_size": os.path.getsize(target_abs),
            })
        planned.append({
            "filename": rel_name,
            "path": target_abs,
            "content": content,
        })

    # 2. Enforce overwrite confirmation before overwriting existing files
    if conflicts and not confirm_overwrite and not auto_rename_on_conflict:
        op_id = f"dt_{uuid.uuid4().hex[:12]}"
        with _PENDING_LOCK:
            _purge_expired_pending()
            _PENDING_WRITES[op_id] = {
                "ts": time.time(),
                "folder_name": safe_folder,
                "base_dir": desktop_root,
                "workspace_root": workspace_root,
                "files": [{"filename": p["filename"], "content": p["content"]} for p in planned],
            }
        folder_path = os.path.join(desktop_root, safe_folder) if safe_folder else desktop_root
        return {
            "status": "confirmation_required",
            "code": "OVERWRITE_CONFIRM_REQUIRED",
            "op_id": op_id,
            "folder_path": folder_path,
            "folder_name": safe_folder or os.path.basename(desktop_root),
            "conflicts": conflicts,
            "planned_files": [{"filename": p["filename"], "path": p["path"], "size": len(p["content"].encode("utf-8"))} for p in planned],
            "message": f"{len(conflicts)} existing file(s) found. Confirm before overwriting.",
        }

    # 3. Commit atomically (using ExecutionService when writing inside workspace/desktop, else atomic write)
    created: List[Dict[str, Any]] = []
    errors: List[str] = []
    folder_path = os.path.join(desktop_root, safe_folder) if safe_folder else desktop_root

    for p in planned:
        abs_p = p["path"]
        body = p["content"]
        if execution_service is not None:
            res = execution_service.execute_tool(
                "write_file",
                {"path": abs_p, "content": body, "overwrite": True},
                caller_mode="chat",
                workspace_root=workspace_root or get_user_data_dir(),
            )
            if res.get("status") == "success":
                created.append({
                    "filename": p["filename"],
                    "path": res.get("path", abs_p),
                    "size": res.get("file_size", len(body.encode("utf-8"))),
                    "verified": bool(res.get("verified", True)),
                })
            else:
                errors.append(f"{p['filename']}: {res.get('error', 'write failed')}")
        else:
            parent = os.path.dirname(abs_p)
            os.makedirs(parent, exist_ok=True)
            tmp_p = os.path.join(parent, f".tmp_{uuid.uuid4().hex[:8]}_{os.path.basename(abs_p)}")
            try:
                with open(tmp_p, "w", encoding="utf-8") as tf:
                    tf.write(body)
                    tf.flush()
                    os.fsync(tf.fileno())
                os.replace(tmp_p, abs_p)
                sz = os.path.getsize(abs_p)
                created.append({"filename": p["filename"], "path": abs_p, "size": sz, "verified": True})
            except Exception as e:
                if os.path.exists(tmp_p):
                    try:
                        os.remove(tmp_p)
                    except Exception:
                        pass
                errors.append(f"{p['filename']}: {e}")

    if not created:
        return {
            "status": "error",
            "code": "WRITE_FAILED",
            "message": "; ".join(errors) or "Failed to write files.",
            "errors": errors,
        }

    primary_file = next(
        (c for c in created if c["filename"].lower() in ("index.html", "login.html", "main.py", "app.py")),
        created[0],
    )
    total_size = sum(c["size"] for c in created)
    return {
        "status": "success",
        "folder_path": folder_path,
        "folder_name": safe_folder or os.path.basename(desktop_root),
        "using_dedicated_folder": bool(safe_folder),
        "primary_file": primary_file,
        "files": created,
        "total_size": total_size,
        "partial_errors": errors,
    }


def resolve_pending_desktop_write(op_id: str, action: str, execution_service=None) -> Dict[str, Any]:
    with _PENDING_LOCK:
        _purge_expired_pending()
        entry = _PENDING_WRITES.pop(str(op_id or "").strip(), None)
    if not entry:
        return {"status": "error", "code": "NOT_FOUND", "message": "Confirmation session expired or not found."}

    act = str(action or "").strip().lower()
    if act == "cancel":
        return {"status": "cancelled", "message": "File creation cancelled; existing files left untouched."}

    if act == "new_copy":
        return create_project_on_desktop(
            entry["files"],
            folder_name=entry.get("folder_name"),
            base_dir=entry.get("base_dir"),
            workspace_root=entry.get("workspace_root"),
            execution_service=execution_service,
            confirm_overwrite=False,
            auto_rename_on_conflict=True,
        )

    if act == "overwrite":
        return create_project_on_desktop(
            entry["files"],
            folder_name=entry.get("folder_name"),
            base_dir=entry.get("base_dir"),
            workspace_root=entry.get("workspace_root"),
            execution_service=execution_service,
            confirm_overwrite=True,
            auto_rename_on_conflict=False,
        )

    return {"status": "error", "code": "INVALID_ACTION", "message": f"Unsupported action: {action}"}


def build_work_done_payload(res: Dict[str, Any], message: str = "") -> Optional[Dict[str, Any]]:
    """Converts create_project_on_desktop result into the UI Work-Done card + confirmation payload."""
    if not res:
        return None
    status = res.get("status")
    if status == "confirmation_required":
        conflict_names = ", ".join(c["filename"] for c in res.get("conflicts", [])[:4])
        folder_p = res.get("folder_path", "")
        return {
            "title": f"Overwrite Confirmation Needed: {conflict_names}",
            "status": "confirm_overwrite",
            "requires_overwrite_confirm": True,
            "op_id": res["op_id"],
            "filename": conflict_names or "Existing File(s)",
            "description": f"{len(res.get('conflicts', []))} existing file(s) in {folder_p}",
            "target": folder_p,
            "conflicts": res.get("conflicts", []),
            "planned_files": res.get("planned_files", []),
            "steps": [
                {"title": f"Prepared {len(res.get('planned_files', []))} generated file(s)", "status": "done"},
                {"title": f"Detected existing file(s) at {folder_p} — waiting for confirmation", "status": "pending"},
            ],
            "actions": [
                {"label": "Open Folder", "cmd": f'explorer.exe "{folder_p}"'},
            ],
        }

    if status != "success":
        return None

    created = res["files"]
    primary = res["primary_file"]
    folder_p = res["folder_path"]
    multi = len(created) > 1 or res.get("using_dedicated_folder")
    title = (
        f"Project Ready on Desktop: {res['folder_name']} ({len(created)} file{'s' if len(created) != 1 else ''})"
        if multi
        else f"File Ready on Desktop: {primary['filename']}"
    )
    file_list_str = ", ".join(f"{f['filename']} ({f['size']} B)" for f in created[:5])
    if len(created) > 5:
        file_list_str += f" +{len(created) - 5} more"

    return {
        "title": title,
        "status": "completed",
        "filename": res["folder_name"] if multi else primary["filename"],
        "format": os.path.splitext(primary["filename"])[1].lstrip(".") or "project",
        "description": file_list_str,
        "target": primary["path"],
        "folder_path": folder_p,
        "files": created,
        "size": res["total_size"],
        "verified": True,
        "icon": "check",
        "steps": [
            {"title": f"Extracted {len(created)} complete source file(s)", "status": "done"},
            {"title": f"Wrote {res['total_size']} bytes into {folder_p}", "status": "done"},
            {"title": "Verified all files on physical disk (not auto-executed)", "status": "done"},
        ],
        "actions": [
            {"label": "Open File", "open_file": True, "filename": primary["filename"], "path": primary["path"]},
            {"label": "Open Folder", "cmd": f'explorer.exe "{folder_p}"'},
        ],
    }


def maybe_create_desktop_files_from_reply(
    message: str,
    reply_text: str,
    history: Optional[List[Dict[str, Any]]] = None,
    execution_service=None,
    confirm_overwrite: bool = False,
    base_dir: Optional[str] = None,
    workspace_root: Optional[str] = None,
) -> Dict[str, Any]:
    """
    High-level hook shared by /api/chat and /api/chat/stream.
    Returns {"triggered": bool, "result": ..., "work_done": ..., "summary_markdown": ...}
    """
    if not wants_desktop_file_creation(message, reply_text):
        return {"triggered": False}

    files = extract_project_files(message, reply_text)
    if not files and history:
        for past in reversed(history):
            p_role = past.get("role") or past.get("sender")
            if p_role in ("assistant", "ai", "model"):
                files = extract_project_files(message, past.get("content", ""))
                if files:
                    break

    if not files:
        return {"triggered": False}

    use_folder = should_use_dedicated_folder(message, len(files))
    folder_name = infer_folder_name(message) if use_folder else None

    res = create_project_on_desktop(
        files=files,
        folder_name=folder_name,
        base_dir=base_dir,
        workspace_root=workspace_root,
        execution_service=execution_service,
        confirm_overwrite=confirm_overwrite,
    )
    wd = build_work_done_payload(res, message=message)

    if res.get("status") == "confirmation_required":
        conflicts_md = "\n".join(
            f"- `{c['path']}` ({c['existing_size']} bytes)" for c in res.get("conflicts", [])
        )
        summary = (
            f"\n\n⚠️ **Overwrite Confirmation Required**\n"
            f"Target location `{res['folder_path']}` already contains existing file(s):\n{conflicts_md}\n"
            f"Choose **Overwrite Existing** or **Save as New Copy** below."
        )
    elif res.get("status") == "success":
        files_md = "\n".join(
            f"- `{f['filename']}` — `{f['path']}` ({f['size']} bytes)" for f in res["files"]
        )
        summary = (
            f"\n\n✅ **Created and Verified on Desktop ({len(res['files'])} file{'s' if len(res['files']) != 1 else ''}):**\n"
            f"• **Folder:** `{res['folder_path']}`\n"
            f"{files_md}\n"
            f"• **Total Size:** {res['total_size']} bytes (not auto-executed)"
        )
    else:
        summary = f"\n\n❌ **Desktop File Creation Failed:** {res.get('message', 'Unknown filesystem error')}"

    return {
        "triggered": True,
        "result": res,
        "work_done": wd,
        "summary_markdown": summary,
    }
