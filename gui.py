"""The desktop interface: Dashboard, Tasks and Settings tabs plus a
system-tray icon. It talks to the backend modules directly (no files or
network in between)."""
import os
import sqlite3
import threading
from datetime import datetime

import pyqtgraph as pg
from PySide6.QtCore import QObject, Qt, QTimer, QDateTime, QUrl, Signal
from PySide6.QtGui import QAction, QDesktopServices, QFont, QIcon, QColor
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDateTimeEdit, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QLayout,
    QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow,
    QMenu, QMessageBox, QPushButton, QSpinBox, QSystemTrayIcon, QTableWidget,
    QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget, QAbstractItemView,
)

import analytics
import autostart
import db
import fatigue_engine
import paths
from pickers import DateTimeField
import settings
import task_manager

BLUE = "#1565c0"
GREEN = "#2e7d32"
RED = "#c62828"

STYLE = f"""
QMainWindow, QWidget#page {{ background: #f4f6f8; }}
QTabWidget::pane {{ border: none; }}
QTabBar::tab {{ padding: 9px 22px; margin-right: 2px; background: #e6eaee; border-top-left-radius: 6px; border-top-right-radius: 6px; color: #444; }}
QTabBar::tab:selected {{ background: #ffffff; color: {BLUE}; font-weight: 600; }}
QFrame#card, QFrame#panel {{ background: #ffffff; border-radius: 10px; border: 1px solid #e3e7eb; }}
QLabel#cardTitle {{ color: #777; font-size: 11px; }}
QLabel#cardValue {{ font-size: 28px; font-weight: 600; color: #1b1f23; }}
QLabel#panelTitle {{ font-size: 14px; font-weight: 600; color: #333; }}
QLabel#hint {{ color: #888; font-size: 11px; }}
QLabel#ok {{ color: {GREEN}; }}
QLabel#err {{ color: {RED}; }}
QLineEdit {{ padding: 6px 8px; border: 1px solid #d5dae0; border-radius: 6px; background: white; min-height: 20px; }}
QPushButton {{ padding: 7px 16px; border-radius: 6px; border: 1px solid #d5dae0; background: white; }}
QPushButton:hover {{ background: #f0f2f4; }}
QPushButton#primary {{ background: {BLUE}; color: white; border: none; font-weight: 600; }}
QPushButton#primary:hover {{ background: #0d47a1; }}
QPushButton#danger {{ color: {RED}; }}
QPushButton#small {{ padding: 3px 10px; }}
QTableWidget {{ background: white; border: none; gridline-color: #eef0f2; }}
QHeaderView::section {{ background: white; color: #777; border: none; border-bottom: 1px solid #e3e7eb; padding: 6px; font-weight: 500; }}
"""

DEFAULT_CATEGORIES = ["Health", "Study", "Work", "Personal", "Meeting", "Exercise", "Other"]

RECURRENCE_LABELS = [
    ("One-time", "none"),
    ("Daily", "daily"),
    ("Weekdays (Mon-Fri)", "weekdays"),
    ("Weekly", "weekly"),
]
RECURRENCE_NAMES = {value: label for label, value in RECURRENCE_LABELS}


def apply_light_theme(app):
    """Always use the light look, even when Windows is in dark mode
    (otherwise text turns white on our white panels)."""
    from PySide6.QtGui import QPalette
    try:
        app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    except Exception:
        pass                      # older Qt: the explicit palette below still applies
    ink, grey = QColor("#1b1f23"), QColor("#999999")
    pal = QPalette()
    for role, color in [
        (QPalette.Window, "#f4f6f8"), (QPalette.WindowText, ink),
        (QPalette.Base, "#ffffff"), (QPalette.AlternateBase, "#f4f6f8"),
        (QPalette.Text, ink), (QPalette.Button, "#ffffff"), (QPalette.ButtonText, ink),
        (QPalette.ToolTipBase, "#ffffff"), (QPalette.ToolTipText, ink),
        (QPalette.Highlight, BLUE), (QPalette.HighlightedText, "#ffffff"),
        (QPalette.PlaceholderText, grey), (QPalette.BrightText, "#ffffff"),
    ]:
        pal.setColor(role, QColor(color))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        pal.setColor(QPalette.Disabled, role, grey)
    app.setPalette(pal)


def app_icon():
    return QIcon(paths.resource_path("assets/icon.png"))


def pretty_due(iso):
    try:
        return datetime.fromisoformat(iso).strftime("%d %b %Y, %I:%M %p")
    except (ValueError, TypeError):
        return str(iso)


