"""
Vision Engine Module - Screen Capture & Multimodal Vision Analysis
Supports full screen capture via native Windows GDI (BitBlt/GetDIBits), target window capture
(e.g. Roblox Studio), image optimization, and real-time UI/Code roasting via Gemini Vision.
"""

import os
import io
import time
import base64
import ctypes
import asyncio
import re
from ctypes import wintypes
from PIL import Image

try:
    import winocr
    WINOCR_AVAILABLE = True
except Exception:
    WINOCR_AVAILABLE = False

try:
    from core.paths import get_user_data_dir
    CAPTURES_DIR = os.path.join(get_user_data_dir(), "captures")
except Exception:
    BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    CAPTURES_DIR = os.path.join(BASE_DIR, "ui", "static", "captures")
os.makedirs(CAPTURES_DIR, exist_ok=True)


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ('biSize', wintypes.DWORD),
        ('biWidth', wintypes.LONG),
        ('biHeight', wintypes.LONG),
        ('biPlanes', wintypes.WORD),
        ('biBitCount', wintypes.WORD),
        ('biCompression', wintypes.DWORD),
        ('biSizeImage', wintypes.DWORD),
        ('biXPelsPerMeter', wintypes.LONG),
        ('biYPelsPerMeter', wintypes.LONG),
        ('biClrUsed', wintypes.DWORD),
        ('biClrImportant', wintypes.DWORD),
    ]


