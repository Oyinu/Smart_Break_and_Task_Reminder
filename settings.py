"""User-adjustable settings, saved as JSON in the data folder.

The fatigue engine reads these on every cycle, so changes made in the
Settings tab take effect immediately, with no restart.
"""
import json
import os
import threading

import paths

DEFAULTS = {
    "threshold": 70,            # fatigue score that triggers a break reminder
    "max_intensity": 200,       # events per 5 s counted as "maximum" activity
    "alpha": 0.3,               # EMA smoothing factor
    "break_reminders_enabled": True,
    "show_break_window": True,  # open the break window with each reminder
    "break_minutes": 5,         # length of a break
    "snooze_minutes": 5,        # how long "Snooze" waits
    "start_with_windows": False,
    "welcomed": False,          # first-run privacy note has been shown
}

# (min, max) allowed for numeric settings
LIMITS = {
    "threshold": (30, 95),
    "max_intensity": (50, 500),
    "alpha": (0.05, 0.9),
    "break_minutes": (1, 30),
    "snooze_minutes": (1, 30),
}

_lock = threading.Lock()
_values = dict(DEFAULTS)


def _clean(key, value):
    if key in LIMITS:
        lo, hi = LIMITS[key]
        value = type(DEFAULTS[key])(value)
        return max(lo, min(hi, value))
    if isinstance(DEFAULTS[key], bool):
        return bool(value)
    return value


def load():
    """Read settings.json (if any) over the defaults."""
    with _lock:
        _values.clear()
        _values.update(DEFAULTS)
        try:
            with open(paths.SETTINGS_PATH, "r") as f:
                saved = json.load(f)
            for key in DEFAULTS:
                if key in saved:
                    _values[key] = _clean(key, saved[key])
        except (OSError, ValueError, TypeError):
            pass  # no file yet, or unreadable: stay on defaults
    return dict(_values)


def get(key):
    with _lock:
        return _values[key]


def all_settings():
    with _lock:
        return dict(_values)


def update(changes):
    """Validate, apply and save a dict of changes."""
    with _lock:
        for key, value in changes.items():
            if key in DEFAULTS:
                _values[key] = _clean(key, value)
        tmp = paths.SETTINGS_PATH + ".tmp"
        with open(tmp, "w") as f:
            json.dump(_values, f, indent=2)
        os.replace(tmp, paths.SETTINGS_PATH)
        return dict(_values)


def reset():
    keep = {"welcomed": get("welcomed")}      # restoring defaults shouldn't re-show the welcome note
    return update({**DEFAULTS, **keep})


load()
