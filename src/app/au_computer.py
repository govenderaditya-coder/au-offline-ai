#!/usr/bin/env python3
"""
AU Computer Controller & Native GUI Automation Engine
Provides 100% native programmatic control of macOS mouse, keyboard, windows,
applications, and vision-guided click targeting via Apple CoreGraphics & Accessibility.
"""

import os
import sys
import subprocess
import time
from typing import Tuple, Optional, List, Dict, Any

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(os.path.dirname(SCRIPT_DIR))
COMPUTER_TOOL = os.path.join(PROJECT_ROOT, "tools", "au-computer")
if not os.path.exists(COMPUTER_TOOL):
    alt = os.path.join(SCRIPT_DIR, "..", "..", "tools", "au-computer")
    if os.path.exists(alt):
        COMPUTER_TOOL = os.path.abspath(alt)

class AUComputerController:
    def __init__(self, tool_path: str = COMPUTER_TOOL):
        self.tool_path = tool_path

    def get_mouse_position(self) -> Tuple[int, int]:
        """Returns the current mouse cursor location (x, y)."""
        try:
            res = subprocess.check_output([self.tool_path, "pos"], text=True).strip()
            parts = res.split(",")
            return int(parts[0]), int(parts[1])
        except Exception:
            return 0, 0

    def get_cursor_position(self) -> Tuple[int, int]:
        return self.get_mouse_position()

    def key(self, key_name: str, modifiers: Optional[List[str]] = None) -> str:
        return self.press_key(key_name, modifiers=modifiers)

    def get_screen_size(self) -> Tuple[int, int]:
        """Returns the main screen dimensions (width, height)."""
        try:
            res = subprocess.check_output([self.tool_path, "size"], text=True).strip()
            parts = res.split(",")
            return int(parts[0]), int(parts[1])
        except Exception:
            return 1920, 1080

    def move(self, x: int, y: int) -> str:
        """Moves the mouse cursor to (x, y)."""
        try:
            res = subprocess.check_output([self.tool_path, "move", str(x), str(y)], text=True).strip()
            return res
        except Exception as e:
            return f"Error moving mouse: {e}"

    def click(self, x: int, y: int, button: str = "left", double: bool = False) -> str:
        """Clicks at (x, y) with specified button ('left', 'right') or double click."""
        btn = "double" if double else button.lower()
        try:
            res = subprocess.check_output([self.tool_path, "click", str(x), str(y), btn], text=True).strip()
            return res
        except Exception as e:
            return f"Error clicking at ({x}, {y}): {e}"

    def drag(self, x1: int, y1: int, x2: int, y2: int) -> str:
        """Drags mouse from (x1, y1) to (x2, y2)."""
        try:
            res = subprocess.check_output([self.tool_path, "drag", str(x1), str(y1), str(x2), str(y2)], text=True).strip()
            return res
        except Exception as e:
            return f"Error dragging: {e}"

    def type_text(self, text: str) -> str:
        """Types string into frontmost application using native keystroke events."""
        try:
            res = subprocess.check_output([self.tool_path, "type", text], text=True).strip()
            return res
        except Exception as e:
            return f"Error typing text: {e}"

    def press_key(self, key_name: str, modifiers: Optional[List[str]] = None) -> str:
        """
        Presses a key with optional modifier keys.
        Key names: return, tab, space, escape, delete, up, down, left, right, a..z, 0..9.
        Modifiers: command, control, option, shift.
        """
        cmd = [self.tool_path, "key", key_name]
        if modifiers:
            cmd.extend(modifiers)
        try:
            res = subprocess.check_output(cmd, text=True).strip()
            return res
        except Exception as e:
            return f"Error pressing key {key_name}: {e}"

    def focus_application(self, app_name: str) -> str:
        """Activates and brings a macOS application to the front."""
        script = f'tell application "{app_name}" to activate'
        try:
            subprocess.run(["osascript", "-e", script], check=True, timeout=3)
            return f"Activated {app_name}"
        except Exception as e:
            return f"Error activating {app_name}: {e}"

    def send_notification(self, title: str, message: str) -> str:
        """Displays a native macOS banner notification."""
        script = f'display notification "{message}" with title "{title}"'
        try:
            subprocess.run(["osascript", "-e", script], check=True, timeout=2)
            return f"Notification sent: {title}"
        except Exception as e:
            return f"Error sending notification: {e}"

    def execute_terminal(self, command: str) -> Dict[str, Any]:
        """Executes a command directly in the shell and returns status, stdout, stderr."""
        try:
            proc = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=60)
            return {
                "exit_code": proc.returncode,
                "stdout": proc.stdout.strip(),
                "stderr": proc.stderr.strip()
            }
        except subprocess.TimeoutExpired:
            return {"exit_code": -1, "stdout": "", "stderr": "Command timed out after 60s"}
        except Exception as e:
            return {"exit_code": -1, "stdout": "", "stderr": str(e)}

if __name__ == "__main__":
    controller = AUComputerController()
    print("Testing AU Native Computer Automation...")
    pos = controller.get_mouse_position()
    size = controller.get_screen_size()
    print(f"Screen Dimensions: {size[0]} x {size[1]}")
    print(f"Current Cursor Position: {pos[0]}, {pos[1]}")
    controller.send_notification("AU Computer Control", "AU has full native control of your Mac.")
    print("Test notification sent.")
