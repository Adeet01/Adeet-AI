"""Tests for user‑approval integration.

We mock stdin to provide automatic responses and verify that the
functions correctly abort when the user denies permission.
"""

import io
import sys
import os
import shutil

import pytest

from core.computer_control import ComputerControl
from core.approval import request_user_approval

# Helper to capture stdout/stderr and provide mocked stdin
def run_with_input(mock_input: str, func, *args, **kwargs):
    original_stdin = sys.stdin
    original_stdout = sys.stdout
    sys.stdin = io.StringIO(mock_input)
    sys.stdout = io.StringIO()
    try:
        result = func(*args, **kwargs)
    finally:
        sys.stdin = original_stdin
        sys.stdout = original_stdout
    return result


def test_request_user_approval_yes():
    assert request_user_approval("Approve?") is True


def test_request_user_approval_no():
    # Simulate empty or 'n' response
    sys.stdin = io.StringIO("n\n")
    assert request_user_approval("Approve?") is False
    sys.stdin = sys.__stdin__


def test_copy_project_to_desktop_overwrite_denied(tmp_path, monkeypatch):
    # Setup a dummy source project
    src = tmp_path / "src_proj"
    src.mkdir()
    (src / "file.txt").write_text("data")

    # Destination on desktop (use temporary desktop dir)
    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    os.environ["ADEET_DESKTOP_DIR"] = str(desktop)

    ctrl = ComputerControl()

    # First copy succeeds (no conflict)
    res1 = ctrl.copy_project_to_desktop(str(src), overwrite=False)
    assert res1["status"] == "success"

    # Second copy triggers overwrite protection – mock denial
    def deny_input(prompt):
        return "n\n"
    monkeypatch.setattr('sys.stdin', io.StringIO("n\n"))
    res2 = ctrl.copy_project_to_desktop(str(src), overwrite=False)
    assert res2["status"] == "error"
    assert "User denied" in res2["error"]

    # Cleanup env var
    del os.environ["ADEET_DESKTOP_DIR"]


def test_create_desktop_shortcut_overwrite_denied(tmp_path, monkeypatch):
    # Dummy executable file
    exe = tmp_path / "app.exe"
    exe.write_text("dummy")
    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    os.environ["ADEET_DESKTOP_DIR"] = str(desktop)

    ctrl = ComputerControl()
    # First shortcut creation succeeds
    res1 = ctrl.create_desktop_shortcut(str(exe), "MyApp.lnk")
    assert res1["status"] == "success"

    # Second attempt should ask for overwrite – deny
    monkeypatch.setattr('sys.stdin', io.StringIO("n\n"))
    res2 = ctrl.create_desktop_shortcut(str(exe), "MyApp.lnk")
    assert res2["status"] == "error"
    assert "User denied" in res2["error"]

    del os.environ["ADEET_DESKTOP_DIR"]
