import sqlite3
import time
from datetime import datetime

import db
import paths
import settings
from notifier import send_break_reminder

DB_PATH = paths.DB_PATH

HISTORY_LIMIT = 60      # recent (timestamp, score) points kept in memory for the dashboard chart
HYSTERESIS = 0.7        # after a reminder, the score must fall below threshold * 0.7 before another can fire

fatigue_score = 0.0
fatigue_history = []    # [(iso_timestamp, score), ...], most recent HISTORY_LIMIT points
SAMPLE_EVERY = 6        # save the score to the database every 6th cycle (~30 s)

_break_listeners = []   # called as fn(break_id, score) whenever a reminder fires


def add_break_listener(fn):
    """Lets the interface react to a reminder (the engine runs in its own thread)."""
    _break_listeners.append(fn)


def reset_score():
    """Called after the user completes a break: fatigue starts again from zero."""
    global fatigue_score
    fatigue_score = 0.0
    _record_history(0.0)


def get_latest_activity():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute('SELECT keystrokes, mouse_events, idle_seconds FROM activity_log ORDER BY id DESC LIMIT 1')
    row = cur.fetchone()
    conn.close()
    return row


def compute_intensity(keystrokes, mouse_events, idle_seconds):
    if idle_seconds > 0:
        return 0.0
    raw = keystrokes + mouse_events
    return min(raw / settings.get("max_intensity"), 1.0) * 100  # normalise to 0-100


def update_fatigue_score():
    """One exponential-moving-average step using the newest activity row."""
    global fatigue_score
    row = get_latest_activity()
    if row is None:
        return fatigue_score

    keystrokes, mouse_events, idle_seconds = row
    intensity = compute_intensity(keystrokes, mouse_events, idle_seconds)

    alpha = settings.get("alpha")
    fatigue_score = (alpha * intensity) + ((1 - alpha) * fatigue_score)
    _record_history(fatigue_score)
    return fatigue_score


def _record_history(score):
    fatigue_history.append((datetime.now().isoformat(), round(score, 2)))
    if len(fatigue_history) > HISTORY_LIMIT:
        del fatigue_history[0]


def monitor_fatigue():
    just_triggered = False
    cycle = 0
    while True:
        time.sleep(5)
        score = update_fatigue_score()
        print(f"Fatigue score: {score:.2f}")

        cycle += 1
        if cycle % SAMPLE_EVERY == 0:
            try:
                db.log_fatigue(score)
            except Exception as e:
                print(f"[fatigue log] failed: {e}")

        threshold = settings.get("threshold")
        if score >= threshold and not just_triggered:
            if settings.get("break_reminders_enabled"):
                print(">>> BREAK REMINDER TRIGGERED <<<")
                try:
                    break_id = db.log_break(score)
                    send_break_reminder()
                    for fn in list(_break_listeners):
                        fn(break_id, score)
                except Exception as e:
                    print(f"[break reminder] failed: {e}")
            just_triggered = True
        elif score < threshold * HYSTERESIS:
            just_triggered = False


if __name__ == "__main__":
    monitor_fatigue()
