import sqlite3
from datetime import datetime

import paths

DB_PATH = paths.DB_PATH


def _add_missing_columns(conn, table, columns):
    """Upgrade an existing database in place (keeps all existing data)."""
    existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
    for name, ddl in columns.items():
        if name not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")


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

    # One row each time a break reminder is triggered, plus what the user did.
    cur.execute('''
        CREATE TABLE IF NOT EXISTS break_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT,
            fatigue_score REAL
        )
    ''')
    _add_missing_columns(conn, "break_log", {
        "outcome": "TEXT DEFAULT 'pending'",     # pending / taken / snoozed / skipped / ignored
        "snoozes": "INTEGER DEFAULT 0",
        "break_seconds": "INTEGER DEFAULT 0",    # length of the break actually taken
    })

    # Fatigue score sampled every ~30 s, for averages and history charts.
    cur.execute('''
        CREATE TABLE IF NOT EXISTS fatigue_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT,
            score REAL
        )
    ''')
    cur.execute('CREATE INDEX IF NOT EXISTS idx_activity_ts ON activity_log(timestamp)')
    cur.execute('CREATE INDEX IF NOT EXISTS idx_break_ts ON break_log(timestamp)')
    cur.execute('CREATE INDEX IF NOT EXISTS idx_fatigue_ts ON fatigue_log(timestamp)')

    conn.commit()
    conn.close()


def log_break(score):
    """Record a new reminder and return its id. Any earlier reminder the user
    never answered is marked 'ignored'."""
    conn = sqlite3.connect(DB_PATH)
    conn.execute("UPDATE break_log SET outcome = 'ignored' WHERE outcome = 'pending'")
    cur = conn.execute('INSERT INTO break_log (timestamp, fatigue_score, outcome) VALUES (?, ?, ?)',
                       (datetime.now().isoformat(), round(score, 2), 'pending'))
    conn.commit()
    break_id = cur.lastrowid
    conn.close()
    return break_id


def set_break_outcome(break_id, outcome, break_seconds=None):
    conn = sqlite3.connect(DB_PATH)
    if break_seconds is None:
        conn.execute('UPDATE break_log SET outcome = ? WHERE id = ?', (outcome, break_id))
    else:
        conn.execute('UPDATE break_log SET outcome = ?, break_seconds = ? WHERE id = ?',
                     (outcome, int(break_seconds), break_id))
    conn.commit()
    conn.close()


def add_snooze(break_id):
    conn = sqlite3.connect(DB_PATH)
    conn.execute("UPDATE break_log SET snoozes = snoozes + 1, outcome = 'snoozed' WHERE id = ?", (break_id,))
    conn.commit()
    conn.close()


def log_fatigue(score):
    conn = sqlite3.connect(DB_PATH)
    conn.execute('INSERT INTO fatigue_log (timestamp, score) VALUES (?, ?)',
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
