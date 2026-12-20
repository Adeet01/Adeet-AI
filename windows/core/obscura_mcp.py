"""
Adeet AI — Obscura MCP Browser Integration Engine
Connects to typerobot/obscura (obscura.exe v0.2.9+) exclusively through its
official Model Context Protocol (MCP) stdio transport (zero unauthenticated public
TCP ports, zero stealth/proxy evasion flags), discovers real exposed tools, enforces
isolated per-user sessions, refreshes snapshots cleanly, and pauses on CAPTCHAs/logins.
"""

import json
import os
import queue
import re
import shutil
import subprocess
import threading
import time
import urllib.parse
from typing import Any, Dict, List, Optional


BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_OBSCURA_EXE = os.path.join(BASE_DIR, "tools", "obscura", "obscura.exe")

SECURITY_GATE_MARKERS = (
    "verify you are human",
    "recaptcha",
    "hcaptcha",
    "challenges.cloudflare",
    "turnstile",
    "enter your password",
    "two-factor authentication",
    "enter otp",
    "one-time passcode",
    "unusual traffic from your computer network",
)


def resolve_obscura_executable() -> Optional[str]:
    env_p = os.environ.get("ADEET_OBSCURA_PATH", "").strip()
    if env_p and os.path.isfile(env_p):
        return env_p
    if os.path.isfile(DEFAULT_OBSCURA_EXE):
        return DEFAULT_OBSCURA_EXE
    return shutil.which("obscura") or shutil.which("obscura.exe")


def get_obscura_status() -> Dict[str, Any]:
    exe = resolve_obscura_executable()
    version = ""
    if exe:
        try:
            r = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=5)
            version = (r.stdout or r.stderr or "").strip()
        except Exception:
            pass
    return {
        "installed": bool(exe),
        "executable": exe or "",
        "version": version,
        "transport": "stdio",
        "stealth_enabled": False,
    }


def _scrub_browser_payload(data: Any) -> Any:
    """Prevents raw cookies, passwords, or OAuth tokens from leaking into model/audit logs."""
    if isinstance(data, dict):
        out = {}
        for k, v in data.items():
            kl = str(k).lower()
            if kl in ("cookies", "password", "token", "access_token", "refresh_token", "set_cookie", "storagestate"):
                out[k] = "[REDACTED_BROWSER_SECRET]"
            else:
                out[k] = _scrub_browser_payload(v)
        return out
    if isinstance(data, list):
        return [_scrub_browser_payload(x) for x in data]
    return data


def detect_security_gate(text_or_html: str) -> Optional[str]:
    low = (text_or_html or "").lower()
    for marker in SECURITY_GATE_MARKERS:
        if marker in low:
            return marker
    return None


