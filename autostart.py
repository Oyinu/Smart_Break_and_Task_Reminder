"""Start-with-Windows support (per-user, no admin rights needed)."""
import os
import sys

import paths

try:
    import winreg
except ImportError:          # not on Windows (e.g. tests on Linux)
    winreg = None

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _command():
    if paths.FROZEN:
        return f'"{sys.executable}" --minimized'
    pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    exe = pythonw if os.path.exists(pythonw) else sys.executable
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "main.py")
    return f'"{exe}" "{script}" --minimized'


def is_supported():
    return winreg is not None


def is_enabled():
    if winreg is None:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, paths.APP_NAME)
            return True
    except OSError:
        return False


def set_enabled(enabled):
    """Returns True if the registry now matches the request."""
    if winreg is None:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, paths.APP_NAME, 0, winreg.REG_SZ, _command())
            else:
                try:
                    winreg.DeleteValue(key, paths.APP_NAME)
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False
