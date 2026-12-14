"""Windows integration: global hotkeys, grabbing selected text, tray icon,
autostart and single-instance handling."""
import ctypes
import socket
import sys
import threading
import time
import winreg

import keyboard
import pyperclip
import pystray
from PIL import Image, ImageDraw, ImageFont

from .config import APP_NAME, ASSETS_DIR, FROZEN, HOME_DIR

# ---------------- single instance ----------------

_IPC_PORT = 51873


def claim_single_instance(on_show) -> bool:
    """True if we are the first instance. Otherwise asks that one to show itself."""
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        srv.bind(("127.0.0.1", _IPC_PORT))
    except OSError:
        try:
            with socket.create_connection(("127.0.0.1", _IPC_PORT), timeout=1) as c:
                c.sendall(b"show")
        except OSError:
            pass
        return False
    srv.listen(2)

    def serve():
        while True:
            conn, _ = srv.accept()
            with conn:
                if conn.recv(16) == b"show":
                    on_show()

    threading.Thread(target=serve, daemon=True).start()
    return True


# ---------------- selected text ----------------

_user32 = ctypes.windll.user32
_MODIFIERS = ("ctrl", "alt", "shift", "left windows", "right windows")


def grab_selection(timeout: float = 0.6) -> str:
    """Copy the current selection in the focused app and return it ("" if none).
    Restores the previous text clipboard afterwards."""
    # Wait until the user lets go of the hotkey, or Ctrl+C would become Ctrl+Alt+C.
    end = time.time() + 1.0
    while time.time() < end and any(keyboard.is_pressed(k) for k in _MODIFIERS):
        time.sleep(0.02)
    try:
        previous = pyperclip.paste()
    except pyperclip.PyperclipException:
        previous = ""
    seq = _user32.GetClipboardSequenceNumber()
    keyboard.send("ctrl+c")
    end = time.time() + timeout
    while time.time() < end and _user32.GetClipboardSequenceNumber() == seq:
        time.sleep(0.02)
    if _user32.GetClipboardSequenceNumber() == seq:
        return ""  # nothing was selected
    time.sleep(0.03)
    try:
        text = pyperclip.paste()
    except pyperclip.PyperclipException:
        text = ""
    if previous:
        try:
            pyperclip.copy(previous)
        except pyperclip.PyperclipException:
            pass
    return text.strip()


# ---------------- hotkeys ----------------

class Hotkeys:
    def __init__(self):
        self._handles = []

    def register(self, bindings: dict) -> list:
        """bindings: {"ctrl+alt+t": callback}. Returns the hotkeys that failed."""
        for h in self._handles:
            try:
                keyboard.remove_hotkey(h)
            except (KeyError, ValueError):
                pass
        self._handles, failed = [], []
        for combo, cb in bindings.items():
            if not combo:
                continue
            try:
                self._handles.append(
                    keyboard.add_hotkey(combo, lambda cb=cb: threading.Thread(target=cb, daemon=True).start())
                )
            except ValueError:
                failed.append(combo)
        return failed


# ---------------- autostart ----------------

_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _launch_command() -> str:
    if FROZEN:
        return f'"{sys.executable}"'
    pythonw = sys.executable.replace("python.exe", "pythonw.exe")
    return f'"{pythonw}" "{HOME_DIR / "main.py"}"'


def set_autostart(enabled: bool):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if enabled:
            winreg.SetValueEx(k, APP_NAME, 0, winreg.REG_SZ, _launch_command())
        else:
            try:
                winreg.DeleteValue(k, APP_NAME)
            except FileNotFoundError:
                pass


# ---------------- tray ----------------

def app_icon(size: int = 256) -> Image.Image:
    path = ASSETS_DIR / "icon.png"
    if path.exists():
        return Image.open(path)
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, size - 1, size - 1), radius=size // 4, fill=(91, 91, 214, 255))
    try:
        font = ImageFont.truetype("segoeuib.ttf", int(size * 0.62))
    except OSError:
        font = ImageFont.load_default()
    d.text((size / 2, size / 2), "L", font=font, fill="white", anchor="mm")
    return img


def start_tray(on_open, on_quit) -> pystray.Icon:
    menu = pystray.Menu(
        pystray.MenuItem("Buka Lingo", lambda: on_open(), default=True),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Keluar", lambda: on_quit()),
    )
    icon = pystray.Icon(APP_NAME, app_icon(64), APP_NAME, menu)
    icon.run_detached()
    return icon
