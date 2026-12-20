"""The desktop interface: Dashboard, Tasks and Settings tabs plus a
system-tray icon. It talks to the backend modules directly (no files or
network in between)."""
import threading
from datetime import datetime

import pyqtgraph as pg
from PySide6.QtCore import Qt, QTimer, QDateTime, Signal
from PySide6.QtGui import QAction, QFont, QIcon, QColor
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDateTimeEdit, QDoubleSpinBox, QFormLayout,
    QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow,
    QMenu, QMessageBox, QPushButton, QSpinBox, QSystemTrayIcon, QTableWidget,
    QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget, QAbstractItemView,
)

import autostart
import db
import fatigue_engine
import paths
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
        self.category_edit = QLineEdit()
        self.category_edit.setPlaceholderText("e.g. health")
        self.due_edit = QDateTimeEdit()
        self.due_edit.setCalendarPopup(True)
        self.due_edit.setDisplayFormat("dd MMM yyyy,  hh:mm AP")
        self.recurrence = QComboBox()
        for label, value in RECURRENCE_LABELS:
            self.recurrence.addItem(label, value)
        for w in (self.due_edit, self.recurrence):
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

    def _say(self, text, ok):
        self.feedback.setText(text)
        self.feedback.setObjectName("ok" if ok else "err")
        self.feedback.style().unpolish(self.feedback)
        self.feedback.style().polish(self.feedback)

    def add_task(self):
        title = self.title_edit.text().strip()
        category = self.category_edit.text().strip()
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
        self.category_edit.clear()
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
        self.startup.setChecked(autostart.is_enabled() if autostart.is_supported() else s["start_with_windows"])

    def save(self):
        settings.update({
            "break_reminders_enabled": self.enabled.isChecked(),
            "threshold": self.threshold.value(),
            "max_intensity": self.sensitivity.value(),
            "alpha": self.alpha.value(),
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
        self.settings_tab = SettingsTab()
        self.tabs = QTabWidget()
        self.tabs.addTab(self.dashboard, "Dashboard")
        self.tabs.addTab(self.tasks, "Tasks")
        self.tabs.addTab(self.settings_tab, "Settings")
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
