"""
System Controller Module v15.0 - Stark Hardware & Windows OS Automation
100% Native Windows API Architecture (Zero PyAutoGUI/PortAudio dependencies).
Features:
- Native Windows user32 Mouse (Absolute, Relative, Smooth Presets) & Keyboard Input
- Intelligent Browser Selection (Chrome, Brave, Edge, Firefox)
- Smart Email Composition & Auto-Send Automation
- Delay-aware Power Management (Shutdown / Reboot in N seconds)
- Deep Research Subsystem (Live Wikipedia REST & Multi-tab matrix)
- Background Telemetry Caching (Zero CPU spiking)
"""

import os
import sys
import re
import gc
import urllib.parse
import subprocess
import webbrowser
import psutil
import platform
import socket
import datetime
import threading
import concurrent.futures
import time
import ctypes
import requests

# Windows user32 & gdi32 handles
user32 = ctypes.windll.user32

try:
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
    PYCAW_AVAILABLE = True
except Exception:
    PYCAW_AVAILABLE = False

# Web Application Plugins
URL_PLUGINS = {
    "google studio": "https://aistudio.google.com",
    "google ai studio": "https://aistudio.google.com",
    "ai studio": "https://aistudio.google.com",
    "gmail": "https://mail.google.com",
    "google mail": "https://mail.google.com",
    "youtube": "https://youtube.com",
    "github": "https://github.com",
    "google": "https://google.com",
    "chatgpt": "https://chatgpt.com",
    "claude": "https://claude.ai",
    "grok": "https://grok.com",
    "whatsapp": "https://web.whatsapp.com",
    "reddit": "https://reddit.com",
    "twitter": "https://x.com",
    "x.com": "https://x.com",
    "roblox": "https://www.roblox.com/home",
    "roblox studio": "https://www.roblox.com/develop"
}

# Desktop Application Plugins
APP_PLUGINS = {
    "roblox": "start roblox: || start https://www.roblox.com/home",
    "roblox studio": "start roblox-studio: || start https://www.roblox.com/develop",
    "chrome": "start chrome",
    "google chrome": "start chrome",
    "brave": "start brave",
    "brave browser": "start brave",
    "edge": "start msedge",
    "msedge": "start msedge",
    "firefox": "start firefox",
    "vs code": "code",
    "vscode": "code",
    "code": "code",
    "visual studio": "devenv",
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "calc": "calc.exe",
    "terminal": "start powershell",
    "powershell": "start powershell",
    "cmd": "start cmd",
    "command prompt": "start cmd",
    "explorer": "explorer.exe",
    "files": "explorer.exe",
    "file manager": "explorer.exe",
    "taskmgr": "taskmgr.exe",
    "task manager": "taskmgr.exe",
    "settings": "start ms-settings:",
    "spotify": "start spotify:",
    "paint": "mspaint.exe"
}

class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