class StatCard(QFrame):
    def __init__(self, title):
        super().__init__()
        self.setObjectName("card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 14)
        lay.setSpacing(2)
        self._title = QLabel(title.upper())
        self._title.setObjectName("cardTitle")
        self._value = QLabel("--")
        self._value.setObjectName("cardValue")
        lay.addWidget(self._title)
        lay.addWidget(self._value)

    def set_value(self, text, color=None):
        self._value.setText(text)
        self._value.setStyleSheet(f"color: {color};" if color else "")


# --------------------------------------------------------------- Dashboard
class DashboardTab(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("page")
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(14)

        cards = QHBoxLayout()
        cards.setSpacing(14)
        self.score_card = StatCard("Current fatigue score")
        self.threshold_card = StatCard("Break threshold")
        self.pending_card = StatCard("Pending tasks")
        self.breaks_card = StatCard("Break reminders today")
        for c in (self.score_card, self.threshold_card, self.pending_card, self.breaks_card):
            cards.addWidget(c)
        root.addLayout(cards)

        self.state_label = QLabel("")
        self.state_label.setStyleSheet("font-size: 14px; color: #333;")
        root.addWidget(self.state_label)

        panel = QFrame()
        panel.setObjectName("panel")
        pl = QVBoxLayout(panel)
        pl.setContentsMargins(18, 14, 18, 14)
        title = QLabel("Fatigue score - recent trend")
        title.setObjectName("panelTitle")
        pl.addWidget(title)

        pg.setConfigOptions(antialias=True)
        self.plot = pg.PlotWidget(axisItems={"bottom": pg.DateAxisItem()})
        self.plot.setBackground("w")
        self.plot.setYRange(0, 100, padding=0)
        self.plot.setMouseEnabled(False, False)
        self.plot.hideButtons()
        self.plot.setMenuEnabled(False)
        self.plot.showGrid(x=True, y=True, alpha=0.15)
        self.curve = self.plot.plot(
            pen=pg.mkPen(BLUE, width=2.5), fillLevel=0, brush=(21, 101, 192, 40)
        )
        self.threshold_line = pg.InfiniteLine(
            pos=settings.get("threshold"), angle=0,
            pen=pg.mkPen(RED, width=1.5, style=Qt.DashLine),
            label="break threshold", labelOpts={"position": 0.08, "color": RED},
        )
        self.plot.addItem(self.threshold_line)
        pl.addWidget(self.plot, 1)
        root.addWidget(panel, 1)

    def refresh(self):
        threshold = settings.get("threshold")
        score = fatigue_engine.fatigue_score
        history = list(fatigue_engine.fatigue_history)

        self.score_card.set_value(f"{score:.1f}", RED if score >= threshold else GREEN)
        self.threshold_card.set_value(str(threshold))
        try:
            tasks = task_manager.get_all_tasks()
            self.pending_card.set_value(str(sum(1 for t in tasks if not t[5])))
            self.breaks_card.set_value(str(db.count_breaks_today()))
        except Exception:
            pass

        if score >= threshold:
            state = "High fatigue - time for a break."
        elif score >= threshold * 0.5:
            state = "Active - you're working steadily."
        else:
            state = "Relaxed."
        if not settings.get("break_reminders_enabled"):
            state += "  (Break reminders are paused.)"
        self.state_label.setText(state)

        self.threshold_line.setValue(threshold)
        if history:
            xs = [datetime.fromisoformat(ts).timestamp() for ts, _ in history]
            ys = [s for _, s in history]
            self.curve.setData(xs, ys)
            # Always show a fixed 5-minute window, so the time axis reads as clock
            # times (HH:MM) even in the first seconds, when there are only a few points.
            now = datetime.now().timestamp()
            self.plot.setXRange(now - 300, now, padding=0)


# ------------------------------------------------------------------- Tasks
class TasksTab(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("page")
        self._last_rows = None
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(14)

        form_panel = QFrame()
        form_panel.setObjectName("panel")
        fl = QVBoxLayout(form_panel)
        fl.setContentsMargins(18, 14, 18, 14)
        t = QLabel("Add a task")
        t.setObjectName("panelTitle")
        fl.addWidget(t)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("e.g. Stretch")
        # Drop-down of common categories; editable so the user can still type their own.
        self.category_edit = QComboBox()
        self.category_edit.setEditable(True)
        self.category_edit.setInsertPolicy(QComboBox.NoInsert)
        self.category_edit.lineEdit().setPlaceholderText("Choose or type a category")
        self.load_categories()
        self.due_edit = DateTimeField()     # calendar + iOS-style alarm wheels (pickers.py)
        self.recurrence = QComboBox()
        for label, value in RECURRENCE_LABELS:
            self.recurrence.addItem(label, value)
        for w in (self.due_edit, self.recurrence, self.category_edit):
            w.setMinimumHeight(34)
        self.add_btn = QPushButton("Add task")
        self.add_btn.setObjectName("primary")
        self.add_btn.clicked.connect(self.add_task)
        self.title_edit.returnPressed.connect(self.add_task)

        for col, (text, widget) in enumerate([
            ("Title", self.title_edit), ("Category", self.category_edit),
            ("Due", self.due_edit), ("Repeats", self.recurrence),
        ]):
            lab = QLabel(text.upper())
            lab.setObjectName("cardTitle")
            grid.addWidget(lab, 0, col)
            grid.addWidget(widget, 1, col)
        grid.addWidget(self.add_btn, 1, 4)
        grid.setColumnStretch(0, 3)
        grid.setColumnStretch(1, 2)
        grid.setColumnStretch(2, 3)
        grid.setColumnStretch(3, 2)
        fl.addLayout(grid)
        self.feedback = QLabel("")
        fl.addWidget(self.feedback)
        root.addWidget(form_panel)

        table_panel = QFrame()
        table_panel.setObjectName("panel")
        tl = QVBoxLayout(table_panel)
        tl.setContentsMargins(18, 14, 18, 14)
        t2 = QLabel("Tasks")
        t2.setObjectName("panelTitle")
        tl.addWidget(t2)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Title", "Category", "Due", "Repeats", "Status", ""])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.setShowGrid(False)
        hh = self.table.horizontalHeader()
        hh.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        for c in (1, 2, 3, 4):
            hh.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        tl.addWidget(self.table, 1)
        self.empty_label = QLabel("No tasks yet. Add one above.")
        self.empty_label.setObjectName("hint")
        self.empty_label.setAlignment(Qt.AlignCenter)
        tl.addWidget(self.empty_label)
        root.addWidget(table_panel, 1)

        self.reset_due()
        self.refresh()

    def reset_due(self):
        self.due_edit.setDateTime(QDateTime.currentDateTime().addSecs(120))

    def load_categories(self):
        """Fill the drop-down with the common categories plus any the user has used before."""
        names = list(DEFAULT_CATEGORIES)
        try:
            with sqlite3.connect(paths.DB_PATH) as conn:
                for (c,) in conn.execute("SELECT DISTINCT category FROM tasks WHERE category IS NOT NULL AND category != ''"):
                    if c.strip().lower() not in [n.lower() for n in names]:
                        names.append(c.strip())
        except sqlite3.Error:
            pass
        self.category_edit.clear()
        self.category_edit.addItems(names)
        self.category_edit.setCurrentIndex(-1)
        self.category_edit.lineEdit().clear()

    def _say(self, text, ok):
        self.feedback.setText(text)
        self.feedback.setObjectName("ok" if ok else "err")
        self.feedback.style().unpolish(self.feedback)
        self.feedback.style().polish(self.feedback)

    def add_task(self):
        title = self.title_edit.text().strip()
        category = self.category_edit.currentText().strip()
        due = self.due_edit.dateTime().toPython().replace(second=0, microsecond=0)
        recurrence = self.recurrence.currentData()
        if not title:
            self._say("Please enter a title.", False)
            return
        if recurrence == "none" and due <= datetime.now():
            self._say("That time has already passed - choose a later time.", False)
            return
        try:
            task_manager.add_task(title, category, due.isoformat(timespec="seconds"), recurrence)
        except Exception as e:
            self._say(f"Could not add the task: {e}", False)
            return
        self.title_edit.clear()
        self.load_categories()
        self.recurrence.setCurrentIndex(0)
        self.reset_due()
        self._say(f"Added \"{title}\" - reminder set for {pretty_due(due.isoformat())}.", True)
        self.refresh()

    def complete(self, task_id):
        task_manager.mark_completed(task_id)
        self.refresh()

    def delete(self, task_id, title):
        answer = QMessageBox.question(self, "Delete task", f"Delete \"{title}\"?")
        if answer == QMessageBox.Yes:
            task_manager.delete_task(task_id)
            self.refresh()

    def refresh(self):
        try:
            rows = sorted(task_manager.get_all_tasks(), key=lambda r: (bool(r[5]), r[3] or ""))
        except Exception:
            return
        if rows == self._last_rows:
            return                      # nothing changed: keep the buttons stable
        self._last_rows = rows
        # Remove the old per-row button widgets explicitly so no ghosts remain.
        for r in range(self.table.rowCount()):
            old = self.table.cellWidget(r, 5)
            if old is not None:
                self.table.removeCellWidget(r, 5)
                old.hide()
                old.deleteLater()
        self.table.clearContents()
        self.table.setRowCount(len(rows))
        self.empty_label.setVisible(not rows)
        for r, (tid, title, category, due, recurrence, done) in enumerate(rows):
            values = [title, category or "-", pretty_due(due),
                      RECURRENCE_NAMES.get(recurrence, recurrence), "Done" if done else "Pending"]
            for c, text in enumerate(values):
                item = QTableWidgetItem(text)
                if done:
                    f = item.font()
                    f.setStrikeOut(True)
                    item.setFont(f)
                    item.setForeground(QColor("#aaaaaa"))
                self.table.setItem(r, c, item)

            box = QWidget()
            bl = QHBoxLayout(box)
            bl.setContentsMargins(4, 2, 4, 2)
            bl.setSpacing(6)
            if not done:
                b = QPushButton("Done")
                b.setObjectName("small")
                b.clicked.connect(lambda _=False, i=tid: self.complete(i))
                bl.addWidget(b)
            d = QPushButton("Delete")
            d.setObjectName("small")
            d.setProperty("class", "danger")
            d.setStyleSheet(f"color: {RED};")
            d.clicked.connect(lambda _=False, i=tid, t=title: self.delete(i, t))
            bl.addWidget(d)
            self.table.setCellWidget(r, 5, box)
            self.table.setRowHeight(r, 38)


# ---------------------------------------------------------------- Settings
class SettingsTab(QWidget):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("page")
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)

        panel = QFrame()
        panel.setObjectName("panel")
        pl = QVBoxLayout(panel)
        pl.setContentsMargins(22, 18, 22, 18)
        t = QLabel("Settings")
        t.setObjectName("panelTitle")
        pl.addWidget(t)

        form = QFormLayout()
        form.setVerticalSpacing(14)
        form.setHorizontalSpacing(24)
        form.setLabelAlignment(Qt.AlignLeft)

        self.enabled = QCheckBox("Remind me to take breaks")
        form.addRow("Break reminders", self.enabled)

        self.threshold = QSpinBox()
        self.threshold.setRange(*[int(v) for v in settings.LIMITS["threshold"]])
        form.addRow("Break threshold", self._with_hint(
            self.threshold, "A reminder is sent when the fatigue score reaches this value (0-100). Lower = more frequent."))

        self.sensitivity = QSpinBox()
        self.sensitivity.setRange(*[int(v) for v in settings.LIMITS["max_intensity"]])
        form.addRow("Activity sensitivity", self._with_hint(
            self.sensitivity, "Keystrokes + mouse events per 5 seconds that count as full effort. Lower = more sensitive."))

        self.alpha = QDoubleSpinBox()
        self.alpha.setRange(*settings.LIMITS["alpha"])
        self.alpha.setSingleStep(0.05)
        self.alpha.setDecimals(2)
        form.addRow("Smoothing factor", self._with_hint(
            self.alpha, "How strongly recent activity counts versus history (0.05-0.90). Higher reacts faster."))

        self.show_window = QCheckBox("Open the break window with each reminder")
        form.addRow("Break window", self.show_window)

        self.break_minutes = QSpinBox()
        self.break_minutes.setRange(*[int(v) for v in settings.LIMITS["break_minutes"]])
        self.break_minutes.setSuffix(" min")
        form.addRow("Break length", self._with_hint(self.break_minutes, "How long a break lasts when you press Start break."))

        self.snooze_minutes = QSpinBox()
        self.snooze_minutes.setRange(*[int(v) for v in settings.LIMITS["snooze_minutes"]])
        self.snooze_minutes.setSuffix(" min")
        form.addRow("Snooze length", self._with_hint(self.snooze_minutes, "How long Snooze waits before reminding you again."))

        self.startup = QCheckBox("Start with Windows")
        if not autostart.is_supported():
            self.startup.setEnabled(False)
            self.startup.setToolTip("Only available on Windows")
        form.addRow("Startup", self.startup)
        pl.addLayout(form)

        buttons = QHBoxLayout()
        self.save_btn = QPushButton("Save")
        self.save_btn.setObjectName("primary")
        self.save_btn.clicked.connect(self.save)
        self.defaults_btn = QPushButton("Restore defaults")
        self.defaults_btn.clicked.connect(self.restore_defaults)
        self.test_btn = QPushButton("Send test notification")
        self.test_btn.clicked.connect(self.send_test)
        for b in (self.save_btn, self.defaults_btn, self.test_btn):
            buttons.addWidget(b)
        buttons.addStretch(1)
        pl.addSpacing(10)
        pl.addLayout(buttons)
        self.feedback = QLabel("")
        pl.addWidget(self.feedback)
        pl.addStretch(1)
        root.addWidget(panel)
        root.addStretch(1)

        self.load_values()

    @staticmethod
    def _with_hint(widget, hint):
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(3)
        widget.setMaximumWidth(140)
        lay.addWidget(widget)
        h = QLabel(hint)
        h.setObjectName("hint")
        h.setWordWrap(True)
        lay.addWidget(h)
        return box

    def _say(self, text, ok=True):
        self.feedback.setText(text)
        self.feedback.setObjectName("ok" if ok else "err")
        self.feedback.style().unpolish(self.feedback)
        self.feedback.style().polish(self.feedback)

    def load_values(self):
        s = settings.all_settings()
        self.enabled.setChecked(s["break_reminders_enabled"])
        self.threshold.setValue(int(s["threshold"]))
        self.sensitivity.setValue(int(s["max_intensity"]))
        self.alpha.setValue(float(s["alpha"]))
        self.show_window.setChecked(s["show_break_window"])
        self.break_minutes.setValue(int(s["break_minutes"]))
        self.snooze_minutes.setValue(int(s["snooze_minutes"]))
        self.startup.setChecked(autostart.is_enabled() if autostart.is_supported() else s["start_with_windows"])

    def save(self):
        settings.update({
            "break_reminders_enabled": self.enabled.isChecked(),
            "threshold": self.threshold.value(),
            "max_intensity": self.sensitivity.value(),
            "alpha": self.alpha.value(),
            "show_break_window": self.show_window.isChecked(),
            "break_minutes": self.break_minutes.value(),
            "snooze_minutes": self.snooze_minutes.value(),
            "start_with_windows": self.startup.isChecked(),
        })
        if autostart.is_supported():
            if not autostart.set_enabled(self.startup.isChecked()):
                self._say("Saved, but Windows start-up could not be changed.", False)
                self.changed.emit()
                return
        self._say("Settings saved - they apply immediately.")
        self.changed.emit()

    def restore_defaults(self):
        settings.reset()
        self.load_values()
        if autostart.is_supported():
            autostart.set_enabled(False)
            self.startup.setChecked(False)
        self._say("Defaults restored.")
        self.changed.emit()

    def send_test(self):
        def _send():
            try:
                from notifier import send_break_reminder
                send_break_reminder()
            except Exception as e:
                print(f"[test notification] failed: {e}")
        threading.Thread(target=_send, daemon=True).start()
        self._say("Test notification sent.")



# ------------------------------------------------------------ Break window
BREAK_TIPS = [
    "20-20-20 rule: look at something 20 feet (6 m) away for 20 seconds.",
    "Stand up and walk around for a minute. Your back will thank you.",
    "Roll your shoulders backwards ten times, then stretch your neck gently side to side.",
    "Stretch your wrists: extend one arm, palm up, and gently pull the fingers back.",
    "Drink some water - hydration helps with focus and tired eyes.",
    "Look out of a window and let your eyes relax on something far away.",
    "Take five slow, deep breaths before you get back to work.",
    "Blink slowly several times - screens make us blink far less than normal.",
]


class BreakDialog(QDialog):
    """Shown when a reminder fires: take the break (with a countdown),
    snooze it, or skip it. The outcome is saved for the History tab."""

    def __init__(self, break_id, score):
        super().__init__(None, Qt.Dialog | Qt.WindowStaysOnTopHint | Qt.WindowCloseButtonHint)
        self.break_id = break_id
        self.state = "idle"             # idle -> counting -> done
        self.total = settings.get("break_minutes") * 60
        self.remaining = self.total
        self.setWindowTitle("Time for a break")
        self.setWindowIcon(app_icon())
        self.setModal(False)
        self.setFixedWidth(460)
        self.setStyleSheet(STYLE + "QDialog { background: #f4f6f8; }")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 22, 26, 22)
        lay.setSpacing(12)
        lay.setSizeConstraint(QLayout.SetMinimumSize)   # window grows/shrinks to fit its content
        head = QLabel("Time for a break")
        head.setStyleSheet("font-size: 22px; font-weight: 600; color: #1b1f23;")
        lay.addWidget(head)
        self.sub = QLabel(f"Your fatigue score reached {score:.0f}. A short rest now keeps you sharper later.")
        self.sub.setWordWrap(True)
        self.sub.setStyleSheet("color: #555;")
        lay.addWidget(self.sub)

        tip = QLabel(BREAK_TIPS[break_id % len(BREAK_TIPS)])
        tip.setWordWrap(True)
        tip.setStyleSheet("background: #e8f0fb; border-radius: 8px; padding: 12px; color: #0d47a1;")
        lay.addWidget(tip)

        self.clock = QLabel(self._fmt(self.total))
        self.clock.setAlignment(Qt.AlignCenter)
        self.clock.setStyleSheet("font-size: 52px; font-weight: 600; color: #1b1f23;")
        self.clock.hide()
        lay.addWidget(self.clock)
        self.hint = QLabel("")
        self.hint.setAlignment(Qt.AlignCenter)
        self.hint.setStyleSheet(f"color: {RED};")
        lay.addWidget(self.hint)

        row = QHBoxLayout()
        self.start_btn = QPushButton(f"Start {settings.get('break_minutes')}-minute break")
        self.start_btn.setObjectName("primary")
        self.start_btn.clicked.connect(self.start_break)
        self.snooze_btn = QPushButton(f"Snooze {settings.get('snooze_minutes')} min")
        self.snooze_btn.clicked.connect(self.snooze)
        self.skip_btn = QPushButton("Skip")
        self.skip_btn.clicked.connect(self.skip)
        for b in (self.start_btn, self.snooze_btn, self.skip_btn):
            row.addWidget(b)
        lay.addLayout(row)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)

    @staticmethod
    def _fmt(seconds):
        return f"{seconds // 60:02d}:{seconds % 60:02d}"

    def popup(self):
        self.show()
        self.raise_()
        self.activateWindow()

    def start_break(self):
        self.state = "counting"
        self.snooze_btn.hide()
        self.skip_btn.setText("Cancel break")
        self.start_btn.hide()
        self.clock.show()
        self.sub.setText("Step away from the keyboard and rest. The timer is running.")
        self.timer.start(1000)
        self.adjustSize()

    def _tick(self):
        self.remaining -= 1
        self.clock.setText(self._fmt(max(self.remaining, 0)))
        row = fatigue_engine.get_latest_activity()
        active = bool(row) and row[2] == 0 and (row[0] + row[1]) > 0
        self.hint.setText("Activity detected - try to step away from the keyboard." if active else "")
        if self.remaining <= 0:
            self._complete()

    def _complete(self):
        self.timer.stop()
        self.state = "done"
        db.set_break_outcome(self.break_id, "taken", self.total)
        fatigue_engine.reset_score()
        self.clock.setText("Done")
        self.hint.setText("")
        self.sub.setText("Break complete - welcome back! Your fatigue score has been reset.")
        self.skip_btn.setText("Close")

    def snooze(self):
        db.add_snooze(self.break_id)
        self.state = "done"
        self.hide()
        QTimer.singleShot(settings.get("snooze_minutes") * 60 * 1000, self._come_back)

    def _come_back(self):
        # Reappear after the snooze, unless the user already dealt with it.
        self.state = "idle"
        self.popup()

    def skip(self):
        if self.state == "done":
            self.accept()
            return
        self.timer.stop()
        db.set_break_outcome(self.break_id, "skipped")
        self.state = "done"
        self.accept()

    def closeEvent(self, event):
        if self.state in ("idle", "counting"):
            self.timer.stop()
            db.set_break_outcome(self.break_id, "skipped")
            self.state = "done"
        event.accept()


