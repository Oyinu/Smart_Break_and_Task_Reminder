"""Usage statistics and data export.

Everything here only *reads* the database; the History tab draws its
charts from these functions and the CSV export uses them too.
"""
import csv
import os
import sqlite3
from datetime import datetime, timedelta

import paths

ACTIVITY_INTERVAL_SECONDS = 5      # one activity_log row covers 5 seconds
OUTCOMES = ["taken", "snoozed", "skipped", "ignored"]


def _connect():
    return sqlite3.connect(paths.DB_PATH)


def _day_list(days):
    today = datetime.now().date()
    return [(today - timedelta(days=i)).isoformat() for i in range(days - 1, -1, -1)]


def _outcome_bucket(outcome):
    """'pending' (never answered) counts as ignored."""
    return outcome if outcome in ("taken", "snoozed", "skipped") else "ignored"


def breaks_per_day(days=7):
    """[(date, {'taken': n, 'snoozed': n, 'skipped': n, 'ignored': n}), ...]"""
    day_list = _day_list(days)
    result = {d: dict.fromkeys(OUTCOMES, 0) for d in day_list}
    conn = _connect()
    rows = conn.execute(
        "SELECT substr(timestamp, 1, 10), outcome FROM break_log WHERE timestamp >= ?",
        (day_list[0],)).fetchall()
    conn.close()
    for day, outcome in rows:
        if day in result:
            result[day][_outcome_bucket(outcome)] += 1
    return [(d, result[d]) for d in day_list]


def activity_per_day(days=7):
    """[(date, active_minutes, idle_minutes), ...] from the 5-second activity log."""
    day_list = _day_list(days)
    result = {d: [0, 0] for d in day_list}
    conn = _connect()
    rows = conn.execute(
        """SELECT substr(timestamp, 1, 10),
                  SUM(CASE WHEN idle_seconds = 0 THEN 1 ELSE 0 END),
                  SUM(CASE WHEN idle_seconds > 0 THEN 1 ELSE 0 END)
           FROM activity_log WHERE timestamp >= ? GROUP BY 1""",
        (day_list[0],)).fetchall()
    conn.close()
    for day, active, idle in rows:
        if day in result:
            result[day] = [active or 0, idle or 0]
    per_min = ACTIVITY_INTERVAL_SECONDS / 60
    return [(d, result[d][0] * per_min, result[d][1] * per_min) for d in day_list]


def summary(days=7):
    breaks = breaks_per_day(days)
    totals = dict.fromkeys(OUTCOMES, 0)
    for _, counts in breaks:
        for k, v in counts.items():
            totals[k] += v
    reminders = sum(totals.values())

    start = _day_list(days)[0]
    conn = _connect()
    avg, peak = conn.execute(
        "SELECT AVG(score), MAX(score) FROM fatigue_log WHERE timestamp >= ?", (start,)).fetchone()
    conn.close()

    activity = activity_per_day(days)
    return {
        "reminders": reminders,
        "taken": totals["taken"],
        "snoozed": totals["snoozed"],
        "skipped": totals["skipped"],
        "ignored": totals["ignored"],
        "compliance": (totals["taken"] / reminders * 100) if reminders else None,
        "avg_fatigue": avg,
        "peak_fatigue": peak,
        "active_minutes": sum(a for _, a, _ in activity),
        "idle_minutes": sum(i for _, _, i in activity),
    }


def recent_breaks(limit=10):
    """[(timestamp, score, outcome, snoozes), ...] newest first."""
    conn = _connect()
    rows = conn.execute(
        "SELECT timestamp, fatigue_score, outcome, snoozes FROM break_log ORDER BY id DESC LIMIT ?",
        (limit,)).fetchall()
    conn.close()
    return rows


def task_stats():
    conn = _connect()
    total, done = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(is_completed), 0) FROM tasks").fetchone()
    conn.close()
    return total, done


def export_csv(folder):
    """Writes breaks.csv, daily_summary.csv and tasks.csv into `folder`.
    Returns the list of files written."""
    os.makedirs(folder, exist_ok=True)
    written = []
    conn = _connect()

    path = os.path.join(folder, "breaks.csv")
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["timestamp", "fatigue_score", "outcome", "snoozes", "break_seconds"])
        w.writerows(conn.execute(
            "SELECT timestamp, fatigue_score, outcome, snoozes, break_seconds FROM break_log ORDER BY id"))
    written.append(path)

    path = os.path.join(folder, "tasks.csv")
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["title", "category", "due_time", "recurrence", "completed"])
        w.writerows(conn.execute(
            "SELECT title, category, due_time, recurrence, is_completed FROM tasks ORDER BY id"))
    written.append(path)

    # one row per day across everything recorded
    first = conn.execute("SELECT MIN(substr(timestamp, 1, 10)) FROM activity_log").fetchone()[0]
    conn.close()
    if first:
        span = (datetime.now().date() - datetime.fromisoformat(first).date()).days + 1
        breaks = dict(breaks_per_day(span))
        activity = {d: (a, i) for d, a, i in activity_per_day(span)}
        conn = _connect()
        fat = dict(conn.execute(
            "SELECT substr(timestamp, 1, 10), AVG(score) FROM fatigue_log GROUP BY 1").fetchall())
        conn.close()
        path = os.path.join(folder, "daily_summary.csv")
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["date", "reminders", "taken", "snoozed", "skipped", "ignored",
                        "active_minutes", "idle_minutes", "avg_fatigue"])
            for day in sorted(breaks):
                b = breaks[day]
                a, i = activity.get(day, (0, 0))
                af = fat.get(day)
                w.writerow([day, sum(b.values()), b["taken"], b["snoozed"], b["skipped"], b["ignored"],
                            round(a, 1), round(i, 1), "" if af is None else round(af, 1)])
        written.append(path)
    return written
