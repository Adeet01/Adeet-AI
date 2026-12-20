"""
Centralized Path & Environment Resolver for Adeet AI
Separates application code/binaries (read-only in Program Files) from
user-writable configurations, database, sessions, and reminders (%LOCALAPPDATA%\\Adeet AI).
"""

import os
import sys
import shutil

APP_NAME = "Adeet AI"
APP_DIR_NAME = "Adeet AI"

def get_bundle_dir() -> str:
    """Returns the read-only directory containing packaged static resources, templates, and binaries."""
    if getattr(sys, 'frozen', False):
        return getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(sys.executable)))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def get_install_dir() -> str:
    """Returns directory where the executable resides."""
    if getattr(sys, 'frozen', False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def get_user_data_dir() -> str:
    """
    Returns the user data directory:
    - In development mode (not frozen and local repo), uses local directory to protect production.
    - When frozen / installed, uses %LOCALAPPDATA%\\Adeet AI (guaranteed write access, survives upgrades).
    """
    # Check override env var for testing
    override = os.environ.get("ADEET_USER_DATA_DIR")
    if override:
        os.makedirs(override, exist_ok=True)
        return override

    if getattr(sys, 'frozen', False):
        local_appdata = os.environ.get("LOCALAPPDATA", os.path.expanduser("~"))
        user_dir = os.path.join(local_appdata, APP_DIR_NAME)
    else:
        # Development mode: default to repository base directory
        user_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    os.makedirs(user_dir, exist_ok=True)
    return user_dir

def get_config_path() -> str:
    """Returns path to user config.json, auto-seeding defaults if not found."""
    user_dir = get_user_data_dir()
    user_config = os.path.join(user_dir, "config.json")
    if not os.path.exists(user_config):
        # Look for default template in bundle_dir or install_dir
        bundle_config = os.path.join(get_bundle_dir(), "config.json")
        install_config = os.path.join(get_install_dir(), "config.json")
        src = bundle_config if os.path.exists(bundle_config) else install_config
        if os.path.exists(src):
            try:
                shutil.copy2(src, user_config)
            except Exception:
                pass
    return user_config

def get_db_path() -> str:
    """Returns path to SQLite database adeet_memory.db in user data dir."""
    user_dir = get_user_data_dir()
    user_db = os.path.join(user_dir, "adeet_memory.db")
    if not os.path.exists(user_db):
        bundle_db = os.path.join(get_bundle_dir(), "adeet_memory.db")
        install_db = os.path.join(get_install_dir(), "adeet_memory.db")
        src = bundle_db if os.path.exists(bundle_db) else install_db
        if os.path.exists(src):
            try:
                shutil.copy2(src, user_db)
            except Exception:
                pass
    return user_db

def get_sessions_path() -> str:
    """Returns path to chat_sessions.json in user data dir."""
    user_dir = get_user_data_dir()
    user_sessions = os.path.join(user_dir, "chat_sessions.json")
    if not os.path.exists(user_sessions):
        bundle_sessions = os.path.join(get_bundle_dir(), "chat_sessions.json")
        install_sessions = os.path.join(get_install_dir(), "chat_sessions.json")
        src = bundle_sessions if os.path.exists(bundle_sessions) else install_sessions
        if os.path.exists(src):
            try:
                shutil.copy2(src, user_sessions)
            except Exception:
                pass
    return user_sessions

def get_reminders_path() -> str:
    """Returns path to reminders.json in user data dir."""
    return os.path.join(get_user_data_dir(), "reminders.json")

def get_memory_path() -> str:
    """Returns path to persistent_memory.json in user data dir, seeding from bundle/install if absent."""
    user_dir = get_user_data_dir()
    user_mem = os.path.join(user_dir, "persistent_memory.json")
    if not os.path.exists(user_mem):
        bundle_mem = os.path.join(get_bundle_dir(), "persistent_memory.json")
        install_mem = os.path.join(get_install_dir(), "persistent_memory.json")
        src = bundle_mem if os.path.exists(bundle_mem) else install_mem
        if os.path.exists(src):
            try:
                shutil.copy2(src, user_mem)
            except Exception:
                pass
    return user_mem

def extract_requested_filename(task: str, code_content: str = "", default_ext: str = "") -> str:
    """
    Extracts or resolves the target filename and extension from a user request.
    1. Checks explicit filenames with extension (e.g. login.html, notes.txt, settings.json).
    2. Resolves semantic intents (e.g. 'login page' -> login.html, 'notes' -> notes.txt).
    3. Infers extension from code block language or syntax.
    4. Never defaults to output.txt unless explicitly requested.
    """
    import re
    t_clean = (task or "").strip()
    t_lower = t_clean.lower()
    c_lower = (code_content or "").strip().lower()
    d_ext = (default_ext or "").lower().strip().lstrip(".")

    # 1. Explicit filename with extension in task description
    m_explicit = re.search(r'\b([a-zA-Z0-9_\-]+\.(?:html|htm|txt|json|py|js|css|csv|md|bat|ps1|docx|xlsx|pdf|pptx))\b', t_clean, re.IGNORECASE)
    if m_explicit:
        return m_explicit.group(1)

    # 1b. Semantic keywords for Excel / Spreadsheet (.xlsx)
    is_excel = any(k in t_lower for k in [
        "excel", "exel", "esel", "excle", "exl", "xlsx", "xls",
        "spreadsheet", "spread sheet", "spreadsheets", "csv to excel", "sheet", "sheets"
    ]) or any(w in t_lower for w in ["marks sheet", "mark sheet", "prodoct manager", "product manager"])
    if is_excel or d_ext in ["xlsx", "xls"]:
        # Look for named pattern e.g. "name prodoct manager", "named product comparison"
        m_name = re.search(r'(?:file\s+name|named?|called)\s+([a-zA-Z0-9_\-\s]+?)(?:\s+(?:in\s+which|with|for|to|on)|\.xlsx|$)', t_clean, re.IGNORECASE)
        if m_name:
            raw_n = m_name.group(1).strip()
            raw_n = re.sub(r'\bprodoct\b', 'Product', raw_n, flags=re.IGNORECASE)
            clean_n = re.sub(r'[^a-zA-Z0-9_]+', '_', raw_n.title()).strip('_')
            if clean_n:
                return f"{clean_n}.xlsx"
        if "product" in t_lower or "prodoct" in t_lower:
            return "Product_Manager_Comparison.xlsx"
        if any(w in t_lower for w in ["mark", "marks", "school", "student"]):
            return "Demo_School_Marks.xlsx"
        if any(w in t_lower for w in ["budget", "expense", "cost"]):
            return "Budget_Tracker.xlsx"
        if any(w in t_lower for w in ["task", "todo", "schedule"]):
            return "Tasks_Schedule.xlsx"
        if any(w in t_lower for w in ["sales", "revenue"]):
            return "Sales_Report.xlsx"
        return "Adeet_Spreadsheet.xlsx"

    # 2. Semantic keywords for Web / HTML
    if any(k in t_lower for k in ["login page", "login screen", "login form", "login ui", "login window", "login"]):
        return "login.html"
    if any(k in t_lower for k in ["signup page", "register page", "registration form", "signup form", "register"]):
        return "signup.html"
    if any(k in t_lower for k in ["portfolio page", "portfolio website", "portfolio site"]):
        return "portfolio.html"
    if any(k in t_lower for k in ["landing page", "homepage", "home page"]):
        return "index.html"
    if any(k in t_lower for k in ["dashboard", "admin dashboard", "analytics page"]):
        return "dashboard.html"

    # 3. Semantic keywords for JSON / Settings / Config
    if any(k in t_lower for k in ["settings.json", "setting", "settings", "config.json", "config", "configuration", "json object", "json file", "json data"]):
        return "settings.json"

    # 4. Semantic keywords for Notes / TXT
    if any(k in t_lower for k in ["notes.txt", "notes", "note", "meeting notes", "text file", "txt file", "memo"]):
        return "notes.txt"
    if "todo list" in t_lower or "todo.txt" in t_lower:
        return "todo.txt"

    # 5. Semantic keywords for Games / Apps
    if "snake" in t_lower:
        return "snake_game.html" if (d_ext in ["html", "htm"] or "html" in t_lower) else "snake_game.py"
    if "calculator" in t_lower or "calc" in t_lower:
        return "calculator.html" if (d_ext in ["html", "htm"] or "html" in t_lower) else "calculator_app.py"
    if "weather" in t_lower:
        return "weather_app.html" if (d_ext in ["html", "htm"] or "html" in t_lower) else "weather_app.py"
    if "todo" in t_lower:
        return "todo_app.html" if (d_ext in ["html", "htm"] or "html" in t_lower) else "todo_app.py"

    # 6. Content / Language inspection
    if d_ext in ["html", "htm"] or "<!doctype html" in c_lower or "<html" in c_lower:
        return "index.html"
    if d_ext == "json" or (c_lower.startswith("{") and c_lower.endswith("}")):
        return "data.json"
    if d_ext == "css" or "body {" in c_lower or ":root" in c_lower:
        return "style.css"
    if d_ext in ["js", "javascript"] or "document.getelementbyid" in c_lower or "addEventListener" in c_lower:
        return "script.js"
    if d_ext in ["py", "python"] or "def " in c_lower or "import " in c_lower:
        return "app.py"
    if d_ext in ["md", "markdown"] or "# " in c_lower:
        return "README.md"
    if d_ext == "csv":
        return "data.csv"

    if d_ext:
        return f"output.{d_ext}" if "output" in t_lower else f"app.{d_ext}"

    return "notes.txt"

def get_desktop_dir() -> str:
    """
    Reliably resolves the real Windows Desktop directory:
    1. Checks ADEET_DESKTOP_DIR environment variable override (for testing/sandboxing).
    2. Uses Windows Shell API (SHGetFolderPathW CSIDL_DESKTOP = 0).
    3. Queries Windows Registry User Shell Folders (handles OneDrive Desktop and roaming/redirected profiles).
    4. Falls back to standard %USERPROFILE%\\OneDrive\\Desktop or %USERPROFILE%\\Desktop.
    """
    override = os.environ.get("ADEET_DESKTOP_DIR")
    if override:
        os.makedirs(override, exist_ok=True)
        return os.path.abspath(override)

    # 1. Windows API via ctypes SHGetFolderPathW
    try:
        import ctypes
        from ctypes import wintypes
        buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
        # CSIDL_DESKTOP = 0
        if ctypes.windll.shell32.SHGetFolderPathW(None, 0, None, 0, buf) == 0:
            desktop_path = buf.value
            if desktop_path and os.path.exists(desktop_path):
                return os.path.abspath(desktop_path)
    except Exception:
        pass

    # 2. Windows Registry: HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders
    try:
        import winreg
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
        )
        val, _ = winreg.QueryValueEx(key, "Desktop")
        winreg.CloseKey(key)
        expanded = os.path.expandvars(val)
        if expanded and os.path.exists(expanded):
            return os.path.abspath(expanded)
    except Exception:
        pass

    # 3. Fallbacks: OneDrive or USERPROFILE
    user_profile = os.environ.get("USERPROFILE", os.path.expanduser("~"))
    onedrive_desktop = os.path.join(user_profile, "OneDrive", "Desktop")
    if os.path.exists(onedrive_desktop):
        return os.path.abspath(onedrive_desktop)

    std_desktop = os.path.join(user_profile, "Desktop")
    os.makedirs(std_desktop, exist_ok=True)
    return os.path.abspath(std_desktop)

