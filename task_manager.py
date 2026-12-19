import sqlite3
import os
from datetime import datetime
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.cron import CronTrigger
from notifier import send_task_reminder

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, 'data', 'app.db')

scheduler = BackgroundScheduler()

def add_task(title, category, due_time, recurrence="none"):
    """
    due_time: ISO string, e.g. '2026-08-01T15:00:00'
    recurrence: 'none', 'daily', 'weekly', 'weekdays'
    """
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute('''
        INSERT INTO tasks (title, category, due_time, recurrence, is_completed)
        VALUES (?, ?, ?, ?, 0)
    ''', (title, category, due_time, recurrence))
    task_id = cur.lastrowid
    conn.commit()
    conn.close()

    schedule_task(task_id, title, due_time, recurrence)
    return task_id

def schedule_task(task_id, title, due_time, recurrence):
    job_id = f"task_{task_id}"
    due_dt = datetime.fromisoformat(due_time)

    if recurrence == "none":
        scheduler.add_job(
            send_task_reminder, DateTrigger(run_date=due_dt),
            args=[title], id=job_id, replace_existing=True
        )
    elif recurrence == "daily":
        scheduler.add_job(
            send_task_reminder, CronTrigger(hour=due_dt.hour, minute=due_dt.minute),
            args=[title], id=job_id, replace_existing=True
        )
    elif recurrence == "weekdays":
        scheduler.add_job(
            send_task_reminder, CronTrigger(day_of_week="mon-fri", hour=due_dt.hour, minute=due_dt.minute),
            args=[title], id=job_id, replace_existing=True
        )
    elif recurrence == "weekly":
        scheduler.add_job(
            send_task_reminder, CronTrigger(day_of_week=due_dt.strftime("%a").lower()[:3], hour=due_dt.hour, minute=due_dt.minute),
            args=[title], id=job_id, replace_existing=True
        )

def get_all_tasks():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute('SELECT id, title, category, due_time, recurrence, is_completed FROM tasks ORDER BY due_time')
    rows = cur.fetchall()
    conn.close()
    return rows

def mark_completed(task_id):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute('UPDATE tasks SET is_completed = 1 WHERE id = ?', (task_id,))
    conn.commit()
    conn.close()
    # A completed task must not keep firing reminders.
    job_id = f"task_{task_id}"
    if scheduler.get_job(job_id):
        scheduler.remove_job(job_id)

def delete_task(task_id):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute('DELETE FROM tasks WHERE id = ?', (task_id,))
    conn.commit()
    conn.close()
    job_id = f"task_{task_id}"
    if scheduler.get_job(job_id):
        scheduler.remove_job(job_id)

def load_existing_tasks_into_scheduler():
    """Call this once at app startup so previously saved tasks get re-scheduled."""
    tasks = get_all_tasks()
    for task_id, title, category, due_time, recurrence, is_completed in tasks:
        if not is_completed:
            schedule_task(task_id, title, due_time, recurrence)

def start_scheduler():
    if not scheduler.running:
        scheduler.start()

if __name__ == "__main__":
    start_scheduler()
    load_existing_tasks_into_scheduler()
    # quick test: one-time reminder 10 seconds from now
    from datetime import timedelta
    test_time = (datetime.now() + timedelta(seconds=10)).isoformat()
    add_task("Test reminder", "test", test_time, "none")
    print("Task scheduled for 10 seconds from now. Waiting...")
    import time
    time.sleep(15)