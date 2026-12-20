"""
Adeet AI — Workstation Controls Extension (Windows)
Adds hardware/OS controls missing from base SystemController:
- Display brightness get/set (WMI, honest fallback if unsupported)
- Battery & power telemetry (psutil)
- Wi-Fi interface telemetry (netsh) & Settings opener
- Safe Clipboard read/write
- Open Window listing & focus/minimize/maximize
"""

import ctypes
import json
import os
import platform
import subprocess
from typing import Any, Dict, List

import psutil


class WorkstationControl:
    def _is_windows(self) -> bool:
        return platform.system().lower() == "windows"

    def get_battery_status(self) -> Dict[str, Any]:
        try:
            bat = psutil.sensors_battery()
            if bat is None:
                return {"present": False, "percent": None, "power_plugged": None, "note": "AC desktop or battery sensor unavailable."}
            return {
                "present": True,
                "percent": round(float(bat.percent), 1),
                "power_plugged": bool(bat.power_plugged),
                "secs_left": None if bat.secsleft in (-1, -2) else int(bat.secsleft),
            }
        except Exception as e:
            return {"present": False, "error": str(e)}

    def get_brightness(self) -> Dict[str, Any]:
        if not self._is_windows():
            return {"status": "unsupported", "message": "Windows WMI brightness only supported on Windows."}
        try:
            r = subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 "(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness -ErrorAction Stop | Select-Object -First 1).CurrentBrightness"],
                capture_output=True, text=True, timeout=4,
            )
            val = (r.stdout or "").strip()
            if r.returncode == 0 and val.isdigit():
                return {"status": "success", "brightness_pct": int(val)}
            return {"status": "unavailable", "message": "Display does not expose WMI brightness control."}
        except Exception as e:
            return {"status": "unavailable", "message": str(e)}

    def set_brightness(self, level_pct: int) -> Dict[str, Any]:
        lvl = max(5, min(100, int(level_pct)))
        if not self._is_windows():
            return {"status": "unsupported", "message": "Brightness control supported on Windows laptops/internal panels."}
        try:
            ps = (
                f"$m = Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods -ErrorAction Stop | Select-Object -First 1; "
                f"Invoke-CimMethod -InputObject $m -MethodName WmiSetBrightness -Arguments @{{Timeout=1; Brightness={lvl}}} | Out-Null; "
                f"Write-Output 'OK'"
            )
            r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=5)
            if r.returncode == 0 and "OK" in (r.stdout or ""):
                return {"status": "success", "brightness_pct": lvl}
            return {"status": "unavailable", "message": (r.stderr or r.stdout or "Monitor does not support WmiSetBrightness.").strip()[:200]}
        except Exception as e:
            return {"status": "unavailable", "message": str(e)}

    def get_wifi_status(self) -> Dict[str, Any]:
        if not self._is_windows():
            return {"status": "unsupported", "connected": False}
        try:
            r = subprocess.run(["netsh", "wlan", "show", "interfaces"], capture_output=True, text=True, timeout=4)
            txt = r.stdout or ""
            ssid = ""
            state = ""
            signal = ""
            for line in txt.splitlines():
                if ":" not in line:
                    continue
                k, v = [p.strip() for p in line.split(":", 1)]
                kl = k.lower()
                if kl == "state":
                    state = v
                elif kl == "ssid":
                    ssid = v
                elif kl == "signal":
                    signal = v
            return {
                "status": "success",
                "connected": state.lower() == "connected",
                "state": state or "unknown",
                "ssid": ssid,
                "signal": signal,
            }
        except Exception as e:
            return {"status": "error", "connected": False, "message": str(e)}

    def open_os_settings(self, pane: str = "wifi") -> Dict[str, Any]:
        uri_map = {
            "wifi": "ms-settings:network-wifi",
            "bluetooth": "ms-settings:bluetooth",
            "display": "ms-settings:display",
            "sound": "ms-settings:sound",
            "battery": "ms-settings:batterysaver",
            "windowsupdate": "ms-settings:windowsupdate",
        }
        uri = uri_map.get(pane.lower().strip(), "ms-settings:")
        if not self._is_windows():
            return {"status": "unsupported", "uri": uri}
        try:
            os.startfile(uri)
            return {"status": "success", "opened": uri}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    def get_clipboard(self) -> Dict[str, Any]:
        if not self._is_windows():
            return {"status": "unsupported", "text": ""}
        try:
            r = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-Clipboard -Raw"], capture_output=True, text=True, timeout=3)
            return {"status": "success", "text": (r.stdout or "")[:8000]}
        except Exception as e:
            return {"status": "error", "text": "", "message": str(e)}

    def set_clipboard(self, text: str) -> Dict[str, Any]:
        if not self._is_windows():
            return {"status": "unsupported"}
        try:
            subprocess.run(["powershell", "-NoProfile", "-Command", "$input | Set-Clipboard"], input=str(text or ""), text=True, capture_output=True, timeout=3)
            return {"status": "success", "length": len(str(text or ""))}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    def list_windows(self, limit: int = 25) -> List[Dict[str, Any]]:
        if not self._is_windows():
            return []
        wins: List[Dict[str, Any]] = []
        user32 = ctypes.windll.user32
        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

        def cb(hwnd, _):
            if user32.IsWindowVisible(hwnd):
                ln = user32.GetWindowTextLengthW(hwnd)
                if ln > 0:
                    buf = ctypes.create_unicode_buffer(ln + 1)
                    user32.GetWindowTextW(hwnd, buf, ln + 1)
                    title = buf.value.strip()
                    if title and title not in ("Program Manager", "Settings"):
                        wins.append({"hwnd": int(hwnd), "title": title})
            return len(wins) < limit

        try:
            user32.EnumWindows(WNDENUMPROC(cb), 0)
        except Exception:
            pass
        return wins

    def control_window(self, action: str, title_or_hwnd: str) -> Dict[str, Any]:
        if not self._is_windows():
            return {"status": "unsupported"}
        user32 = ctypes.windll.user32
        target_hwnd = None
        if str(title_or_hwnd).isdigit():
            target_hwnd = int(title_or_hwnd)
        else:
            q = str(title_or_hwnd or "").lower().strip()
            for w in self.list_windows(limit=60):
                if q in w["title"].lower():
                    target_hwnd = w["hwnd"]
                    break
        if not target_hwnd or not user32.IsWindow(target_hwnd):
            return {"status": "error", "message": f"Window matching '{title_or_hwnd}' not found."}
        act = str(action or "focus").lower().strip()
        SW_MAP = {"minimize": 6, "maximize": 3, "restore": 9, "focus": 9}
        cmd = SW_MAP.get(act, 9)
        user32.ShowWindow(target_hwnd, cmd)
        if act in ("focus", "restore", "maximize"):
            try:
                user32.SetForegroundWindow(target_hwnd)
            except Exception:
                pass
        return {"status": "success", "action": act, "hwnd": target_hwnd}


workstation_control = WorkstationControl()