def resolve_destination_path(target_desc: str, project_name: str = "") -> str:
    """
    Resolves human intent or relative path into an absolute destination path.
    Recognizes 'desktop', 'on desktop', 'my desktop', or relative paths.
    """
    clean = (target_desc or "").strip().lower()
    if not clean or any(w in clean for w in ["desktop", "on my desktop", "to my desktop", "on desktop"]):
        base = get_desktop_dir()
    elif os.path.isabs(target_desc):
        base = os.path.abspath(target_desc)
    else:
        base = os.path.abspath(os.path.join(get_user_data_dir(), "projects", target_desc))

    if project_name and not base.lower().endswith(project_name.lower()):
        return os.path.join(base, project_name)
    return base

class SecurityBoundaryError(PermissionError):
    pass

def get_authorized_roots(workspace_root: str):
    roots = [os.path.abspath(workspace_root)]
    dt = get_desktop_dir()
    if dt:
        roots.append(os.path.abspath(dt))
    u_prof = os.environ.get("USERPROFILE", "")
    if u_prof:
        d1 = os.path.join(u_prof, "Desktop")
        d2 = os.path.join(u_prof, "OneDrive", "Desktop")
        if os.path.exists(d1):
            roots.append(os.path.abspath(d1))
        if os.path.exists(d2):
            roots.append(os.path.abspath(d2))
    return list(set(roots))

