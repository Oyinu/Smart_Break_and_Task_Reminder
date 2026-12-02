import sqlite3
import os
import time
from notifier import send_break_reminder

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, 'data', 'app.db')

ALPHA = 0.3          # smoothing factor - how much recent activity matters vs history
THRESHOLD = 70        # fatigue score that triggers a break reminder
MAX_INTENSITY = 200    # cap for normalizing activity (tune based on real usage data)
HISTORY_LIMIT = 60      # how many recent (timestamp, score) points to keep in memory for the dashboard

fatigue_score = 0.0
fatigue_history = []   # [(timestamp_str, score), ...] most recent HISTORY_LIMIT points, used by the live dashboard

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
    return min(raw / MAX_INTENSITY, 1.0) * 100  # normalize to 0-100 scale

def update_fatigue_score():
    global fatigue_score
    row = get_latest_activity()
    if row is None:
        return fatigue_score

    keystrokes, mouse_events, idle_seconds = row
    intensity = compute_intensity(keystrokes, mouse_events, idle_seconds)

    fatigue_score = (ALPHA * intensity) + ((1 - ALPHA) * fatigue_score)
    _record_history(fatigue_score)
    return fatigue_score

def _record_history(score):
    """Keeps a short in-memory trail of recent scores so the live dashboard
    has something to plot without re-querying the whole activity_log table."""
    from datetime import datetime
    fatigue_history.append((datetime.now().isoformat(), round(score, 2)))
    if len(fatigue_history) > HISTORY_LIMIT:
        del fatigue_history[0]

def monitor_fatigue():
    global fatigue_score
    just_triggered = False
    while True:
        time.sleep(5)
        score = update_fatigue_score()
        print(f"Fatigue score: {score:.2f}")


        if score >= THRESHOLD and not just_triggered:
          print(">>> BREAK REMINDER TRIGGERED <<<")
          send_break_reminder()
          just_triggered = True
        elif score < THRESHOLD * 0.7:
           just_triggered = False


if __name__ == "__main__":
    monitor_fatigue()