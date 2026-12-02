from pynput import mouse, keyboard
import time
import threading
import sqlite3
import os
from datetime import datetime


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, 'data', 'app.db')

keystroke_count = 0
mouse_event_count = 0
lock = threading.Lock()

def on_key_press(key):
    global keystroke_count
    with lock:
        keystroke_count += 1

def on_mouse_move(x, y):
    global mouse_event_count
    with lock:
        mouse_event_count += 1

def on_click(x, y, button, pressed):
    global mouse_event_count
    with lock:
        mouse_event_count += 1

def start_listeners():
    keyboard_listener = keyboard.Listener(on_press=on_key_press)
    mouse_listener = mouse.Listener(on_move=on_mouse_move, on_click=on_click)
    keyboard_listener.start()
    mouse_listener.start()


def log_activity(keystrokes, mouse_events, idle_seconds=0):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute('''
        INSERT INTO activity_log (timestamp, keystrokes, mouse_events, idle_seconds)
        VALUES (?, ?, ?, ?)
    ''', (datetime.now().isoformat(), keystrokes, mouse_events, idle_seconds))
    conn.commit()
    conn.close()

def report_activity():
    global keystroke_count, mouse_event_count
    while True:
        time.sleep(5)
        with lock:
            k, m = keystroke_count, mouse_event_count
            keystroke_count = 0
            mouse_event_count = 0

        idle_seconds = 5 if (k == 0 and m == 0) else 0
        log_activity(k, m, idle_seconds)
        print(f"Logged -> Keystrokes: {k}, Mouse events: {m}, Idle: {idle_seconds}s")

if __name__ == "__main__":
    start_listeners()
    report_activity() 