class BreakBridge(QObject):
    """Carries 'a reminder fired' from the engine thread to the GUI thread."""
    due = Signal(int, float)


# ------------------------------------------------------------------ History
COLORS = {"taken": "#2e7d32", "snoozed": "#f9a825", "skipped": "#c62828", "ignored": "#9e9e9e"}
OUTCOME_TEXT = {"taken": "Break taken", "snoozed": "Snoozed", "skipped": "Skipped",
                "ignored": "No response", "pending": "No response"}


def _hm(minutes):
    minutes = int(round(minutes))
    return f"{minutes // 60}h {minutes % 60:02d}m" if minutes >= 60 else f"{minutes}m"


class HistoryTab(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("page")
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(14)

        top = QHBoxLayout()
        self.range = QComboBox()
        self.range.addItem("Last 7 days", 7)
        self.range.addItem("Last 30 days", 30)
        self.range.currentIndexChanged.connect(self.refresh)
        self.range.setMinimumHeight(32)
        top.addWidget(self.range)
        top.addStretch(1)
        export = QPushButton("Export data (CSV)")
        export.clicked.connect(self.export)
        top.addWidget(export)
        root.addLayout(top)

        cards = QHBoxLayout()
        cards.setSpacing(14)
        self.c_reminders = StatCard("Break reminders")
        self.c_taken = StatCard("Breaks taken")
        self.c_fatigue = StatCard("Average fatigue")
        self.c_active = StatCard("Active time")
        for c in (self.c_reminders, self.c_taken, self.c_fatigue, self.c_active):
            cards.addWidget(c)
        root.addLayout(cards)

        charts = QHBoxLayout()
        charts.setSpacing(14)
        self.break_plot, bp = self._chart_panel("Break reminders per day")
        self.activity_plot, ap = self._chart_panel("Active vs idle time per day (minutes)")
        charts.addWidget(bp)
        charts.addWidget(ap)
        root.addLayout(charts, 3)

        self.legend = QLabel("")
        self.legend.setObjectName("hint")
        root.addWidget(self.legend)

        panel = QFrame()
        panel.setObjectName("panel")
        pl = QVBoxLayout(panel)
        pl.setContentsMargins(18, 12, 18, 12)
        t = QLabel("Recent reminders")
        t.setObjectName("panelTitle")
        pl.addWidget(t)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["When", "Fatigue score", "Result", "Snoozes"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.setShowGrid(False)
        hh = self.table.horizontalHeader()
        hh.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        hh.setSectionResizeMode(QHeaderView.Stretch)
        pl.addWidget(self.table)
        root.addWidget(panel, 2)

    def _chart_panel(self, title):
        panel = QFrame()
        panel.setObjectName("panel")
        pl = QVBoxLayout(panel)
        pl.setContentsMargins(16, 12, 16, 12)
        t = QLabel(title)
        t.setObjectName("panelTitle")
        pl.addWidget(t)
        plot = pg.PlotWidget()
        plot.setBackground("w")
        plot.setMouseEnabled(False, False)
        plot.hideButtons()
        plot.setMenuEnabled(False)
        plot.showGrid(y=True, alpha=0.15)
        pl.addWidget(plot)
        return plot, panel

    @staticmethod
    def _set_day_ticks(plot, days):
        labels = [datetime.fromisoformat(d).strftime("%d %b") for d in days]
        step = 1 if len(labels) <= 7 else 5
        ticks = [(i, labels[i]) for i in range(0, len(labels), step)]
        plot.getAxis("bottom").setTicks([ticks])
        plot.setXRange(-0.7, len(labels) - 0.3, padding=0)

    def refresh(self):
        days = self.range.currentData()
        try:
            s = analytics.summary(days)
            breaks = analytics.breaks_per_day(days)
            activity = analytics.activity_per_day(days)
            recent = analytics.recent_breaks(10)
        except Exception:
            return

        self.c_reminders.set_value(str(s["reminders"]))
        if s["compliance"] is None:
            self.c_taken.set_value("-")
        else:
            self.c_taken.set_value(f"{s['taken']}  ({s['compliance']:.0f}%)",
                                   GREEN if s["compliance"] >= 50 else RED)
        self.c_fatigue.set_value("-" if s["avg_fatigue"] is None else f"{s['avg_fatigue']:.0f}")
        self.c_active.set_value(_hm(s["active_minutes"]))

        day_names = [d for d, _ in breaks]
        # --- reminders per day, stacked by outcome
        self.break_plot.clear()
        base = [0] * len(breaks)
        for outcome in analytics.OUTCOMES:
            heights = [counts[outcome] for _, counts in breaks]
            self.break_plot.addItem(pg.BarGraphItem(
                x=list(range(len(breaks))), height=heights, y0=base, width=0.6, brush=COLORS[outcome]))
            base = [b + h for b, h in zip(base, heights)]
        self._set_day_ticks(self.break_plot, day_names)
        self.break_plot.setYRange(0, max(max(base), 3) * 1.15, padding=0)

        # --- active vs idle minutes per day
        self.activity_plot.clear()
        act = [a for _, a, _ in activity]
        idle = [i for _, _, i in activity]
        n = list(range(len(activity)))
        self.activity_plot.addItem(pg.BarGraphItem(x=n, height=act, width=0.6, brush=BLUE))
        self.activity_plot.addItem(pg.BarGraphItem(x=n, y0=act, height=idle, width=0.6, brush="#b8c4d0"))
        self._set_day_ticks(self.activity_plot, day_names)
        self.activity_plot.setYRange(0, max(max(a + i for a, i in zip(act, idle)), 10) * 1.15, padding=0)

        self.legend.setText(
            "<span style='color:%s'>&#9632;</span> taken &nbsp; <span style='color:%s'>&#9632;</span> snoozed &nbsp; "
            "<span style='color:%s'>&#9632;</span> skipped &nbsp; <span style='color:%s'>&#9632;</span> no response"
            " &nbsp;&nbsp;|&nbsp;&nbsp; <span style='color:%s'>&#9632;</span> active &nbsp; "
            "<span style='color:#b8c4d0'>&#9632;</span> idle" % (
                COLORS["taken"], COLORS["snoozed"], COLORS["skipped"], COLORS["ignored"], BLUE))

        self.table.setRowCount(len(recent))
        for r, (ts, score, outcome, snoozes) in enumerate(recent):
            when = datetime.fromisoformat(ts).strftime("%d %b, %I:%M %p")
            vals = [when, f"{score:.0f}", OUTCOME_TEXT.get(outcome, outcome), str(snoozes or 0)]
            for c, v in enumerate(vals):
                self.table.setItem(r, c, QTableWidgetItem(v))
            self.table.setRowHeight(r, 28)

    def export(self):
        folder = QFileDialog.getExistingDirectory(self, "Choose a folder for the CSV files")
        if not folder:
            return
        try:
            files = analytics.export_csv(folder)
        except Exception as e:
            QMessageBox.warning(self, "Export failed", str(e))
            return
        QMessageBox.information(self, "Export complete",
                                "Saved:\n" + "\n".join(os.path.basename(f) for f in files) + f"\n\nin {folder}")


PRIVACY_POINTS = [
    ("What it counts", "How many keys you press and how many mouse actions you make every few seconds - only the numbers."),
    ("What it never records", "Which keys you press, what you type, passwords, screenshots, or which apps and websites you use."),
    ("Where your data stays", "Everything is saved in a small database on this computer. Nothing is sent over the internet."),
    ("You are in control", "You can pause reminders from the tray icon, change every setting, export your data to CSV, and delete your tasks at any time."),
]


class WelcomeDialog(QDialog):
    """Shown once on first run: what the app does and, above all, what it does not record."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Welcome")
        self.setStyleSheet(STYLE + "QDialog { background: #f4f6f8; }")
        self.setFixedWidth(500)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 24, 26, 22)
        lay.setSpacing(12)
        head = QLabel("Welcome to " + paths.APP_TITLE)
        head.setWordWrap(True)
        head.setStyleSheet("font-size: 20px; font-weight: 600; color: #1b1f23;")
        lay.addWidget(head)
        intro = QLabel("This app watches how busy you are on the computer and reminds you to rest "
                       "before you get tired, instead of on a fixed timer. It can also remind you of your tasks.")
        intro.setWordWrap(True)
        intro.setStyleSheet("color: #444;")
        lay.addWidget(intro)
        for title, body in PRIVACY_POINTS:
            box = QLabel(f"<b>{title}</b><br>{body}")
            box.setWordWrap(True)
            box.setStyleSheet("background: #ffffff; border: 1px solid #e3e7ec; border-radius: 10px; padding: 10px 12px; color: #1b1f23;")
            lay.addWidget(box)
        btn = QPushButton("Got it, let's start")
        btn.setObjectName("primary")
        btn.setMinimumHeight(38)
        btn.clicked.connect(self.accept)
        lay.addSpacing(4)
        lay.addWidget(btn)


class AboutTab(QWidget):
    def __init__(self):
        super().__init__()
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        panel = QFrame()
        panel.setObjectName("panel")
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(22, 18, 22, 18)
        lay.setSpacing(10)

        title = QLabel(paths.APP_TITLE)
        title.setObjectName("panelTitle")
        lay.addWidget(title)
        ver = QLabel(f"Version {paths.APP_VERSION}  -  a final year project, Department of Mathematics and Computer Science")
        ver.setStyleSheet("color: #666;")
        ver.setWordWrap(True)
        lay.addWidget(ver)

        how = QLabel("<b>How it works</b><br>"
                     "Every 5 seconds the app counts your keystrokes and mouse actions and turns them into a fatigue score "
                     "(an exponential moving average, so the score rises with sustained work and falls as you rest). "
                     "When the score reaches your threshold, you get a break reminder. "
                     "Tasks you add are scheduled and notify you at their due time, once or on a repeat.")
        how.setWordWrap(True)
        lay.addWidget(how)

        priv = QLabel("<b>Your privacy</b><br>" + "<br>".join(f"&bull; {t}: {b}" for t, b in PRIVACY_POINTS))
        priv.setWordWrap(True)
        lay.addWidget(priv)

        where = QLabel(f"<b>Where your data is saved</b><br>{paths.DATA_DIR}")
        where.setWordWrap(True)
        where.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(where)

        row = QHBoxLayout()
        open_btn = QPushButton("Open data folder")
        open_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(paths.DATA_DIR)))
        row.addWidget(open_btn)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addStretch(1)
        root.addWidget(panel)
        root.addStretch(1)


# ------------------------------------------------------------- Main window
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(paths.APP_TITLE)
        self.setWindowIcon(app_icon())
        self.resize(980, 720)
        self.setStyleSheet(STYLE)
        self._really_quit = False
        self._tray_hint_shown = False

        self.dashboard = DashboardTab()
        self.tasks = TasksTab()
        self.history = HistoryTab()
        self.settings_tab = SettingsTab()
        self.about = AboutTab()
        self.tabs = QTabWidget()
        self.tabs.addTab(self.dashboard, "Dashboard")
        self.tabs.addTab(self.tasks, "Tasks")
        self.tabs.addTab(self.history, "History")
        self.tabs.addTab(self.settings_tab, "Settings")
        self.tabs.addTab(self.about, "About")
        self.tabs.currentChanged.connect(lambda _: self.history.refresh() if self.tabs.currentWidget() is self.history else None)

        # The engine runs in its own thread; this bridge hands "reminder fired"
        # over to the GUI thread safely.
        self.break_dialog = None
        self.bridge = BreakBridge()
        self.bridge.due.connect(self.on_break_due)
        fatigue_engine.add_break_listener(lambda break_id, score: self.bridge.due.emit(break_id, score))
        self.setCentralWidget(self.tabs)

        self._build_tray()
        self.settings_tab.changed.connect(self._sync_tray_toggle)

        self._tick = 0
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(1000)
        self.refresh()

    def _build_tray(self):
        self.tray = QSystemTrayIcon(app_icon(), self)
        menu = QMenu()
        open_act = QAction("Open dashboard", self)
        open_act.triggered.connect(self.show_window)
        self.pause_act = QAction("Break reminders on", self, checkable=True)
        self.pause_act.setChecked(settings.get("break_reminders_enabled"))
        self.pause_act.toggled.connect(self._toggle_reminders)
        quit_act = QAction("Quit", self)
        quit_act.triggered.connect(self.quit_app)
        menu.addAction(open_act)
        menu.addAction(self.pause_act)
        menu.addSeparator()
        menu.addAction(quit_act)
        self._tray_menu = menu
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(
            lambda reason: self.show_window() if reason in (
                QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick) else None)
        self.tray.setToolTip(paths.APP_TITLE)
        self.tray.show()

    def show_welcome_once(self):
        """First run only: show the privacy note, then remember it was seen."""
        if settings.get("welcomed"):
            return
        WelcomeDialog(self).exec()
        settings.update({"welcomed": True})

    def on_break_due(self, break_id, score):
        if not settings.get("show_break_window"):
            return
        if self.break_dialog is not None:
            self.break_dialog.state = "done"     # unanswered: the database already marked it 'ignored'
            self.break_dialog.close()
        self.break_dialog = BreakDialog(break_id, score)
        self.break_dialog.popup()

    def _toggle_reminders(self, on):
        settings.update({"break_reminders_enabled": on})
        self.settings_tab.load_values()
        self.dashboard.refresh()

    def _sync_tray_toggle(self):
        self.pause_act.blockSignals(True)
        self.pause_act.setChecked(settings.get("break_reminders_enabled"))
        self.pause_act.blockSignals(False)
        self.dashboard.refresh()

    def refresh(self):
        self._tick += 1
        self.dashboard.refresh()
        if self._tick % 2 == 0:
            self.tasks.refresh()
        if self._tick % 10 == 0 and self.tabs.currentWidget() is self.history:
            self.history.refresh()
        score = fatigue_engine.fatigue_score
        self.tray.setToolTip(f"{paths.APP_TITLE} - fatigue {score:.0f}/{settings.get('threshold')}")

    def show_window(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def quit_app(self):
        self._really_quit = True
        try:
            task_manager.scheduler.shutdown(wait=False)
        except Exception:
            pass
        self.tray.hide()
        QApplication.quit()

    def closeEvent(self, event):
        if self._really_quit or not self.tray.isVisible():
            event.accept()
            return
        event.ignore()
        self.hide()
        if not self._tray_hint_shown:
            self._tray_hint_shown = True
            self.tray.showMessage(
                paths.APP_TITLE,
                "Still running in the system tray. Right-click the icon to quit.",
                QSystemTrayIcon.Information, 4000)
