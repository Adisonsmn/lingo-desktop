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
_MODIFIER_VKS = (0x10, 0x11, 0x12, 0x5B, 0x5C)  # Shift, Ctrl, Alt, left/right Windows


def _modifier_down() -> bool:
    return any(_user32.GetAsyncKeyState(vk) & 0x8000 for vk in _MODIFIER_VKS)


def grab_selection(timeout: float = 0.6) -> str:
    """Copy the current selection in the focused app and return it ("" if none).
    Restores the previous text clipboard afterwards."""
    # Wait until the user lets go of the hotkey, or Ctrl+C would become Ctrl+Alt+C.
    end = time.time() + 1.5
    while time.time() < end and _modifier_down():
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
# Uses the Win32 RegisterHotKey API: Windows itself consumes the key combination,
# so the focused app (e.g. a browser with its own Ctrl+Alt+T shortcut) never sees it.

_MOD_BITS = {"alt": 0x1, "ctrl": 0x2, "control": 0x2, "shift": 0x4, "win": 0x8, "windows": 0x8}
_MOD_NOREPEAT = 0x4000
_WM_HOTKEY = 0x0312
_WM_APP_APPLY = 0x8001  # WM_APP + 1: "re-register hotkeys" request for the hotkey thread
_NAMED_VK = {"space": 0x20, "enter": 0x0D, "return": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B,
             "backspace": 0x08, "insert": 0x2D, "delete": 0x2E, "home": 0x24, "end": 0x23,
             "page_up": 0x21, "prior": 0x21, "page_down": 0x22, "next": 0x22,
             "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28}


def parse_hotkey(combo: str):
    """'ctrl+alt+t' -> (modifier bits, virtual-key code), or None if invalid."""
    parts = [p.strip() for p in combo.lower().split("+") if p.strip()]
    if len(parts) < 2:
        return None
    mods = 0
    for p in parts[:-1]:
        if p not in _MOD_BITS:
            return None
        mods |= _MOD_BITS[p]
    key = parts[-1]
    if len(key) == 1 and key.isascii() and key.isalnum():
        vk = ord(key.upper())
    elif key[0] == "f" and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        vk = 0x6F + int(key[1:])
    elif key in _NAMED_VK:
        vk = _NAMED_VK[key]
    elif len(key) == 1:
        res = _user32.VkKeyScanW(ord(key))
        if res == -1:
            return None
        vk = res & 0xFF
    else:
        return None
    return mods, vk


class Hotkeys:
    """Global hotkeys on a dedicated thread with its own Windows message loop
    (RegisterHotKey must be called from the thread that receives WM_HOTKEY)."""

    def __init__(self):
        from ctypes import wintypes
        self._w = wintypes
        self._callbacks: dict[int, callable] = {}
        self._pending: dict = {}
        self._failed: list = []
        self._applied = threading.Event()
        self._ready = threading.Event()
        self._tid = 0
        threading.Thread(target=self._loop, name="hotkeys", daemon=True).start()
        self._ready.wait(2)

    def _loop(self):
        w = self._w
        user32 = ctypes.windll.user32
        user32.GetMessageW.argtypes = [ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT]
        user32.RegisterHotKey.argtypes = [w.HWND, ctypes.c_int, w.UINT, w.UINT]
        user32.UnregisterHotKey.argtypes = [w.HWND, ctypes.c_int]
        msg = w.MSG()
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)  # creates this thread's message queue
        self._tid = ctypes.windll.kernel32.GetCurrentThreadId()
        self._ready.set()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == _WM_HOTKEY:
                cb = self._callbacks.get(msg.wParam)
                if cb:
                    threading.Thread(target=cb, daemon=True).start()
            elif msg.message == _WM_APP_APPLY:
                self._apply(user32)

    def _apply(self, user32):
        for hk_id in self._callbacks:
            user32.UnregisterHotKey(None, hk_id)
        self._callbacks, failed = {}, []
        for hk_id, (combo, cb) in enumerate(self._pending.items(), start=1):
            if not combo:
                continue
            parsed = parse_hotkey(combo)
            if parsed and user32.RegisterHotKey(None, hk_id, parsed[0] | _MOD_NOREPEAT, parsed[1]):
                self._callbacks[hk_id] = cb
            else:
                failed.append(combo)  # invalid, or already taken by another app
        self._failed = failed
        self._applied.set()

    def register(self, bindings: dict) -> list:
        """bindings: {"ctrl+alt+t": callback}. Returns the hotkeys that could not be registered."""
        self._pending = dict(bindings)
        self._applied.clear()
        ctypes.windll.user32.PostThreadMessageW(self._tid, _WM_APP_APPLY, 0, 0)
        if not self._applied.wait(2):
            return list(bindings)
        return list(self._failed)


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