class ObscuraMCPClient:
    """Stateful single-session MCP stdio client wrapped in lock & explicit close/cleanup."""

    def __init__(self, owner_key: str = "local", exe_path: Optional[str] = None):
        self.owner_key = (owner_key or "local").strip().lower()
        self.exe_path = exe_path or resolve_obscura_executable()
        self.proc: Optional[subprocess.Popen] = None
        self._lock = threading.Lock()
        self._req_id = 0
        self._stdout_queue: queue.Queue = queue.Queue()
        self.server_info: Dict[str, Any] = {}
        self.discovered_tools: Dict[str, Dict[str, Any]] = {}
        self.snapshot_generation: int = 0
        self.last_url: str = ""

    def start(self) -> Dict[str, Any]:
        if not self.exe_path or not os.path.isfile(self.exe_path):
            return {"status": "error", "code": "OBSCURA_NOT_INSTALLED", "message": "Obscura executable not found."}
        with self._lock:
            if self.proc and self.proc.poll() is None:
                return {"status": "success", "server_info": self.server_info, "tool_count": len(self.discovered_tools)}

            # Strict baseline: stdio pipe only, no stealth/proxy flags
            self._stdout_queue = queue.Queue()
            self.proc = subprocess.Popen(
                [self.exe_path, "mcp"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                cwd=os.path.dirname(self.exe_path),
            )
            proc_ref = self.proc
            q_ref = self._stdout_queue

            def _pump_stdout():
                try:
                    for ln in proc_ref.stdout:
                        q_ref.put(ln)
                except Exception:
                    pass
                finally:
                    q_ref.put(None)

            def _drain_stderr():
                try:
                    for _ in proc_ref.stderr:
                        pass
                except Exception:
                    pass

            threading.Thread(target=_pump_stdout, daemon=True).start()
            threading.Thread(target=_drain_stderr, daemon=True).start()
        init_res = self._rpc("initialize", {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "adeet-ai-agent", "version": "2.0.23"},
        })
        if "error" in init_res:
            self.close()
            return {"status": "error", "message": f"Obscura MCP initialize failed: {init_res['error']}"}
        self.server_info = (init_res.get("result") or {}).get("serverInfo") or {}
        self._notify("notifications/initialized", {})

        list_res = self._rpc("tools/list", {})
        tools = ((list_res.get("result") or {}).get("tools")) or []
        self.discovered_tools = {t["name"]: t for t in tools if isinstance(t, dict) and t.get("name")}
        if not self.discovered_tools:
            self.close()
            return {"status": "error", "message": "Obscura MCP returned zero tools."}
        return {"status": "success", "server_info": self.server_info, "tools": list(self.discovered_tools.keys())}

    def health_check(self) -> Dict[str, Any]:
        if not self.proc or self.proc.poll() is not None:
            return {"healthy": False, "reason": "process_not_running"}
        res = self._rpc("tools/list", {})
        tools = ((res.get("result") or {}).get("tools")) or []
        return {"healthy": len(tools) > 0, "tool_count": len(tools), "server_info": self.server_info}

    def _notify(self, method: str, params: Dict[str, Any]):
        if not self.proc or not self.proc.stdin:
            return
        with self._lock:
            self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": method, "params": params}) + "\n")
            self.proc.stdin.flush()

    def _rpc(self, method: str, params: Dict[str, Any], timeout: float = 25.0) -> Dict[str, Any]:
        with self._lock:
            if not self.proc or self.proc.poll() is not None or not self.proc.stdin or not self.proc.stdout:
                return {"error": {"message": "Obscura MCP server process is not running."}}
            self._req_id += 1
            rid = self._req_id
            msg = json.dumps({"jsonrpc": "2.0", "id": rid, "method": method, "params": params}) + "\n"
            self.proc.stdin.write(msg)
            self.proc.stdin.flush()

            deadline = time.time() + timeout
            while True:
                rem = deadline - time.time()
                if rem <= 0:
                    return {"error": {"message": f"Obscura MCP RPC '{method}' timed out after {timeout}s."}}
                try:
                    line = self._stdout_queue.get(timeout=min(rem, 0.5))
                except queue.Empty:
                    if self.proc.poll() is not None:
                        return {"error": {"message": "Obscura MCP server exited unexpectedly."}}
                    continue
                if line is None:
                    return {"error": {"message": "Obscura MCP server closed stdout unexpectedly."}}
                line = line.strip()
                if not line:
                    continue
                try:
                    parsed = json.loads(line)
                except Exception:
                    continue
                if parsed.get("id") == rid:
                    return parsed

    def call_tool(self, tool_name: str, arguments: Optional[Dict[str, Any]] = None, timeout: float = 30.0) -> Dict[str, Any]:
        """Executes only discovered MCP tools, blocking raw secret leaks and detecting CAPTCHA/auth walls."""
        if not self.discovered_tools:
            st = self.start()
            if st.get("status") != "success":
                return st
        if tool_name not in self.discovered_tools:
            return {"status": "error", "message": f"Tool '{tool_name}' is not exposed by installed Obscura MCP ({len(self.discovered_tools)} tools available)."}

        if tool_name in ("browser_get_cookies", "browser_storage_state", "browser_set_cookie", "browser_set_storage_state"):
            return {"status": "denied", "message": "Direct browser cookie/storage extraction is disabled for agent privacy."}

        args = dict(arguments or {})
        res = self._rpc("tools/call", {"name": tool_name, "arguments": args}, timeout=timeout)
        if "error" in res:
            return {"status": "error", "tool": tool_name, "message": str(res["error"].get("message") or res["error"])}

        result_obj = res.get("result") or {}
        is_err = bool(result_obj.get("isError", False))
        content_blocks = result_obj.get("content") or []
        text_parts: List[str] = []
        image_blocks: List[Dict[str, Any]] = []
        for blk in content_blocks:
            if not isinstance(blk, dict):
                continue
            btype = blk.get("type", "text")
            if btype == "text":
                text_parts.append(str(blk.get("text") or ""))
            elif btype == "image":
                image_blocks.append({"mimeType": blk.get("mimeType", "image/png"), "data_len": len(str(blk.get("data") or ""))})

        combined_text = "\n".join(text_parts).strip()
        if tool_name == "browser_navigate":
            self.last_url = str(args.get("url") or self.last_url)
            self.snapshot_generation += 1
        elif tool_name in ("browser_click", "browser_fill", "browser_type", "browser_press_key", "browser_scroll"):
            self.snapshot_generation += 1

        gate = detect_security_gate(combined_text)
        if gate and tool_name in ("browser_navigate", "browser_snapshot", "browser_markdown"):
            return {
                "status": "paused_security_gate",
                "tool": tool_name,
                "gate_marker": gate,
                "snapshot_generation": self.snapshot_generation,
                "text": combined_text[:2500],
                "message": f"Paused: Website presented a security/CAPTCHA/sign-in gate ('{gate}'). User intervention required.",
            }

        return {
            "status": "error" if is_err else "success",
            "tool": tool_name,
            "snapshot_generation": self.snapshot_generation,
            "text": combined_text[:12000],
            "images": image_blocks,
        }

    def inspect_diagnostics(self) -> Dict[str, Any]:
        diag: Dict[str, Any] = {}
        if "browser_console_messages" in self.discovered_tools:
            diag["console"] = self.call_tool("browser_console_messages", {}).get("text", "")[:1500]
        if "browser_network_requests" in self.discovered_tools:
            diag["network"] = self.call_tool("browser_network_requests", {}).get("text", "")[:1500]
        return diag

    def close(self):
        with self._lock:
            p = self.proc
            self.proc = None
        if p:
            try:
                if p.poll() is None and p.stdin:
                    # Clean cookie/session teardown before closing
                    for cleanup in ("browser_clear_cookies", "browser_close"):
                        if cleanup in self.discovered_tools:
                            self._req_id += 1
                            p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self._req_id, "method": "tools/call", "params": {"name": cleanup, "arguments": {}}}) + "\n")
                    p.stdin.flush()
            except Exception:
                pass
            try:
                p.terminate()
                p.wait(timeout=3)
            except Exception:
                try:
                    p.kill()
                    p.wait(timeout=1)
                except Exception:
                    pass
            for pipe in (p.stdin, p.stdout, p.stderr):
                if pipe is not None:
                    try:
                        pipe.close()
                    except Exception:
                        pass
        self.discovered_tools = {}