def resolve_safe_path(requested_path: str, workspace_root: str) -> str:
    """
    Resolves requested_path relative to workspace_root or Windows Desktop.
    Ensures that the resolved absolute path resides strictly within authorized roots.
    """
    if not requested_path or not str(requested_path).strip():
        raise ValueError("Path cannot be empty.")

    clean_req = str(requested_path).strip()
    clean_lower = clean_req.lower().replace("\\", "/")

    # Route 'desktop/...' or '~/desktop/...' directly to Desktop
    if clean_lower.startswith("desktop/") or clean_lower.startswith("./desktop/"):
        rel = clean_req.split("/", 1)[-1].split("\\", 1)[-1]
        target_abs = os.path.abspath(os.path.join(get_desktop_dir(), rel))
    elif clean_lower == "desktop" or clean_lower == "./desktop":
        target_abs = os.path.abspath(get_desktop_dir())
    elif os.path.isabs(clean_req):
        target_abs = os.path.abspath(clean_req)
    else:
        target_abs = os.path.abspath(os.path.join(workspace_root, clean_req))

    authorized = get_authorized_roots(workspace_root)
    for root in authorized:
        try:
            common = os.path.commonpath([root, target_abs])
            if common == root:
                return target_abs
        except ValueError:
            continue

    raise SecurityBoundaryError(f"Access denied: '{requested_path}' escapes authorized boundaries.")

def ensure_user_directories():
    """Initializes and verifies user data directory and required files."""
    user_dir = get_user_data_dir()
    os.makedirs(user_dir, exist_ok=True)
    get_config_path()
    get_db_path()
    get_sessions_path()
    get_memory_path()
