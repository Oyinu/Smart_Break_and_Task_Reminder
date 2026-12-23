"""Smart Break and Task Reminder System - application entry point.

Starts the background services (activity monitor, fatigue engine, task
scheduler) and then runs the desktop interface in the main thread.

    python main.py              open the window
    python main.py --minimized  start hidden in the system tray
"""
import ctypes
import os
import sys
import threading
import traceback

import paths


def setup_logging():
    """The installed app has no console, so write output to a log file."""
    if not paths.FROZEN:
        return
    try:
        if os.path.exists(paths.LOG_PATH) and os.path.getsize(paths.LOG_PATH) > 1_000_000:
            os.remove(paths.LOG_PATH)
        log = open(paths.LOG_PATH, "a", buffering=1, encoding="utf-8")
        sys.stdout = log
        sys.stderr = log
    except OSError:
        pass


def start_services():
    import activity_monitor
    import fatigue_engine
    import task_manager

    activity_monitor.start_listeners()
    threading.Thread(target=activity_monitor.report_activity, daemon=True).start()
    threading.Thread(target=fatigue_engine.monitor_fatigue, daemon=True).start()
    # APScheduler runs its own background thread.
    task_manager.start_scheduler()
    task_manager.load_existing_tasks_into_scheduler()


def main():
    setup_logging()
    sys.excepthook = lambda *exc: traceback.print_exception(*exc)

    # Lets Windows group the taskbar icon and toast notifications under this app.
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(paths.APP_NAME)
    except Exception:
        pass

    from PySide6.QtCore import QLockFile
    from PySide6.QtWidgets import QApplication, QMessageBox

    app = QApplication(sys.argv)
    app.setStyle("Fusion")                # same look on every Windows version
    from gui import apply_light_theme
    apply_light_theme(app)
    app.setApplicationName(paths.APP_TITLE)
    app.setQuitOnLastWindowClosed(False)   # closing the window keeps it in the tray

    # Only one copy at a time: two monitors would double-count activity.
    lock = QLockFile(paths.LOCK_PATH)
    if not lock.tryLock(200):
        QMessageBox.information(None, paths.APP_TITLE,
                                "The app is already running - look for its icon in the system tray.")
        return 0

    import db
    db.init_db()
    start_services()

    from gui import MainWindow
    window = MainWindow()

    # Let Ctrl+C in the terminal stop the app cleanly (Qt's event loop would
    # otherwise swallow it). Set up BEFORE anything can block, such as the
    # first-run welcome dialog.
    import signal
    from PySide6.QtCore import QTimer
    signal.signal(signal.SIGINT, lambda *_: window.quit_app())
    keepalive = QTimer()
    keepalive.timeout.connect(lambda: None)   # wakes Python so it can see the signal
    keepalive.start(250)

    if "--minimized" not in sys.argv:
        window.show()
        # run the welcome note from inside the event loop, not before it starts
        QTimer.singleShot(0, window.show_welcome_once)

    code = app.exec()
    lock.unlock()
    return code


if __name__ == "__main__":
    sys.exit(main())
