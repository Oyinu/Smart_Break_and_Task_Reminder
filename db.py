import sqlite3
from datetime import datetime

import paths

DB_PATH = paths.DB_PATH


def init_db():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    cur.execute('''
        CREATE TABLE IF NOT EXISTS activity_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT,
            keystrokes INTEGER,
            mouse_events INTEGER,
            idle_seconds INTEGER
        )
    ''')

    cur.execute('''
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT,
            category TEXT,
            due_time TEXT,
            recurrence TEXT,
            is_completed INTEGER DEFAULT 0
        )
    ''')

    # One row each time a break reminder is triggered (used for the
    # dashboard's "reminders today" count and for evaluation results).
    cur.execute('''
        CREATE TABLE IF NOT EXISTS break_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT,
            fatigue_score REAL
        )
    ''')

    conn.commit()
    conn.close()


def log_break(score):
    conn = sqlite3.connect(DB_PATH)
    conn.execute('INSERT INTO break_log (timestamp, fatigue_score) VALUES (?, ?)',
                 (datetime.now().isoformat(), round(score, 2)))
    conn.commit()
    conn.close()


def count_breaks_today():
    today = datetime.now().strftime('%Y-%m-%d')
    conn = sqlite3.connect(DB_PATH)
    n = conn.execute('SELECT COUNT(*) FROM break_log WHERE timestamp LIKE ?',
                     (today + '%',)).fetchone()[0]
    conn.close()
    return n


if __name__ == "__main__":
    init_db()
    print("Database initialized.")
