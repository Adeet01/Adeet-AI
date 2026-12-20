"""
Tool: notify
Pops a desktop alert and optionally speaks via voice engine.
"""

from typing import Dict, Any
import threading

TOOL_NAME = "notify"
TOOL_DESCRIPTION = "Displays a desktop notification / message box and optionally speaks the message aloud."
TOOL_RISK = "safe"

TOOL_SCHEMA = {
    "name": TOOL_NAME,
    "description": TOOL_DESCRIPTION,
    "parameters": {
        "title": {"type": "string", "description": "Notification title"},
        "message": {"type": "string", "description": "Notification body message"},
        "voice": {"type": "boolean", "description": "Whether to speak aloud via TTS", "default": False}
    },
    "required": ["title", "message"]
}

def run(title: str, message: str, voice: bool = False, **kwargs) -> Dict[str, Any]:
    try:
        # 1. Native Windows Message Box
        def _show_box():
            try:
                import ctypes
                ctypes.windll.user32.MessageBoxW(0, message, title, 0x40 | 0x1000)
            except Exception:
                pass
        threading.Thread(target=_show_box, daemon=True).start()

        # 2. Voice if requested
        if voice:
            try:
                from core.voice_engine import VoiceEngine
                v = VoiceEngine()
                v.speak_async(message)
            except Exception:
                pass

        return {
            "status": "success",
            "title": title,
            "message": message,
            "voice_spoken": voice
        }
    except Exception as e:
        return {"status": "error", "error": str(e)}
