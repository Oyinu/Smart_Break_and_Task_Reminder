import json
import os
import threading
import time

import db
import activity_monitor
import fatigue_engine
import task_manager

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, 'data')
DASHBOARD_PATH = os.path.join(DATA_DIR, 'dashboard.json')
PENDING_TASKS_DIR = os.path.join(DATA_DIR, 'pending_tasks')
DASHBOARD_UPDATE_INTERVAL = 2  # seconds
PENDING_TASKS_POLL_INTERVAL = 2  # seconds


def start_activity_monitor():
    """Starts the keyboard/mouse listeners and the 5-second reporting loop
    (report_activity) in its own daemon thread, since report_activity blocks
    forever."""
    activity_monitor.start_listeners()
    t = threading.Thread(target=activity_monitor.report_activity, daemon=True)
    t.start()
    return t


def start_fatigue_engine():
    """Runs fatigue_engine.monitor_fatigue() in its own daemon thread, since
    it also blocks forever."""
    t = threading.Thread(target=fatigue_engine.monitor_fatigue, daemon=True)
    t.start()
    return t


def export_dashboard_snapshot():
    """Writes the current fatigue score, recent score history, and task list
    to data/dashboard.json, so the Electron frontend can display live
    status without needing to talk to SQLite directly."""
    tasks = task_manager.get_all_tasks()
    snapshot = {
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "fatigue_score": round(fatigue_engine.fatigue_score, 2),
        "fatigue_threshold": fatigue_engine.THRESHOLD,
        "history": [
            {"timestamp": ts, "score": score}
            for ts, score in fatigue_engine.fatigue_history
        ],
        "tasks": [
            {
                "id": t_id,
                "title": title,
                "category": category,
                "due_time": due_time,
                "recurrence": recurrence,
                "is_completed": bool(is_completed),
            }
            for t_id, title, category, due_time, recurrence, is_completed in tasks
        ],
    }
    # Write to a temp file then rename, so the frontend never reads a
    # half-written file.
    tmp_path = DASHBOARD_PATH + ".tmp"
    with open(tmp_path, "w") as f:
        json.dump(snapshot, f)
    os.replace(tmp_path, DASHBOARD_PATH)


def start_dashboard_exporter():
    def _loop():
        while True:
            try:
                export_dashboard_snapshot()
            except Exception as e:
                print(f"[dashboard export] skipped a cycle: {e}")
            time.sleep(DASHBOARD_UPDATE_INTERVAL)

    t = threading.Thread(target=_loop, daemon=True)
    t.start()
    return t


def process_pending_tasks():
    """Looks for task-creation requests dropped by the Electron frontend in
    data/pending_tasks/*.json, creates each one through the normal
    task_manager.add_task() path (so it gets scheduled exactly like any
    other task), then deletes the request file."""
    if not os.path.isdir(PENDING_TASKS_DIR):
        return
    for fname in os.listdir(PENDING_TASKS_DIR):
        if not fname.endswith(".json"):
            continue
        fpath = os.path.join(PENDING_TASKS_DIR, fname)
        try:
            with open(fpath, "r") as f:
                payload = json.load(f)
            action = payload.get("action", "add")
            if action == "complete":
                task_manager.mark_completed(int(payload["id"]))
                print(f"[pending task] completed task {payload['id']}")
            elif action == "delete":
                task_manager.delete_task(int(payload["id"]))
                print(f"[pending task] deleted task {payload['id']}")
            else:
                title = payload["title"]
                category = payload.get("category", "")
                due_time = payload["due_time"]
                recurrence = payload.get("recurrence", "none")
                task_manager.add_task(title, category, due_time, recurrence)
                print(f"[pending task] created '{title}' (due {due_time}, {recurrence})")
        except Exception as e:
            print(f"[pending task] failed to process {fname}: {e}")
        finally:
            # Remove the request file whether it succeeded or failed, so a
            # bad request doesn't get retried forever and spam the log.
            try:
                os.remove(fpath)
            except OSError:
                pass


def start_pending_tasks_watcher():
    def _loop():
        while True:
            try:
                process_pending_tasks()
            except Exception as e:
                print(f"[pending task watcher] skipped a cycle: {e}")
            time.sleep(PENDING_TASKS_POLL_INTERVAL)

    t = threading.Thread(target=_loop, daemon=True)
    t.start()
    return t


def main():
    print("Initializing database...")
    db.init_db()
    os.makedirs(DATA_DIR, exist_ok=True)
    os.makedirs(PENDING_TASKS_DIR, exist_ok=True)

    print("Starting activity monitor...")
    start_activity_monitor()

    print("Starting fatigue engine...")
    start_fatigue_engine()

    print("Starting task scheduler...")
    # APScheduler's BackgroundScheduler runs its own background thread
    # internally, so this one does not need to be wrapped in a thread here.
    task_manager.start_scheduler()
    task_manager.load_existing_tasks_into_scheduler()

    print("Starting dashboard exporter...")
    start_dashboard_exporter()

    print("Starting pending-task watcher...")
    start_pending_tasks_watcher()

    print("Smart Break and Task Reminder System is running. Press Ctrl+C to stop.")
    try:
        # The activity monitor, fatigue engine, dashboard exporter, and
        # pending-task watcher threads are daemon threads, so without
        # something keeping the main thread alive, the whole process would
        # exit immediately after setup.
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nShutting down...")
        task_manager.scheduler.shutdown()


if __name__ == "__main__":
    main()