class VisionEngine:
    def __init__(self):
        self.captures_dir = CAPTURES_DIR
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

    def find_roblox_studio_hwnd(self):
        """Locates the main Roblox Studio window handle if running."""
        user32 = ctypes.windll.user32
        studio_hwnd = None

        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

        def enum_windows_callback(hwnd, extra):
            nonlocal studio_hwnd
            if user32.IsWindowVisible(hwnd):
                length = user32.GetWindowTextLengthW(hwnd)
                if length > 0:
                    buff = ctypes.create_unicode_buffer(length + 1)
                    user32.GetWindowTextW(hwnd, buff, length + 1)
                    title = buff.value
                    if "roblox studio" in title.lower():
                        studio_hwnd = hwnd
                        return False  # Stop enumeration
            return True

        user32.EnumWindows(WNDENUMPROC(enum_windows_callback), 0)
        return studio_hwnd

    def _capture_window_or_screen_gdi(self, hwnd=None):
        """Captures a window or full desktop using Windows GDI BitBlt and GetDIBits."""
        user32 = ctypes.windll.user32
        gdi32 = ctypes.windll.gdi32

        if hwnd is None or not user32.IsWindow(hwnd):
            hwnd = user32.GetDesktopWindow()
            w = user32.GetSystemMetrics(0)
            h = user32.GetSystemMetrics(1)
            x, y = 0, 0
        else:
            rect = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            w = max(100, rect.right - rect.left)
            h = max(100, rect.bottom - rect.top)
            x, y = rect.left, rect.top

        hdc_screen = user32.GetDC(0)
        hdc_mem = gdi32.CreateCompatibleDC(hdc_screen)
        hbmp = gdi32.CreateCompatibleBitmap(hdc_screen, w, h)
        gdi32.SelectObject(hdc_mem, hbmp)

        # SRCCOPY = 0x00CC0020, CAPTUREBLT = 0x40000000
        gdi32.BitBlt(hdc_mem, 0, 0, w, h, hdc_screen, x, y, 0x00CC0020 | 0x40000000)

        bmi = BITMAPINFOHEADER()
        bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.biWidth = w
        bmi.biHeight = -h  # top-down DIB
        bmi.biPlanes = 1
        bmi.biBitCount = 32
        bmi.biCompression = 0

        buf = ctypes.create_string_buffer(w * h * 4)
        lines = gdi32.GetDIBits(hdc_mem, hbmp, 0, h, buf, ctypes.byref(bmi), 0)

        gdi32.DeleteObject(hbmp)
        gdi32.DeleteDC(hdc_mem)
        user32.ReleaseDC(0, hdc_screen)

        if lines > 0:
            img = Image.frombuffer('RGBA', (w, h), buf, 'raw', 'BGRA', 0, 1)
            return img.convert('RGB')
        return None

    def _prune_old_captures(self, keep_last: int = 5):
        """Removes older capture JPGs so disk usage and directory scans stay minimal."""
        try:
            files = [
                os.path.join(self.captures_dir, fn)
                for fn in os.listdir(self.captures_dir)
                if fn.startswith("capture_") and fn.endswith(".jpg")
            ]
            if len(files) > keep_last:
                files.sort(key=lambda p: os.path.getmtime(p))
                for stale in files[:-keep_last]:
                    try:
                        os.remove(stale)
                    except Exception:
                        pass
        except Exception:
            pass

    def capture_screen(self, target="auto", max_dimension=(1920, 1080), quality=85, save_disk=True):
        """
        Captures the screen or specific application window.
        target: 'auto' (prefers Roblox Studio if open, else screen), 'studio', or 'screen'.
        Returns dict with base64 data, optional filepath, and metadata while releasing PIL buffers immediately.
        """
        img = None
        target_name = "Desktop Screen"

        if target in ["auto", "studio"]:
            studio_hwnd = self.find_roblox_studio_hwnd()
            if studio_hwnd:
                img = self._capture_window_or_screen_gdi(hwnd=studio_hwnd)
                if img:
                    target_name = "Roblox Studio"

        if img is None:
            img = self._capture_window_or_screen_gdi(hwnd=None)
            target_name = "Desktop Screen"

        if img is None:
            img = Image.new('RGB', (1280, 720), color=(20, 20, 20))
            target_name = "Virtual Canvas"

        # Resize in place before encoding and release Image objects immediately to prevent RAM spikes
        img.thumbnail(max_dimension, Image.Resampling.LANCZOS)
        out_w, out_h = img.width, img.height
        buffer = io.BytesIO()
        img.save(buffer, format="JPEG", quality=quality)
        try:
            img.close()
        except Exception:
            pass
        raw_bytes = buffer.getvalue()
        buffer.close()
        b64_str = base64.b64encode(raw_bytes).decode("utf-8")

        timestamp = time.strftime("%Y%m%d_%H%M%S")
        filename = f"capture_{timestamp}.jpg"
        filepath = ""
        if save_disk:
            filepath = os.path.join(self.captures_dir, filename)
            try:
                with open(filepath, "wb") as f:
                    f.write(raw_bytes)
                self._prune_old_captures(keep_last=5)
            except Exception:
                filepath = ""

        return {
            "status": "success",
            "target": target_name,
            "filename": filename,
            "filepath": filepath,
            "relative_url": f"/static/captures/{filename}" if filepath else "",
            "base64": b64_str,
            "data_url": f"data:image/jpeg;base64,{b64_str}",
            "mime_type": "image/jpeg",
            "width": out_w,
            "height": out_h,
            "timestamp": timestamp
        }

    def capture_and_roast(self, ai_engine, custom_prompt=None, target="auto"):
        """
        Captures screen/Studio and asks AI Engine to roast the UI layout, code, or studio setup.
        Uses active personality mode (Grok Abuse / Savage / Claude).
        """
        cap = self.capture_screen(target=target)
        if cap.get("status") != "success":
            return {"status": "error", "message": "Failed to capture screen"}

        image_payload = {
            "data": cap["base64"],
            "mime_type": cap["mime_type"],
            "name": cap["filename"]
        }

        active_mode = ai_engine.config.get("personality_mode", "normal")
        if custom_prompt:
            prompt = custom_prompt
        elif active_mode in ["grok_abuse", "grok_slang", "sarcastic"]:
            prompt = (
                f"You are Adeet AI in Grok roast mode. Look at this live screenshot of my {cap['target']} right now.\n"
                "ROAST IT BRUTALLY. Roast my UI hierarchy, messy Explorer/Properties layout, color schemes, "
                "font choices, spaghetti code visible on screen, open tabs, or general Roblox Studio chaos. "
                "Every single line must bite. Zero softening, zero apologies. "
                "Then in 2-3 lines at the end, give the actual elite fix for how to make it look clean and professional."
            )
        else:
            prompt = (
                f"Inspect this screenshot of my {cap['target']}. Analyze the UI/UX layout, visual hierarchy, "
                "code readability, and architectural structure. Highlight any issues, misalignments, or antipatterns, "
                "and provide constructive recommendations to elevate it to production-grade quality."
            )

        ai_resp = ai_engine.generate_response(prompt, image_data=image_payload)
        return {
            "status": "success",
            "target": cap["target"],
            "image": cap,
            "roast": ai_resp.get("reply", ""),
            "provider": ai_resp.get("provider", "Gemini Vision"),
            "model": ai_resp.get("model", "Vision")
        }

    def ocr_screen(self, target="auto"):
        """
        Captures screen/window and runs fast native Windows 11 OCR.
        Returns extracted text, detected lines, and bounding metadata.
        """
        img_cap = self.capture_screen(target=target)
        if img_cap.get("status") != "success":
            return {"status": "error", "message": "Failed to capture display for OCR"}

        filepath = img_cap["filepath"]
        extracted_text = ""

        if WINOCR_AVAILABLE:
            try:
                pil_img = Image.open(filepath)
                # Run async winocr in current event loop or new loop
                try:
                    loop = asyncio.get_event_loop()
                    if loop.is_running():
                        import concurrent.futures
                        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as ex:
                            result = ex.submit(lambda: asyncio.run(winocr.recognize_pil(pil_img))).result()
                    else:
                        result = loop.run_until_complete(winocr.recognize_pil(pil_img))
                except RuntimeError:
                    result = asyncio.run(winocr.recognize_pil(pil_img))
                extracted_text = result.text.strip()
            except Exception as ocr_err:
                print(f"[WinOCR Warning]: {ocr_err}")

        lines = [line.strip() for line in extracted_text.splitlines() if line.strip()]

        return {
            "status": "success",
            "target": img_cap["target"],
            "text": extracted_text,
            "line_count": len(lines),
            "lines": lines,
            "image": img_cap
        }

    def detect_screen_errors(self, target="auto", ai_engine=None):
        """
        Captures the screen, performs OCR, and scans for runtime tracebacks,
        exceptions, syntax errors, and crash dialogs.
        If an error is found, autonomously generates a root cause analysis & code fix.
        """
        ocr_res = self.ocr_screen(target=target)
        if ocr_res.get("status") != "success":
            return {"status": "error", "message": ocr_res.get("message", "Screen capture failed")}

        text = ocr_res.get("text", "")
        cap = ocr_res.get("image", {})

        # High-confidence error signatures
        error_patterns = [
            r"Traceback \(most recent call last\):[\s\S]+?(?:Error|Exception):[^\n]+",
            r"(?:SyntaxError|NameError|TypeError|ValueError|IndexError|KeyError|AttributeError|ImportError|ZeroDivisionError):[^\n]+",
            r"(?:RuntimeError|AssertionError|RecursionError|MemoryError|FileNotFoundError|PermissionError):[^\n]+",
            r"(?:Failed to compile|Compilation error|error MSB\d+|Fatal error)[^\n]+",
            r"(?:W-CD00|Infinite loop detected|Script timeout|ServerScriptService\.[^\n]+error)[^\n]+",
            r"(?:Exception in thread|FATAL EXCEPTION|Uncaught Exception|UnhandledPromiseRejection)[^\n]+",
            r"(?:404 Not Found|500 Internal Server Error|502 Bad Gateway)[^\n]+"
        ]

        detected_matches = []
        for pattern in error_patterns:
            matches = re.findall(pattern, text, flags=re.IGNORECASE)
            if matches:
                detected_matches.extend(matches)

        # Fallback check for standalone error keywords
        keyword_hits = []
        if not detected_matches:
            for kw in ["Traceback", "SyntaxError", "NameError", "TypeError", "AttributeError", "Exception:", "Error:"]:
                if kw.lower() in text.lower():
                    # Extract surrounding lines
                    for line in ocr_res.get("lines", []):
                        if kw.lower() in line.lower():
                            keyword_hits.append(line)

        has_error = bool(detected_matches or keyword_hits)
        matched_snippet = "\n".join(detected_matches[:3]) if detected_matches else "\n".join(keyword_hits[:4])

        analysis_and_fix = None
        if has_error and ai_engine:
            fix_prompt = (
                f"I captured a live screenshot of Adeet's screen ({cap.get('target', 'Desktop')}).\n"
                f"The OCR engine detected the following on-screen error:\n\n"
                f"```\n{matched_snippet}\n```\n\n"
                "Full Screen OCR Context:\n"
                f"{text[:1500]}\n\n"
                "Directly diagnose what caused this error, which line or file has the issue, "
                "and provide the exact corrected code to resolve it immediately."
            )
            try:
                fix_resp = ai_engine.generate_response(fix_prompt, image_data={
                    "data": cap.get("base64"),
                    "mime_type": cap.get("mime_type", "image/jpeg"),
                    "name": cap.get("filename")
                })
                analysis_and_fix = fix_resp.get("reply", "")
            except Exception as e:
                analysis_and_fix = f"Failed to generate automated fix: {e}"

        if has_error:
            summary = (
                f"🚨 **On-Screen Error Detected on {cap.get('target', 'Desktop')}!**\n\n"
                f"**Extracted Error Signature:**\n```\n{matched_snippet}\n```\n\n"
            )
            if analysis_and_fix:
                summary += f"💡 **Autonomous Diagnosis & Solution:**\n\n{analysis_and_fix}"
        else:
            summary = f"✅ **Screen Inspection Clean:** No active compiler crashes, tracebacks, or runtime error dialogs detected on {cap.get('target', 'Desktop')}."

        return {
            "status": "success",
            "has_error": has_error,
            "error_snippet": matched_snippet if has_error else None,
            "analysis_and_fix": analysis_and_fix,
            "message": summary,
            "image": cap,
            "raw_text_preview": text[:500]
        }
