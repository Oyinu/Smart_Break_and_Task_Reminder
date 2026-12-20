# Smart Break and Task Reminder System

A Windows desktop app that watches keyboard/mouse activity (never what you type),
computes an adaptive fatigue score, and reminds you to take breaks. It also
schedules one-time and recurring task reminders.

## Run from source
```
pip install -r requirements.txt
python main.py
```

## Build the installer (Windows)
```
.\build.ps1
```
Produces `dist\SmartBreakReminder\SmartBreakReminder.exe` and, if Inno Setup is
installed, `Output\SmartBreakReminder-Setup.exe`.

## Where data is stored
- From source: `./data/`
- Installed: `%APPDATA%\SmartBreakReminder\` (database, settings.json, app.log)

## Modules
| File | Role |
|---|---|
| `activity_monitor.py` | counts keystrokes / mouse events every 5 s |
| `fatigue_engine.py` | exponential-moving-average fatigue score, break trigger |
| `task_manager.py` | task storage and APScheduler reminders |
| `notifier.py` | Windows toast notifications |
| `db.py`, `settings.py`, `paths.py` | database, user settings, file locations |
| `gui.py` | Dashboard / Tasks / Settings window and tray icon |
| `main.py` | starts the services and the window |
