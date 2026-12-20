"""Agent tool for opt-in independent Windows AI virtual cursor and UI Automation control."""

from typing import List, Optional
from core.desktop_pointer import desktop_control_service

TOOL_NAME = "desktop_control"
TOOL_RISK = "ask"
TOOL_DESCRIPTION = (
    "Control Adeet AI's independent virtual cursor and Windows UI Automation actions: "
    "move, point, highlight, explain, click, double_click, scroll, type_text, inspect_ui, "
    "list_windows, open_app, capture_screen, or shortcut. Never moves the user's physical mouse."
)

TOOL_SCHEMA = {
    "name": TOOL_NAME,
    "description": TOOL_DESCRIPTION,
    "parameters": {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": [
                    "move",
                    "point",
                    "highlight",
                    "explain",
                    "click",
                    "double_click",
                    "scroll",
                    "type_text",
                    "shortcut",
                    "open_app",
                    "open_url",
                    "arrange_windows",
                    "create_document",
                    "draft_email",
                    "inspect_ui",
                    "list_windows",
                    "capture_screen",
                    "get_active_window",
                    "wait",
                ],
                "description": "Independent AI virtual cursor or UI Automation action.",
            },
            "target": {"type": "string", "description": "Accessible control name/description (e.g., 'Blue Test Button', 'Test Input', 'button on the right', or 'that')."},
            "window_title": {"type": "string", "description": "Optional target window title substring."},
            "hwnd": {"type": "integer", "description": "Optional target window HWND."},
            "tooltip": {"type": "string", "description": "Optional annotation tooltip text for point/highlight/explain."},
            "x": {"type": "integer", "description": "Virtual cursor screen X coordinate (only if no target)."},
            "y": {"type": "integer", "description": "Virtual cursor screen Y coordinate (only if no target)."},
            "button": {"type": "string", "enum": ["left", "right"], "description": "Mouse button."},
            "text": {"type": "string", "description": "Text to enter independently into target field."},
            "app": {"type": "string", "description": "Desktop application name (for open_app/open_url)."},
            "url": {"type": "string", "description": "HTTP/HTTPS URL to open in browser."},
            "path": {"type": "string", "description": "Approved file path for create_document."},
            "title": {"type": "string", "description": "Document title or email subject."},
            "content": {"type": "string", "description": "Document or email body text."},
            "recipient": {"type": "string", "description": "Email recipient address/name for draft_email."},
            "mode": {"type": "string", "enum": ["tile", "cascade"], "description": "Window layout mode for arrange_windows."},
            "keys": {"type": "array", "items": {"type": "string"}, "description": "Keyboard shortcut keys."},
            "amount": {"type": "integer", "description": "Scroll delta (negative scrolls down, positive scrolls up)."},
            "seconds": {"type": "number", "description": "Wait duration in seconds (max 10s)."},
            "require_confirm": {"type": "boolean", "description": "Require explicit user confirmation before executing."},
        },
        "required": ["action"],
    },
}


def run(
    action: str,
    target: str = "",
    window_title: Optional[str] = None,
    hwnd: Optional[int] = None,
    tooltip: str = "",
    x: Optional[int] = None,
    y: Optional[int] = None,
    button: str = "left",
    text: str = "",
    app: str = "",
    url: str = "",
    path: str = "",
    title: str = "",
    content: str = "",
    recipient: str = "",
    mode: str = "tile",
    keys: Optional[List[str]] = None,
    amount: int = -300,
    seconds: float = 0.5,
    require_confirm: bool = False,
) -> dict:
    return desktop_control_service.execute_action(
        action=action,
        x=x,
        y=y,
        target=target,
        tooltip=tooltip,
        button=button,
        text=text,
        app=app,
        url=url,
        path=path,
        title=title,
        content=content,
        recipient=recipient,
        mode=mode,
        keys=keys,
        amount=amount,
        seconds=seconds,
        hwnd=hwnd,
        window_title=window_title,
        require_confirm=require_confirm,
        caller_mode="agent",
    )