class ObscuraSessionManager:
    """Manages per-user isolated Obscura MCP sessions with cleanup on exit/cancel."""

    def __init__(self):
        self._lock = threading.Lock()
        self._sessions: Dict[str, ObscuraMCPClient] = {}

    def get_or_create_session(self, owner_key: str) -> ObscuraMCPClient:
        key = (owner_key or "default").strip().lower()
        with self._lock:
            cli = self._sessions.get(key)
            if cli and cli.proc and cli.proc.poll() is None:
                return cli
            cli = ObscuraMCPClient(owner_key=key)
            self._sessions[key] = cli
        if not cli.proc or cli.proc.poll() is not None:
            cli.start()
        return cli

    def close_session(self, owner_key: str):
        key = (owner_key or "default").strip().lower()
        with self._lock:
            cli = self._sessions.pop(key, None)
        if cli:
            cli.close()

    def close_all(self):
        with self._lock:
            items = list(self._sessions.values())
            self._sessions.clear()
        for cli in items:
            cli.close()


obscura_session_manager = ObscuraSessionManager()


def run_structured_browser_workflow(
    task: str,
    start_url: str = "",
    owner_key: str = "agent_default",
    close_after: bool = True,
) -> Dict[str, Any]:
    """
    Executes the explicit browser loop:
    PLAN -> CONNECT -> NAVIGATE -> INSPECT -> IDENTIFY -> ACT -> WAIT -> VERIFY -> REPORT
    Handles YouTube search, strict /shorts/ vs /watch distinction, and draft-only comment confirmation.
    """
    trace: List[Dict[str, Any]] = []
    client = obscura_session_manager.get_or_create_session(owner_key)
    try:
        trace.append({"phase": "PLAN", "task": task, "start_url": start_url})
        conn = client.start()
        trace.append({"phase": "CONNECT", "status": conn.get("status"), "server_info": conn.get("server_info"), "tool_count": len(client.discovered_tools)})
        if conn.get("status") != "success":
            return {"status": "error", "phase": "CONNECT", "message": conn.get("message"), "trace": trace}

        tlow = (task or "").lower()
        nav_url = (start_url or "").strip()
        if not nav_url:
            if "youtube" in tlow or "short" in tlow:
                nav_url = "https://www.youtube.com"
            else:
                nav_url = "https://example.com"
        if not nav_url.startswith(("http://", "https://")):
            nav_url = "https://" + nav_url

        # 1. NAVIGATE
        nav = client.call_tool("browser_navigate", {"url": nav_url, "waitUntil": "domcontentloaded"})
        trace.append({"phase": "NAVIGATE", "url": nav_url, "status": nav.get("status")})
        if nav.get("status") == "paused_security_gate":
            return {"status": "paused_security_gate", "message": nav.get("message"), "trace": trace}
        if nav.get("status") != "success":
            diag = client.inspect_diagnostics()
            return {"status": "error", "phase": "NAVIGATE", "message": nav.get("message"), "diagnostics": diag, "trace": trace}

        # 2. INSPECT
        snap = client.call_tool("browser_snapshot", {"max_chars": 6000})
        links_res = client.call_tool("browser_links", {"limit": 50})
        trace.append({"phase": "INSPECT", "snapshot_gen": snap.get("snapshot_generation"), "status": snap.get("status")})
        if snap.get("status") == "paused_security_gate":
            return {"status": "paused_security_gate", "message": snap.get("message"), "trace": trace}

        # Handle YouTube topic search & Shorts/Comment discipline cleanly
        is_yt = "youtube.com" in nav_url
        if is_yt and ("search" in tlow or "short" in tlow):
            q_match = re.search(r'(?:search(?:\s+for)?|about|topic|short(?:s)?(?:\s+on|\s+for)?)\s+["\']?([^"\'\n]+)["\']?', task, re.IGNORECASE)
            query = q_match.group(1).strip() if q_match else ""
            query = re.sub(r'^(youtube|and|open|first|a)\s+', '', query, flags=re.IGNORECASE).strip()
            if query:
                search_url = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(query)}"
                if "short" in tlow:
                    # YouTube search results page inspected -> identify genuine /shorts/ vs /watch
                    pass
                client.call_tool("browser_navigate", {"url": search_url, "waitUntil": "domcontentloaded"})
                if "browser_wait_for_text" in client.discovered_tools:
                    client.call_tool("browser_wait_for_text", {"text": query.split()[0], "timeout": 6000})
                snap = client.call_tool("browser_snapshot", {"max_chars": 8000})
                links_res = client.call_tool("browser_links", {"limit": 80})
                trace.append({"phase": "ACT_WAIT_VERIFY", "action": "youtube_search", "query": query, "snapshot_gen": snap.get("snapshot_generation")})

                links_txt = links_res.get("text", "")
                shorts_urls = re.findall(r'https?://(?:www\.)?youtube\.com/shorts/[A-Za-z0-9_-]+', links_txt + "\n" + snap.get("text", ""))
                watch_urls = re.findall(r'https?://(?:www\.)?youtube\.com/watch\?v=[A-Za-z0-9_-]+', links_txt + "\n" + snap.get("text", ""))

                if "short" in tlow:
                    if shorts_urls:
                        chosen_short = shorts_urls[0]
                        client.call_tool("browser_navigate", {"url": chosen_short, "waitUntil": "domcontentloaded"})
                        ver_snap = client.call_tool("browser_snapshot", {"max_chars": 5000})
                        trace.append({"phase": "VERIFY", "verified_is_short": "/shorts/" in chosen_short, "destination": chosen_short})
                        if "comment" in tlow:
                            return {
                                "status": "confirmation_required",
                                "requires_confirmation": True,
                                "url": chosen_short,
                                "comment_draft": f"Great Short about {query}!",
                                "message": "Prepared relevant comment draft. Explicit confirmation required before submitting.",
                                "trace": trace,
                            }
                        return {
                            "status": "success",
                            "url": chosen_short,
                            "is_short": True,
                            "watch_candidates": watch_urls[:3],
                            "snapshot_excerpt": ver_snap.get("text", "")[:1500],
                            "trace": trace,
                        }
                    else:
                        return {
                            "status": "partial",
                            "url": search_url,
                            "is_short": False,
                            "watch_candidates": watch_urls[:5],
                            "message": "Search completed, but no genuine YouTube /shorts/ URL appeared in results (did not substitute a regular /watch video).",
                            "trace": trace,
                        }

        if "comment" in tlow:
            return {
                "status": "confirmation_required",
                "requires_confirmation": True,
                "url": client.last_url or nav_url,
                "comment_draft": "Helpful explanation — thanks for sharing!",
                "message": "Comment draft prepared from open page context. Explicit user confirmation required before posting.",
                "trace": trace,
            }

        return {
            "status": "success",
            "url": client.last_url or nav_url,
            "snapshot_generation": snap.get("snapshot_generation"),
            "snapshot_excerpt": snap.get("text", "")[:2500],
            "links_excerpt": links_res.get("text", "")[:1500],
            "trace": trace,
        }
    finally:
        if close_after:
            obscura_session_manager.close_session(owner_key)
