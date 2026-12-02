from win11toast import notify

def send_break_reminder():
    notify(
        "Time for a Break!",
        "You've been active for a while. Take a short break - stretch, rest your eyes, grab some water.",
        app_id="Smart Break and Task Reminder"
    )

def send_task_reminder(task_title):
    notify(
        "Task Reminder",
        f"Reminder: {task_title}",
        app_id="Smart Break and Task Reminder"
    )

if __name__ == "__main__":
    send_break_reminder()