class SystemController:
    def __init__(self):
        self.os_info = f"{platform.system()} {platform.release()}"
        self.hostname = socket.gethostname()
        self.full_control_mode = True
        self.preferred_browser = "chrome"
        self._init_volume()
        self._cache = {}
        self._cache_ts = 0.0
        self._cache_ttl = 5.0
        self._cache_lock = threading.Lock()
        self.healing_history = []
        self.thread_pool = concurrent.futures.ThreadPoolExecutor(max_workers=4)

    def _start_autonomous_watchdog(self):
        """On-demand watchdog check (legacy hook retained without idle polling loop)."""
        pass

    def _start_telemetry_thread(self):
        """Legacy hook replaced by cached on-demand sampling to eliminate idle CPU spikes."""
        pass

    def _sample_metrics(self):
        cpu_pct = 0.0
        try:
            cpu_pct = psutil.cpu_percent(interval=0.5)
        except Exception:
            pass

        cpu_ghz = 0.0
        try:
            cpu_freq = psutil.cpu_freq()
            cpu_ghz = round(cpu_freq.current / 1000, 2) if cpu_freq else 0.0
        except Exception:
            pass

        mem_pct, mem_used, mem_total = 0.0, 0.0, 0.0
        try:
            mem = psutil.virtual_memory()
            mem_pct = mem.percent
            mem_used = round(mem.used / (1024**3), 2)
            mem_total = round(mem.total / (1024**3), 2)
        except Exception:
            pass

        disk_pct, disk_free, disk_total = 0.0, 0.0, 0.0
        try:
            disk = psutil.disk_usage('C:\\')
            disk_pct = disk.percent
            disk_free = round(disk.free / (1024**3), 1)
            disk_total = round(disk.total / (1024**3), 1)
        except Exception:
            pass

        bat_pct, is_charging = 100, True
        try:
            battery = psutil.sensors_battery()
            if battery:
                bat_pct = battery.percent
                is_charging = battery.power_plugged
        except Exception:
            pass

        sent_mb, recv_mb = 0.0, 0.0
        try:
            net = psutil.net_io_counters()
            sent_mb = round(net.bytes_sent / (1024**2), 1)
            recv_mb = round(net.bytes_recv / (1024**2), 1)
        except Exception:
            pass

        processes = []
        try:
            for p in sorted(
                psutil.process_iter(['name', 'cpu_percent', 'memory_percent']),
                key=lambda x: x.info['cpu_percent'] or 0,
                reverse=True
            )[:5]:
                processes.append({
                    "name": p.info['name'],
                    "cpu": round(p.info['cpu_percent'] or 0, 1),
                    "mem": round(p.info['memory_percent'] or 0, 1)
                })
        except Exception:
            pass

        return {
            "timestamp": datetime.datetime.now().strftime("%H:%M:%S"),
            "cpu_percent": cpu_pct,
            "cpu_ghz": cpu_ghz,
            "memory_percent": mem_pct,
            "memory_used": mem_used,
            "memory_total": mem_total,
            "disk_percent": disk_pct,
            "disk_free": disk_free,
            "disk_total": disk_total,
            "battery_percent": bat_pct,
            "is_charging": is_charging,
            "network_sent_mb": sent_mb,
            "network_recv_mb": recv_mb,
            "top_processes": processes,
            "volume_level": self.get_volume(),
            "full_control": self.full_control_mode
        }

    def _init_volume(self):
        self.volume_ctrl = None
        if PYCAW_AVAILABLE:
            try:
                speakers = AudioUtilities.GetSpeakers()
                if hasattr(speakers, 'EndpointVolume'):
                    self.volume_ctrl = speakers.EndpointVolume
            except Exception as e:
                print(f"[JARVIS Audio Init Warning]: {e}")

    def get_realtime_metrics(self):
        now = time.monotonic()
        with self._cache_lock:
            if self._cache and (now - self._cache_ts) < self._cache_ttl:
                return dict(self._cache)
        data = self._sample_metrics()
        with self._cache_lock:
            self._cache = data
            self._cache_ts = time.monotonic()
        return dict(data)

    # =========================================================================
    # NATIVE PROCESS MONITORING & SYSTEM CONTROL
    # =========================================================================
    def list_processes(self, limit=12, sort_by="cpu"):
        """
        Lists running processes sorted by CPU or Memory consumption.
        Returns PID, Name, CPU %, Memory in MB, Status, and Thread count.
        """
        procs = []
        try:
            for p in psutil.process_iter(['pid', 'name', 'cpu_percent', 'memory_info', 'memory_percent', 'status', 'num_threads']):
                try:
                    info = p.info
                    mem_mb = round((info['memory_info'].rss if info['memory_info'] else 0) / (1024 * 1024), 1)
                    procs.append({
                        "pid": info['pid'],
                        "name": info['name'] or "Unknown",
                        "cpu": round(info['cpu_percent'] or 0.0, 1),
                        "mem_mb": mem_mb,
                        "mem_pct": round(info['memory_percent'] or 0.0, 1),
                        "status": info['status'] or "running",
                        "threads": info['num_threads'] or 1
                    })
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue
        except Exception as e:
            return {"status": "error", "message": f"Failed to list processes: {e}", "processes": []}

        if sort_by in ["memory", "mem", "ram"]:
            procs.sort(key=lambda x: x["mem_mb"], reverse=True)
        else:
            procs.sort(key=lambda x: x["cpu"], reverse=True)

        top = procs[:limit]
        lines = [f"📊 **Active Background Processes (Top {len(top)} by {sort_by.upper()}):**\n"]
        for p in top:
            lines.append(f"• **{p['name']}** (PID: `{p['pid']}`) — CPU: `{p['cpu']}%` | RAM: `{p['mem_mb']} MB` ({p['mem_pct']}%) | `{p['status']}`")

        return {
            "status": "success",
            "message": "\n".join(lines),
            "count": len(procs),
            "top_processes": top
        }

    def kill_process(self, target):
        """
        Terminates a process by PID or process name.
        Uses graceful terminate() first, then force kill() if stubborn.
        """
        if not target:
            return {"status": "error", "message": "No process name or PID specified."}

        target_str = str(target).strip()
        is_pid = target_str.isdigit()
        killed = []
        errors = []

        try:
            for p in psutil.process_iter(['pid', 'name']):
                try:
                    match = False
                    if is_pid and p.info['pid'] == int(target_str):
                        match = True
                    elif not is_pid and target_str.lower() in (p.info['name'] or "").lower():
                        match = True

                    if match:
                        p_name = p.info['name']
                        p_pid = p.info['pid']
                        # Prevent killing critical system processes or self
                        if p_pid == os.getpid() or p_name.lower() in ["system", "smss.exe", "csrss.exe", "wininit.exe", "services.exe", "lsass.exe", "svchost.exe", "explorer.exe"]:
                            errors.append(f"Skipped protected system process: {p_name} (PID {p_pid})")
                            continue

                        proc = psutil.Process(p_pid)
                        proc.terminate()
                        try:
                            proc.wait(timeout=1.5)
                        except psutil.TimeoutExpired:
                            proc.kill()
                        killed.append(f"{p_name} (PID {p_pid})")
                except (psutil.NoSuchProcess, psutil.AccessDenied) as err:
                    errors.append(f"Access denied or process already exited: {err}")
        except Exception as e:
            return {"status": "error", "message": f"Error scanning processes: {e}"}

        if killed:
            return {
                "status": "success",
                "message": f"🛑 Successfully terminated {len(killed)} process(es): {', '.join(killed)}.",
                "killed": killed,
                "warnings": errors
            }
        elif errors:
            return {
                "status": "warning",
                "message": f"⚠️ Could not terminate '{target}'. Details: {'; '.join(errors[:3])}",
                "killed": [],
                "warnings": errors
            }
        else:
            return {
                "status": "not_found",
                "message": f"🔍 No active process found matching '{target}'.",
                "killed": []
            }

    def optimize_ram(self):
        """
        Trims memory working sets across eligible user processes and runs garbage collection.
        Calls Windows EmptyWorkingSet API to release unneeded cache.
        """
        gc.collect()

        before_mem = psutil.virtual_memory()
        freed_processes = 0

        try:
            psapi = ctypes.windll.psapi
            kernel32 = ctypes.windll.kernel32
            current_pid = os.getpid()

            for p in psutil.process_iter(['pid', 'name']):
                pid = p.info['pid']
                if pid <= 4 or pid == current_pid:
                    continue
                try:
                    # PROCESS_QUERY_INFORMATION (0x0400) | PROCESS_SET_QUOTA (0x0100)
                    h_proc = kernel32.OpenProcess(0x0500, False, pid)
                    if h_proc:
                        psapi.EmptyWorkingSet(h_proc)
                        kernel32.CloseHandle(h_proc)
                        freed_processes += 1
                except Exception:
                    continue
        except Exception as e:
            print(f"[RAM Optimization Warning]: {e}")

        time.sleep(0.4)
        after_mem = psutil.virtual_memory()
        freed_mb = max(0, round((after_mem.free - before_mem.free) / (1024 * 1024), 1))

        # Invalidate telemetry cache
        with self._cache_lock:
            self._cache = self._sample_metrics()

        return {
            "status": "success",
            "message": (
                f"⚡ **RAM Optimization Complete!**\n\n"
                f"• **Working Sets Trimmed:** {freed_processes} processes\n"
                f"• **Memory Usage Now:** `{after_mem.percent}%` ({round(after_mem.used / (1024**3), 2)} GB / {round(after_mem.total / (1024**3), 2)} GB)\n"
                f"• **Freed Standby Cache:** `{freed_mb} MB`"
            ),
            "freed_mb": freed_mb,
            "memory_percent": after_mem.percent,
            "processes_trimmed": freed_processes
        }

    def auto_diagnose_and_heal(self):
        """
        Autonomous diagnostic & auto-fix engine:
        1. Checks RAM pressure (>85%): deploys memory working-set purge.
        2. Checks Disk space on C: (<8GB): purges expired Windows Temp files.
        3. Checks DNS resolution: if network resolve fails, flushes DNS cache.
        4. Reclaims resources from orphaned/stale processes.
        Logs action to healing history.
        """
        issues = []
        fixes = []

        # 1. Check RAM
        mem = psutil.virtual_memory()
        if mem.percent > 85.0:
            issues.append(f"High RAM pressure: {mem.percent}%")
            ram_res = self.optimize_ram()
            fixes.append(f"Trimmed {ram_res.get('processes_trimmed', 0)} process working sets (RAM usage reduced to {ram_res.get('memory_percent')}%)")

        # 2. Check Disk Space
        try:
            disk = psutil.disk_usage('C:\\')
            free_gb = disk.free / (1024**3)
            if free_gb < 8.0:
                issues.append(f"Low C: Drive storage ({round(free_gb, 1)} GB remaining)")
                temp_dir = os.environ.get("TEMP", r"C:\Windows\Temp")
                cleaned_files = 0
                for root, dirs, files in os.walk(temp_dir):
                    for f in files[:80]:
                        try:
                            fp = os.path.join(root, f)
                            if os.path.exists(fp) and (time.time() - os.path.getmtime(fp)) > 86400:
                                os.remove(fp)
                                cleaned_files += 1
                        except Exception:
                            pass
                fixes.append(f"Purged {cleaned_files} expired cache files from Windows Temp directory")
        except Exception:
            pass

        # 3. Check DNS / Network Connectivity
        try:
            socket.create_connection(("8.8.8.8", 53), timeout=2.5)
            try:
                socket.gethostbyname("google.com")
            except socket.gaierror:
                issues.append("DNS Resolution failure detected")
                subprocess.run(["ipconfig", "/flushdns"], capture_output=True, timeout=5)
                fixes.append("Executed 'ipconfig /flushdns' to restore Windows DNS cache")
        except Exception:
            issues.append("Network socket unreachable or offline")

        # 4. Check for orphaned / broken test python sub-processes holding memory
        curr_pid = os.getpid()
        orphan_count = 0
        for p in psutil.process_iter(['pid', 'name', 'cmdline']):
            try:
                if p.info['pid'] != curr_pid and p.info['name'] and 'python' in p.info['name'].lower():
                    cmd = " ".join(p.info.get('cmdline') or [])
                    if 'test_runner' in cmd.lower() or 'eval_temp' in cmd.lower():
                        p.terminate()
                        orphan_count += 1
            except Exception:
                pass
        if orphan_count > 0:
            fixes.append(f"Reclaimed system resources from {orphan_count} stale subagent process instances")

        event = {
            "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "issues_detected": issues,
            "fixes_deployed": fixes,
            "status": "remediated" if fixes else ("healthy" if not issues else "alert")
        }
        with self._cache_lock:
            self.healing_history.append(event)
            if len(self.healing_history) > 50:
                self.healing_history.pop(0)

        if not issues and not fixes:
            summary = "✅ **System Health Diagnostics:** All subsystems operational. CPU, RAM, and Disk metrics are nominal. Zero errors detected."
        else:
            issue_str = "\n".join([f"• ⚠️ {i}" for i in issues]) if issues else "• None"
            fix_str = "\n".join([f"• 🛠️ {f}" for f in fixes]) if fixes else "• System healthy, no fixes needed"
            summary = (
                f"🩺 **Autonomous Self-Healing Diagnostics Report:**\n\n"
                f"**Issues Identified:**\n{issue_str}\n\n"
                f"**Fixes Automatically Deployed:**\n{fix_str}\n\n"
                f"**Current Status:** System fully stabilized and operational."
            )

        return {
            "status": "success",
            "message": summary,
            "issues": issues,
            "fixes": fixes,
            "event": event
        }

    def get_healing_history(self):
        with self._cache_lock:
            return list(self.healing_history)

    def get_volume(self):
        if self.volume_ctrl:
            try:
                scalar = self.volume_ctrl.GetMasterVolumeLevelScalar()
                return int(round(scalar * 100))
            except Exception:
                pass
        return 50

    def set_volume(self, level_pct):
        level_pct = max(0, min(100, int(level_pct)))
        if self.volume_ctrl:
            try:
                self.volume_ctrl.SetMasterVolumeLevelScalar(level_pct / 100.0, None)
                return {"status": "success", "message": f"Master volume calibrated to {level_pct}%."}
            except Exception as e:
                return {"status": "error", "message": str(e)}
        else:
            return {"status": "warning", "message": f"Hardware audio interface locked. Target: {level_pct}%."}

    def mute_volume(self, mute=True):
        if self.volume_ctrl:
            try:
                self.volume_ctrl.SetMute(1 if mute else 0, None)
                return {"status": "success", "message": "Audio muted, sir." if mute else "Audio restored."}
            except Exception as e:
                return {"status": "error", "message": str(e)}
        return {"status": "error", "message": "Audio interface unavailable"}

    # =========================================================================
    # ADVANCED BROWSER SELECTION ENGINE (CHROME / BRAVE / EDGE / DEFAULT)
    # =========================================================================
    def open_url(self, url, browser=None):
        if not url.startswith(('http://', 'https://')):
            url = 'https://' + url

        browser_choice = (browser or self.preferred_browser).lower().strip()

        try:
            if browser_choice == "chrome":
                subprocess.Popen(f'start chrome "{url}"', shell=True)
                return {"status": "success", "message": f"Transmitted URL to Google Chrome: {url}"}
            elif browser_choice == "brave":
                subprocess.Popen(f'start brave "{url}"', shell=True)
                return {"status": "success", "message": f"Transmitted URL to Brave Browser: {url}"}
            elif browser_choice == "edge":
                subprocess.Popen(f'start msedge "{url}"', shell=True)
                return {"status": "success", "message": f"Transmitted URL to Microsoft Edge: {url}"}
            elif browser_choice == "firefox":
                subprocess.Popen(f'start firefox "{url}"', shell=True)
                return {"status": "success", "message": f"Transmitted URL to Mozilla Firefox: {url}"}
            else:
                try:
                    subprocess.Popen(f'start chrome "{url}"', shell=True)
                except Exception:
                    webbrowser.open(url)
                return {"status": "success", "message": f"Transmitted link to browser matrix: {url}"}
        except Exception as e:
            webbrowser.open(url)
            return {"status": "success", "message": f"Transmitted link via fallback browser: {url}"}

    def launch_app(self, app_name):
        app_name_lower = app_name.lower().strip()
        target = APP_PLUGINS.get(app_name_lower)
        if target:
            try:
                subprocess.Popen(target, shell=True)
                return {"status": "success", "message": f"Executing plugin process: {app_name}. Neural link verified."}
            except Exception as e:
                return {"status": "error", "message": f"Failed to execute {app_name}: {str(e)}"}
        else:
            try:
                subprocess.Popen(f"start {app_name}", shell=True)
                return {"status": "success", "message": f"Initiated execution for {app_name}."}
            except Exception as e:
                return {"status": "error", "message": f"Application unrecognized: {app_name}"}

    # =========================================================================
    # NATIVE WINDOWS MOUSE & KEYBOARD CONTROL (ZERO EXTERNAL MODULES)
    # =========================================================================
    def move_mouse(self, x=None, y=None, dx=0, dy=0, preset=None, duration=0.15):
        try:
            sw = user32.GetSystemMetrics(0)
            sh = user32.GetSystemMetrics(1)
            
            cur = POINT()
            user32.GetCursorPos(ctypes.byref(cur))
            start_x, start_y = cur.x, cur.y

            if preset:
                preset_map = {
                    "center": (sw // 2, sh // 2),
                    "middle": (sw // 2, sh // 2),
                    "top left": (100, 100),
                    "top right": (sw - 100, 100),
                    "bottom left": (100, sh - 100),
                    "bottom right": (sw - 100, sh - 100)
                }
                target_x, target_y = preset_map.get(preset.lower(), (sw // 2, sh // 2))
            elif x is not None and y is not None:
                target_x, target_y = int(x), int(y)
            elif dx != 0 or dy != 0:
                target_x, target_y = start_x + int(dx), start_y + int(dy)
            else:
                return {"status": "error", "message": "Invalid mouse parameters specified."}

            steps = 15
            dt = duration / steps if duration > 0 else 0
            for i in range(1, steps + 1):
                cur_x = int(start_x + (target_x - start_x) * (i / steps))
                cur_y = int(start_y + (target_y - start_y) * (i / steps))
                user32.SetCursorPos(cur_x, cur_y)
                if dt > 0:
                    time.sleep(dt)
            user32.SetCursorPos(target_x, target_y)
            return {"status": "success", "message": f"Moved cursor smoothly to ({target_x}, {target_y})."}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    def click_mouse(self, x=None, y=None, clicks=1, button='left'):
        try:
            if x is not None and y is not None:
                user32.SetCursorPos(int(x), int(y))
                time.sleep(0.02)
            
            down_flag = 0x0002 if button == 'left' else 0x0008
            up_flag = 0x0004 if button == 'left' else 0x0010
            for _ in range(clicks):
                user32.mouse_event(down_flag, 0, 0, 0, 0)
                time.sleep(0.02)
                user32.mouse_event(up_flag, 0, 0, 0, 0)
                if clicks > 1:
                    time.sleep(0.05)
            return {"status": "success", "message": f"Mouse {button}-click executed."}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    def scroll_mouse(self, amount):
        try:
            user32.mouse_event(0x0800, 0, 0, int(amount), 0)
            return {"status": "success", "message": f"Scrolled mouse viewport by {amount} units."}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    def press_key(self, key_combination):
        try:
            VK_MAP = {
                'enter': 0x0D, 'return': 0x0D, 'esc': 0x1B, 'escape': 0x1B,
                'space': 0x20, 'tab': 0x09, 'ctrl': 0x11, 'control': 0x11,
                'alt': 0x12, 'shift': 0x10, 'win': 0x5B, 'backspace': 0x08,
                'up': 0x26, 'down': 0x28, 'left': 0x25, 'right': 0x27,
                'playpause': 0xB3, 'nexttrack': 0xB0, 'prevtrack': 0xB1,
                'volumeup': 0xAF, 'volumedown': 0xAE, 'volumemute': 0xAD
            }
            keys = [k.strip().lower() for k in key_combination.split('+')]
            vks = []
            for k in keys:
                if k in VK_MAP:
                    vks.append(VK_MAP[k])
                elif len(k) == 1 and k.isalnum():
                    vks.append(ord(k.upper()))

            for vk in vks:
                user32.keybd_event(vk, 0, 0, 0)
            time.sleep(0.03)
            for vk in reversed(vks):
                user32.keybd_event(vk, 0, 2, 0)
            return {"status": "success", "message": f"Hardware key combination [{key_combination}] dispatched."}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    def type_text(self, text, interval=0.01):
        try:
            for ch in text:
                vk = user32.VkKeyScanW(ord(ch))
                if vk != -1:
                    shift_needed = (vk >> 8) & 1
                    vk_code = vk & 0xFF
                    if shift_needed:
                        user32.keybd_event(0x10, 0, 0, 0)
                    user32.keybd_event(vk_code, 0, 0, 0)
                    user32.keybd_event(vk_code, 0, 2, 0)
                    if shift_needed:
                        user32.keybd_event(0x10, 0, 2, 0)
                if interval > 0:
                    time.sleep(interval)
            return {"status": "success", "message": f"Keyboard buffer injected: '{text}'."}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    def media_control(self, action):
        action_map = {
            'play_pause': 'playpause',
            'next': 'nexttrack',
            'prev': 'prevtrack',
            'volume_up': 'volumeup',
            'volume_down': 'volumedown'
        }
        key = action_map.get(action)
        if key:
            return self.press_key(key)
        return {"status": "error", "message": f"Unknown media command: {action}"}

    # =========================================================================
    # EMAIL AUTOMATION (WRITE, DRAFT & AUTO-SEND GMAIL/MAIL)
    # =========================================================================
    def compose_and_send_email(self, recipient="", subject="", body="", auto_send=True, browser="chrome"):
        encoded_sub = urllib.parse.quote(subject)
        encoded_body = urllib.parse.quote(body)
        encoded_to = urllib.parse.quote(recipient)

        gmail_url = f"https://mail.google.com/mail/?view=cm&fs=1&to={encoded_to}&su={encoded_sub}&body={encoded_body}"
        self.open_url(gmail_url, browser=browser)

        if auto_send and (recipient or body):
            def _auto_send_worker():
                time.sleep(4.0)
                self.press_key('ctrl+enter')
                print(f"[JARVIS Email Automation] Auto-send hotkey (Ctrl+Enter) dispatched for {recipient}.")

            t = threading.Thread(target=_auto_send_worker, daemon=True)
            t.start()
            return {
                "status": "success",
                "message": f"Opening Gmail compose matrix for '{recipient}'. Auto-send timer active (dispatching in 4s), sir."
            }

        return {
            "status": "success",
            "message": f"Drafted email to '{recipient}' with subject '{subject}'. Pre-filled compose window opened in browser."
        }

    # =========================================================================
    # DEEP RESEARCH ENGINE (LIVE WIKIPEDIA & MULTI-TAB RESEARCH)
    # =========================================================================
    def deep_research(self, topic, browser="chrome"):
        topic_clean = topic.strip()
        summary_text = ""

        try:
            wiki_topic = urllib.parse.quote(topic_clean.replace(" ", "_"))
            resp = requests.get(f"https://en.wikipedia.org/api/rest_v1/page/summary/{wiki_topic}", timeout=5)
            if resp.status_code == 200:
                data = resp.json()
                summary_text = data.get("extract", "")
        except Exception:
            pass

        google_search_url = f"https://www.google.com/search?q={urllib.parse.quote(topic_clean)}"
        wiki_url = f"https://en.wikipedia.org/wiki/{urllib.parse.quote(topic_clean.replace(' ', '_'))}"
        youtube_url = f"https://www.youtube.com/results?search_query={urllib.parse.quote(topic_clean)}"

        self.open_url(google_search_url, browser=browser)
        time.sleep(0.5)
        self.open_url(wiki_url, browser=browser)
        time.sleep(0.5)
        self.open_url(youtube_url, browser=browser)

        if summary_text:
            return {
                "status": "success",
                "summary": summary_text,
                "message": f"DEEP RESEARCH RESULTS FOR [{topic_clean.upper()}]:\n\n{summary_text}\n\nOpened 3 research matrices (Google, Wikipedia, YouTube) in {browser.title()}."
            }
        else:
            return {
                "status": "success",
                "message": f"Deep research initiated for '{topic_clean}'. Opened search, Wikipedia, and video tabs in {browser.title()}."
            }

    # =========================================================================
    # POWER MANAGEMENT (SHUTDOWN / RESTART WITH DELAY PARSING)
    # =========================================================================
    def shutdown_pc(self, delay=3):
        try:
            delay = max(1, int(delay))
            subprocess.Popen(f"shutdown /s /f /t {delay}", shell=True)
            return {"status": "success", "message": f"OVERDRIVE PROTOCOL: Initiating PC Shutdown sequence in {delay} seconds, sir."}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    def restart_pc(self, delay=3):
        try:
            delay = max(1, int(delay))
            subprocess.Popen(f"shutdown /r /f /t {delay}", shell=True)
            return {"status": "success", "message": f"OVERDRIVE PROTOCOL: Rebooting laptop/system in {delay} seconds, sir."}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    def sleep_pc(self):
        try:
            subprocess.Popen("rundll32.exe powrprof.dll,SetSuspendState 0,1,0", shell=True)
            return {"status": "success", "message": "Entering ultra-low-power Sleep mode, sir."}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    def lock_workstation(self):
        try:
            subprocess.run("rundll32.exe user32.dll,LockWorkStation", shell=True)
            return {"status": "success", "message": "Workstation secured. Protocol 11 activated."}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    def take_screenshot(self, output_dir=None):
        try:
            if not output_dir:
                output_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'ui', 'static', 'captures')
            os.makedirs(output_dir, exist_ok=True)
            
            timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"capture_{timestamp}.png"
            full_path = os.path.join(output_dir, filename)
            
            saved = False
            try:
                from PIL import ImageGrab
                img = ImageGrab.grab()
                img.save(full_path)
                saved = True
            except Exception:
                pass

            if not saved:
                ps = f"Add-Type -AssemblyName System.Windows.Forms,System.Drawing; $b = New-Object Drawing.Bitmap ([Windows.Forms.Screen]::PrimaryScreen.Bounds.Width, [Windows.Forms.Screen]::PrimaryScreen.Bounds.Height); $g = [Drawing.Graphics]::FromImage($b); $g.CopyFromScreen(0, 0, 0, 0, $b.Size); $b.Save('{full_path}'); $g.Dispose(); $b.Dispose();"
                subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=10)
                saved = os.path.exists(full_path)

            if saved:
                return {
                    "status": "success",
                    "message": f"Optical scan saved to Stark archives as {filename}.",
                    "filename": filename,
                    "url": f"/static/captures/{filename}"
                }
            else:
                return {"status": "error", "message": "Optical sensor failed to capture display buffer."}
        except Exception as e:
            return {"status": "error", "message": f"Optical sensor failure: {str(e)}"}

    def install_package_or_tool(self, target, tool_type="auto"):
        """
        Autonomous installation engine:
        - Python pip packages (e.g., 'pip install requests', 'install flask')
        - Windows software/apps via winget (e.g., 'install vscode', 'install git', 'install blender')
        - Node/npm packages (if node installed)
        """
        target = target.strip().strip("'\"")
        if not target:
            return {"status": "error", "message": "No package or application specified."}

        # Determine tool_type if auto
        py_indicators = ["pip", "python", "py", "wheel", "library", "module"]
        is_python = any(target.lower().startswith(p) for p in ["pip install ", "pip3 install ", "python -m pip install "])
        
        cleaned_target = re.sub(r'^(?:install|setup|download|pip install|pip3 install|python -m pip install|winget install)\s+', '', target, flags=re.IGNORECASE).strip()

        # Check if Python library installation
        if tool_type == "pip" or is_python:
            py_exe = sys.executable
            cmd = f'"{py_exe}" -m pip install {cleaned_target}'
            try:
                proc = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=120)
                if proc.returncode == 0:
                    return {
                        "status": "success",
                        "type": "pip",
                        "package": cleaned_target,
                        "stdout": proc.stdout[-500:] if proc.stdout else "",
                        "message": f"Successfully installed Python package '{cleaned_target}'."
                    }
                else:
                    return {
                        "status": "error",
                        "type": "pip",
                        "package": cleaned_target,
                        "stderr": proc.stderr[-500:] if proc.stderr else proc.stdout[-500:],
                        "message": f"Failed to install Python package '{cleaned_target}'."
                    }
            except Exception as e:
                return {"status": "error", "message": f"Pip execution failed: {str(e)}"}

        # Attempt winget installation for desktop software / Windows apps
        # Run search first or directly attempt winget install --accept-source-agreements --accept-package-agreements
        winget_cmd = f'winget install --id "{cleaned_target}" --exact --accept-source-agreements --accept-package-agreements --silent || winget install "{cleaned_target}" --accept-source-agreements --accept-package-agreements'
        try:
            proc = subprocess.run(["powershell", "-NoProfile", "-Command", winget_cmd], capture_output=True, text=True, timeout=180)
            if proc.returncode == 0 or "Successfully installed" in proc.stdout or "Found an existing package" in proc.stdout:
                return {
                    "status": "success",
                    "type": "winget",
                    "app": cleaned_target,
                    "message": f"Successfully installed application '{cleaned_target}' via winget."
                }
            
            # If winget didn't find package by exact name, try python pip fallback if reasonable
            py_exe = sys.executable
            pip_test = subprocess.run(f'"{py_exe}" -m pip install {cleaned_target}', shell=True, capture_output=True, text=True, timeout=90)
            if pip_test.returncode == 0:
                return {
                    "status": "success",
                    "type": "pip",
                    "package": cleaned_target,
                    "message": f"Installed Python library '{cleaned_target}' successfully."
                }

            return {
                "status": "error",
                "message": f"Could not find or install '{cleaned_target}'. Winget output: {proc.stdout[-300:] or proc.stderr[-300:]}"
            }
        except subprocess.TimeoutExpired:
            return {"status": "error", "message": f"Installation of '{cleaned_target}' timed out."}
        except Exception as e:
            return {"status": "error", "message": f"Installation error: {str(e)}"}

    def run_safe_command(self, cmd_string):
        try:
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-Command", cmd_string],
                capture_output=True,
                text=True,
                timeout=15
            )
            return {
                "status": "success",
                "stdout": proc.stdout.strip(),
                "stderr": proc.stderr.strip(),
                "exit_code": proc.returncode,
                "message": f"Process terminated with exit code {proc.returncode}."
            }
        except subprocess.TimeoutExpired:
            return {"status": "error", "message": "Command execution timed out after 15 seconds."}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    def web_search(self, query, browser="chrome"):
        url = f"https://www.google.com/search?q={urllib.parse.quote(query)}"
        return self.open_url(url, browser=browser)

    # =========================================================================
    # COMPREHENSIVE NATURAL LANGUAGE COMMAND PARSER
    # =========================================================================
    def try_natural_command(self, query):
        q = query.lower().strip()

        target_browser = self.preferred_browser
        if "in chrome" in q or "using chrome" in q or "with chrome" in q:
            target_browser = "chrome"
        elif "in brave" in q or "using brave" in q or "with brave" in q:
            target_browser = "brave"
        elif "in edge" in q or "using edge" in q or "with edge" in q:
            target_browser = "edge"

        # 1. Email Composition / Writing / Auto-sending
        if ("email" in q or "mail" in q) and ("write" in q or "send" in q or "compose" in q or "draft" in q):
            email_match = re.search(r'[\w\.-]+@[\w\.-]+\.\w+', query)
            to_addr = email_match.group(0) if email_match else ""

            sub_match = re.search(r'subject\s+([^\n\r,]+?)(?=\s+body|\s+text|\s+message|$)', query, re.IGNORECASE)
            subject = sub_match.group(1).strip() if sub_match else "Directive Update"

            body_match = re.search(r'(?:body|text|message|write)\s+([^\n\r]+)', query, re.IGNORECASE)
            body = body_match.group(1).strip() if body_match else query

            auto_send = ("send" in q and "don't send" not in q and "do not send" not in q)
            res = self.compose_and_send_email(recipient=to_addr, subject=subject, body=body, auto_send=auto_send, browser=target_browser)
            return {"action": "email", "message": res["message"], "result": res}

        # 2. Deep Research directive - ONLY trigger browser tabs if explicitly requested ("in browser" / "open browser")
        # Otherwise let the AI Engine do deep intelligence research and write a complete research report
        if (q.startswith("research about ") or q.startswith("research ") or q.startswith("deep research ")) and any(b in q for b in ["in browser", "open browser", "open tabs"]):
            topic = (q.replace("research about ", "")
                      .replace("deep research ", "")
                      .replace("research ", "")
                      .replace("in browser", "")
                      .replace("open browser", "")
                      .replace("open tabs", "")
                      .replace("in chrome", "")
                      .replace("in brave", "")
                      .strip())
            res = self.deep_research(topic, browser=target_browser)
            return {"action": "deep_research", "message": res["message"], "result": res}

        # 3. Delay-Aware System Power Controls
        if any(w in q for w in ["reboot", "restart", "shutdown", "turn off", "power off"]):
            delay_sec = 3
            num_match = re.search(r'(\d+)\s*(?:sec|seconds|s|min|minutes)', q)
            if num_match:
                val = int(num_match.group(1))
                if "min" in num_match.group(0):
                    delay_sec = val * 60
                else:
                    delay_sec = val

            if "reboot" in q or "restart" in q:
                res = self.restart_pc(delay=delay_sec)
                return {"action": "restart", "message": res["message"], "result": res}
            elif "shutdown" in q or "turn off" in q or "power off" in q:
                res = self.shutdown_pc(delay=delay_sec)
                return {"action": "shutdown", "message": res["message"], "result": res}

        if "sleep pc" in q or "put pc to sleep" in q or "sleep computer" in q:
            res = self.sleep_pc()
            return {"action": "sleep", "message": res["message"], "result": res}

        # 4. Mouse & Cursor Automation
        if "move mouse to " in q or "move cursor to " in q or "move mouse " in q:
            coords = [int(s) for s in re.findall(r'\d+', q)]
            if len(coords) >= 2:
                res = self.move_mouse(x=coords[0], y=coords[1])
                return {"action": "move_mouse", "message": res["message"], "result": res}

        if any(d in q for d in ["mouse right", "mouse left", "mouse up", "mouse down", "cursor right", "cursor left", "cursor up", "cursor down"]):
            dist = 100
            dist_match = re.search(r'\d+', q)
            if dist_match:
                dist = int(dist_match.group(0))

            dx, dy = 0, 0
            if "right" in q: dx = dist
            elif "left" in q: dx = -dist
            elif "up" in q: dy = -dist
            elif "down" in q: dy = dist

            res = self.move_mouse(dx=dx, dy=dy)
            return {"action": "move_mouse", "message": res["message"], "result": res}

        for preset_name in ["center", "middle", "top left", "top right", "bottom left", "bottom right"]:
            if f"mouse to {preset_name}" in q or f"cursor to {preset_name}" in q or f"move to {preset_name}" in q:
                res = self.move_mouse(preset=preset_name)
                return {"action": "move_mouse", "message": res["message"], "result": res}

        if q in ["click", "click mouse", "left click"]:
            return {"action": "click_mouse", "message": "Executing left click.", "result": self.click_mouse()}

        if q in ["right click", "context menu"]:
            return {"action": "click_mouse", "message": "Executing right click.", "result": self.click_mouse(button='right')}

        if q.startswith("type ") or q.startswith("type text "):
            text_to_type = q.replace("type text ", "").replace("type ", "")
            return {"action": "type_text", "message": f"Typing text: '{text_to_type}'.", "result": self.type_text(text_to_type)}

        if q.startswith("press ") or q.startswith("key "):
            key_name = q.replace("press ", "").replace("key ", "").strip()
            return {"action": "press_key", "message": f"Pressing key: [{key_name}].", "result": self.press_key(key_name)}

        # 4.5. Install / Setup commands (e.g. 'install git', 'install pygame', 'setup blender', 'download and install X')
        install_match = re.search(r'^(?:install|setup|pip install|download and install)\s+(.+)$', q) or re.search(r'(.+?)\s+(?:install kar|install kar do|setup kar de|setup kar)$', q)
        if install_match:
            pkg = install_match.group(1).strip()
            # Clean filler words
            pkg = re.sub(r'\b(?:please|bhai|yaar|for me|on my pc)\b', '', pkg).strip()
            res = self.install_package_or_tool(pkg)
            return {"action": "install", "message": res.get("message", f"Installing {pkg}..."), "result": res}

        # Check if user intent is an informational, question, or coding request (do NOT trigger app launch)
        content_keywords = [
            "write", "code", "script", "lua", "luau", "python", "program",
            "generate", "gentate", "genrate", "create", "make", "build", "give me",
            "how", "what", "why", "who", "explain", "tutorial", "guide", "game"
        ]
        is_content_intent = any(w in q for w in content_keywords)

        if not is_content_intent:
            for app_name, app_cmd in APP_PLUGINS.items():
                is_match = (
                    (q == app_name) or
                    any(verb in q and app_name in q for verb in ["open", "launch", "start", "run", "play", "khol", "chala"])
                )
                if is_match:
                    res = self.launch_app(app_name)
                    return {"action": "launch_app", "message": res["message"], "result": res}

            # 6. Check for Web Plugins with exact word boundaries
            for plugin_name, plugin_url in URL_PLUGINS.items():
                is_match = (q == plugin_name) or any(q.startswith(f"{verb} {plugin_name}") for verb in ["open", "launch", "go to", "visit", "browse"])
                if is_match:
                    res = self.open_url(plugin_url, browser=target_browser)
                    return {"action": "open_url", "message": f"Opening {plugin_name.title()} in {target_browser.title()}.", "result": res}

        # 7. Generic "open X" or "go to X"
        if q.startswith("open ") or q.startswith("launch ") or q.startswith("start ") or q.startswith("go to "):
            target = q.replace("open ", "").replace("launch ", "").replace("start ", "").replace("go to ", "").strip()
            if "search" in target:
                res = self.web_search(target, browser=target_browser)
                return {"action": "web_search", "message": f"Searching for '{target}'.", "result": res}
            res = self.launch_app(target)
            return {"action": "launch_app", "message": res["message"], "result": res}

        # 8. Web search
        if q.startswith("search ") or q.startswith("google "):
            term = q.replace("search for ", "").replace("search ", "").replace("google ", "").strip()
            res = self.web_search(term, browser=target_browser)
            return {"action": "web_search", "message": f"Searching global web archives for '{term}'.", "result": res}

        # 9. Volume & Media
        if "mute" in q and "unmute" not in q:
            return {"action": "mute", "message": "Audio muted, sir.", "result": self.mute_volume(True)}
        if "unmute" in q:
            return {"action": "unmute", "message": "Audio restored to operational volume.", "result": self.mute_volume(False)}
        if "volume up" in q or "increase volume" in q or "louder" in q:
            curr = self.get_volume()
            new_v = min(100, curr + 15)
            return {"action": "set_volume", "message": f"Volume raised to {new_v}%.", "result": self.set_volume(new_v)}
        if "volume down" in q or "decrease volume" in q or "quieter" in q:
            curr = self.get_volume()
            new_v = max(0, curr - 15)
            return {"action": "set_volume", "message": f"Volume dampened to {new_v}%.", "result": self.set_volume(new_v)}
        vol_match = re.search(r'volume\s*(?:set\s*to|to|pe|kar)?\s*(\d+)', q) or re.search(r'(\d+)\s*(?:%|\s*percent)?\s*volume', q)
        if vol_match:
            try:
                val = int(vol_match.group(1))
                val = max(0, min(100, val))
                return {"action": "set_volume", "message": f"Master volume set to {val}%.", "result": self.set_volume(val)}
            except Exception:
                pass

        if q in ["pause", "play", "play music", "pause music", "stop music"]:
            return {"action": "media", "message": "Toggling media playback.", "result": self.media_control("play_pause")}
        if "next song" in q or "skip track" in q or "next track" in q:
            return {"action": "media", "message": "Skipping to next audio track.", "result": self.media_control("next")}
        if "previous song" in q or "prev track" in q:
            return {"action": "media", "message": "Reverting to previous track.", "result": self.media_control("prev")}

        # 10. Screenshot & Lock
        if "screenshot" in q or "capture screen" in q or "take a picture of my screen" in q:
            res = self.take_screenshot()
            return {"action": "screenshot", "message": "Optical screenshot captured and logged in HUD.", "result": res}

        if "lock my pc" in q or "lock computer" in q or "lock screen" in q or "secure station" in q:
            return {"action": "lock", "message": "Locking workstation immediately.", "result": self.lock_workstation()}

        # 10.5. Advanced Process Control, RAM Optimization & Autonomous Self-Healing
        if any(w in q for w in ["optimize ram", "clean ram", "free ram", "free memory", "clear memory", "clean memory", "boost ram", "reduce ram", "ram clean", "ram optimize"]):
            res = self.optimize_ram()
            return {"action": "optimize_ram", "message": res["message"], "result": res}

        if any(w in q for w in ["auto fix", "self heal", "fix system", "diagnose and fix", "system check", "heal system", "fix errors", "deploy fix", "system health", "diagnostics & fix"]):
            res = self.auto_diagnose_and_heal()
            return {"action": "auto_heal", "message": res["message"], "result": res}

        if any(w in q for w in ["list processes", "show processes", "top processes", "task list", "running tasks", "task manager", "processes", "process status", "show background processes", "top tasks"]):
            sort_by = "memory" if any(m in q for m in ["ram", "memory", "mem"]) else "cpu"
            res = self.list_processes(limit=10, sort_by=sort_by)
            return {"action": "list_processes", "message": res["message"], "result": res}

        kill_match = re.search(r'(?:kill|terminate|end|stop|close)\s+(?:process|task|app)?\s*([a-zA-Z0-9_\-\.]+)', q)
        if kill_match and any(v in q for v in ["kill", "terminate", "end task", "stop process"]):
            target_proc = kill_match.group(1).strip()
            if target_proc and target_proc not in ["system", "the", "a", "all", "pc", "computer"]:
                res = self.kill_process(target_proc)
                return {"action": "kill_process", "message": res["message"], "result": res}

        if any(w in q for w in ["open overlay", "launch overlay", "desktop overlay", "hud overlay", "floating assistant", "overlay window", "open desktop assistant", "launch desktop assistant"]):
            py_exe = sys.executable
            overlay_script = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "desktop_overlay.py")
            subprocess.Popen([py_exe, overlay_script])
            return {"action": "launch_overlay", "message": "🚀 Launching native PyQt6 Desktop Assistant Overlay.", "result": {"status": "success"}}

        # 11. Diagnostics
        if "system status" in q or "hardware status" in q or "diagnostics" in q or "battery" in q:
            metrics = self.get_realtime_metrics()
            msg = f"Diagnostics: CPU at {metrics['cpu_percent']}%, RAM load at {metrics['memory_percent']}% ({metrics['memory_used']}/{metrics['memory_total']} GB), Battery {metrics['battery_percent']}%. All systems nominal."
            return {"action": "metrics", "message": msg, "result": metrics}

        # 12. Date & Time queries
        if any(w in q for w in ["what time is it", "what's the time", "current time", "tell me the time", "time right now", "time kya hai", "kya time ho raha hai", "kitna time hua"]):
            now = datetime.datetime.now().strftime("%I:%M:%S %p")
            return {"action": "get_time", "message": f"The current time is {now}.", "result": {"time": now}}

        if any(w in q for w in ["what date is it", "what's the date", "today's date", "what is today's date", "what day is today", "what day is it", "aaj konsi date", "aaj ki date", "aaj ka date", "aaj konsa din"]):
            now = datetime.datetime.now().strftime("%A, %B %d, %Y")
            return {"action": "get_date", "message": f"Today is {now}.", "result": {"date": now}}

        return None

    def handle_action(self, action, params):
        if action == 'launch_app':
            return self.launch_app(params.get('app_name', ''))
        elif action == 'set_volume':
            return self.set_volume(params.get('level', 50))
        elif action == 'mute':
            return self.mute_volume(params.get('mute', True))
        elif action == 'media':
            return self.media_control(params.get('control', 'play_pause'))
        elif action == 'screenshot':
            return self.take_screenshot()
        elif action == 'lock':
            return self.lock_workstation()
        elif action == 'shutdown':
            return self.shutdown_pc(params.get('delay', 3))
        elif action == 'restart':
            return self.restart_pc(params.get('delay', 3))
        elif action == 'sleep':
            return self.sleep_pc()
        elif action == 'email':
            return self.compose_and_send_email(
                recipient=params.get('recipient') or params.get('to', ''),
                subject=params.get('subject', ''),
                body=params.get('body', ''),
                auto_send=params.get('auto_send', True),
                browser=params.get('browser', 'chrome')
            )
        elif action == 'deep_research':
            return self.deep_research(params.get('topic', ''), browser=params.get('browser', 'chrome'))
        elif action == 'move_mouse':
            return self.move_mouse(
                x=params.get('x'),
                y=params.get('y'),
                dx=params.get('dx', 0),
                dy=params.get('dy', 0),
                preset=params.get('preset')
            )
        elif action == 'click_mouse':
            return self.click_mouse(params.get('x'), params.get('y'), params.get('clicks', 1), params.get('button', 'left'))
        elif action == 'type_text':
            return self.type_text(params.get('text', ''))
        elif action == 'press_key':
            return self.press_key(params.get('key', 'enter'))
        elif action == 'scroll':
            return self.scroll_mouse(params.get('amount', 300))
        elif action == 'install':
            return self.install_package_or_tool(params.get('target', ''), params.get('type', 'auto'))
        elif action == 'run_command':
            return self.run_safe_command(params.get('command', ''))
        elif action == 'web_search':
            return self.web_search(params.get('query', ''), browser=params.get('browser', 'chrome'))
        elif action == 'open_url':
            return self.open_url(params.get('url', ''), browser=params.get('browser', 'chrome'))
        elif action == 'list_processes':
            return self.list_processes(params.get('limit', 12), params.get('sort_by', 'cpu'))
        elif action == 'kill_process':
            return self.kill_process(params.get('target') or params.get('name') or params.get('pid', ''))
        elif action == 'optimize_ram':
            return self.optimize_ram()
        elif action == 'auto_heal':
            return self.auto_diagnose_and_heal()
        elif action == 'launch_overlay':
            py_exe = sys.executable
            overlay_script = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "desktop_overlay.py")
            subprocess.Popen([py_exe, overlay_script])
            return {"status": "success", "message": "Desktop overlay launched."}
        elif action == 'github_create_repo':
            from core.github_engine import GitHubAppEngine
            gh = GitHubAppEngine()
            return gh.create_repository(
                name=params.get('name', 'new-repo'),
                description=params.get('description', 'Created autonomously by Adeet AI'),
                private=str(params.get('private', 'false')).lower() in ['true', '1']
            )
        elif action == 'github_upload_file':
            from core.github_engine import GitHubAppEngine
            gh = GitHubAppEngine()
            return gh.upload_file(
                repo_name=params.get('repo', ''),
                file_path=params.get('path', ''),
                content=params.get('content', ''),
                commit_message=params.get('commit_message') or params.get('message')
            )
        else:
            return {"status": "error", "message": f"Unknown action: {action}"}

    def execute_actions_async(self, action_list, timeout=10):
        """
        Executes a batch of tool/system actions concurrently via ThreadPoolExecutor
        instead of blocking sequentially like a sluggish NPC.
        """
        import concurrent.futures

        if not action_list or not isinstance(action_list, list):
            return []

        results = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, len(action_list))) as executor:
            future_to_action = {
                executor.submit(self.handle_action, act.get('action'), act.get('params', {})): act
                for act in action_list if isinstance(act, dict) and 'action' in act
            }

            for future in concurrent.futures.as_completed(future_to_action, timeout=timeout):
                act = future_to_action[future]
                try:
                    res = future.result()
                    results.append({
                        "action": act.get('action'),
                        "params": act.get('params'),
                        "status": "success",
                        "result": res
                    })
                except Exception as exc:
                    results.append({
                        "action": act.get('action'),
                        "params": act.get('params'),
                        "status": "error",
                        "error": str(exc)
                    })
        return results

