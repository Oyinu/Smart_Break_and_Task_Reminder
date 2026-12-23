"""Central place for every file location the app uses.

Running from source (python main.py): data lives in ./data next to the code,
so your existing app.db keeps working.

Running as an installed program (PyInstaller .exe): data lives in
%APPDATA%\\SmartBreakReminder, because the install folder (Program Files)
is not writable by normal users.

Set SBR_DATA_DIR to override both (used for testing).
"""
import os
import sys

APP_NAME = "SmartBreakReminder"
APP_TITLE = "Smart Break and Task Reminder"
APP_VERSION = "1.0.0"
FROZEN = getattr(sys, "frozen", False)


def _resolve_data_dir():
    override = os.environ.get("SBR_DATA_DIR")
    if override:
        path = override
    elif FROZEN:
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        path = os.path.join(base, APP_NAME)
    else:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
    os.makedirs(path, exist_ok=True)
    return path


DATA_DIR = _resolve_data_dir()
DB_PATH = os.path.join(DATA_DIR, "app.db")
SETTINGS_PATH = os.path.join(DATA_DIR, "settings.json")
LOG_PATH = os.path.join(DATA_DIR, "app.log")
LOCK_PATH = os.path.join(DATA_DIR, "app.lock")


def resource_path(relative):
    """Path to a bundled read-only file (icons etc.), in source or .exe."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, relative)
