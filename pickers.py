"""Modern date/time picker: a calendar plus iOS-style alarm wheels.

DateTimeField mimics the small part of QDateTimeEdit the app uses
(dateTime / setDateTime), so it can replace it directly.
"""
from PySide6.QtCore import QDate, QDateTime, QPoint, QPropertyAnimation, QRectF, QEasingCurve, Qt, QTime, Signal, Property
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QCalendarWidget, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget,
)

ACCENT = "#1565c0"


class WheelPicker(QWidget):
    """A vertical scroll wheel (like the iOS alarm picker). Items loop if wrap=True."""
    changed = Signal(int)

    ROW = 40
    VISIBLE = 5

    def __init__(self, items, wrap=True, width=70, parent=None):
        super().__init__(parent)
        self._items = list(items)
        self._wrap = wrap
        self._pos = 0.0                    # fractional index currently at the centre
        self._drag_y = None
        self._drag_pos = 0.0
        self.setFixedSize(width, self.ROW * self.VISIBLE)
        self.setCursor(Qt.OpenHandCursor)
        self._anim = QPropertyAnimation(self, b"position", self)
        self._anim.setDuration(160)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.finished.connect(self._emit)

    # animated property -------------------------------------------------
    def _get_pos(self):
        return self._pos

    def _set_pos(self, v):
        self._pos = v
        self.update()

    position = Property(float, _get_pos, _set_pos)

    # api ----------------------------------------------------------------
    def index(self):
        return int(round(self._pos)) % len(self._items) if self._wrap else max(0, min(len(self._items) - 1, int(round(self._pos))))

    def setIndex(self, i, animate=False):
        i = i % len(self._items) if self._wrap else max(0, min(len(self._items) - 1, i))
        self._anim.stop()
        if animate:
            # take the shortest path around the loop
            cur = int(round(self._pos))
            n = len(self._items)
            if self._wrap:
                delta = ((i - cur + n // 2) % n) - n // 2
                target = cur + delta
            else:
                target = i
            self._anim.setStartValue(self._pos)
            self._anim.setEndValue(float(target))
            self._anim.start()
        else:
            self._pos = float(i)
            self.update()

    def text(self):
        return self._items[self.index()]

    def _emit(self):
        n = len(self._items)
        if self._wrap:
            self._pos = float(int(round(self._pos)) % n)
        self.changed.emit(self.index())

    def _snap(self):
        self.setIndex(int(round(self._pos)), animate=True)

    # input ----------------------------------------------------------------
    def wheelEvent(self, e):
        step = -1 if e.angleDelta().y() > 0 else 1
        # build on where the wheel is heading, so fast scrolling adds up
        base = int(round(self._anim.endValue())) if self._anim.state() == QPropertyAnimation.Running else int(round(self._pos))
        self.setIndex(base + step, animate=True)
        e.accept()

    def mousePressEvent(self, e):
        self._anim.stop()
        self._drag_y = e.position().y()
        self._drag_pos = self._pos
        self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, e):
        if self._drag_y is None:
            return
        self._pos = self._drag_pos - (e.position().y() - self._drag_y) / self.ROW
        if not self._wrap:
            self._pos = max(0.0, min(len(self._items) - 1.0, self._pos))
        self.update()

    def mouseReleaseEvent(self, e):
        if self._drag_y is None:
            return
        moved = abs(e.position().y() - self._drag_y)
        self._drag_y = None
        self.setCursor(Qt.OpenHandCursor)
        if moved < 5:                      # a click: jump to the row that was clicked
            offset = round((e.position().y() - self.height() / 2) / self.ROW)
            self.setIndex(int(round(self._pos)) + offset, animate=True)
        else:
            self._snap()

    # paint ----------------------------------------------------------------
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        # selection band
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#eef3fb"))
        p.drawRoundedRect(QRectF(2, h / 2 - self.ROW / 2, w - 4, self.ROW), 10, 10)

        n = len(self._items)
        base = int(self._pos // 1)
        for k in range(-3, 5):
            i = base + k
            if not self._wrap and not (0 <= i < n):
                continue
            offset = i - self._pos                         # rows away from centre
            dist = abs(offset)
            if dist > 2.6:
                continue
            f = QFont(self.font())
            f.setPixelSize(int(26 - min(dist, 2) * 4))
            f.setWeight(QFont.DemiBold if dist < 0.5 else QFont.Normal)
            p.setFont(f)
            alpha = max(0.0, 1.0 - dist * 0.38)
            col = QColor("#1b1f23") if dist < 0.5 else QColor("#6b7280")
            col.setAlphaF(alpha)
            p.setPen(col)
            cy = h / 2 + offset * self.ROW
            p.drawText(QRectF(0, cy - self.ROW / 2, w, self.ROW), Qt.AlignCenter, self._items[i % n])


class TimeWheels(QWidget):
    """Hour : minute  AM/PM wheels."""
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.hour = WheelPicker([f"{h}" for h in range(1, 13)], wrap=True, width=64)
        self.minute = WheelPicker([f"{m:02d}" for m in range(60)], wrap=True, width=64)
        self.ampm = WheelPicker(["AM", "PM"], wrap=False, width=64)
        colon = QLabel(":")
        colon.setStyleSheet("font-size: 28px; font-weight: 600; color: #1b1f23;")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        lay.addStretch(1)
        lay.addWidget(self.hour)
        lay.addWidget(colon)
        lay.addWidget(self.minute)
        lay.addSpacing(10)
        lay.addWidget(self.ampm)
        lay.addStretch(1)
        for w in (self.hour, self.minute, self.ampm):
            w.changed.connect(lambda _=None: self.changed.emit())

    def time(self):
        h = self.hour.index() + 1                  # 1..12
        h = h % 12 + (12 if self.ampm.index() == 1 else 0)
        return QTime(h, self.minute.index())

    def setTime(self, t, animate=False):
        h12 = t.hour() % 12 or 12
        self.hour.setIndex(h12 - 1, animate)
        self.minute.setIndex(t.minute(), animate)
        self.ampm.setIndex(1 if t.hour() >= 12 else 0, animate)


class ModernCalendar(QCalendarWidget):
    """Calendar with a clean flat look: round selected day, accent today, no week numbers."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setGridVisible(False)
        self.setVerticalHeaderFormat(QCalendarWidget.NoVerticalHeader)
        self.setHorizontalHeaderFormat(QCalendarWidget.ShortDayNames)
        self.setFirstDayOfWeek(Qt.Monday)
        self.setNavigationBarVisible(True)
        self.setMinimumDate(QDate.currentDate())
        self.setStyleSheet(f"""
            QCalendarWidget QWidget {{ background: #ffffff; color: #1b1f23; }}
            QCalendarWidget QToolButton {{
                background: transparent; color: #1b1f23; font-size: 15px; font-weight: 600;
                border: none; border-radius: 8px; padding: 6px 10px; }}
            QCalendarWidget QToolButton:hover {{ background: #eef3fb; }}
            QCalendarWidget QToolButton::menu-indicator {{ image: none; }}
            QCalendarWidget QMenu {{ background: #fff; color: #1b1f23; }}
            QCalendarWidget QSpinBox {{ background: #fff; color: #1b1f23; border: none; font-size: 15px; font-weight: 600; }}
            QCalendarWidget QAbstractItemView:enabled {{
                font-size: 14px; background: #ffffff; color: #1b1f23;
                selection-background-color: transparent; selection-color: #1b1f23; outline: 0; }}
            QCalendarWidget QHeaderView::section {{ background: #ffffff; border: none; color: #6b7280; font-weight: 600; padding: 4px 0; }}
            QCalendarWidget QAbstractItemView:disabled {{ color: #c3c8cf; }}
        """)
        # plain-text arrows for month navigation (icons don't survive the flat styling)
        from PySide6.QtGui import QIcon
        from PySide6.QtWidgets import QToolButton
        for name, glyph in (("qt_calendar_prevmonth", "‹"), ("qt_calendar_nextmonth", "›")):
            b = self.findChild(QToolButton, name)
            if b:
                b.setIcon(QIcon())
                b.setText(glyph)
                b.setToolButtonStyle(Qt.ToolButtonTextOnly)
                b.setStyleSheet("font-size: 22px; font-weight: 600; min-width: 30px;")
        from PySide6.QtGui import QTextCharFormat
        hdr = QTextCharFormat()
        hdr.setForeground(QColor("#6b7280"))
        hdr.setFontWeight(QFont.DemiBold)
        hdr.setBackground(QColor('#ffffff'))
        for d in range(1, 8):
            self.setWeekdayTextFormat(Qt.DayOfWeek(d), hdr)

    def paintCell(self, painter, rect, date):
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        selected = date == self.selectedDate()
        today = date == QDate.currentDate()
        other = date.month() != self.monthShown()
        disabled = date < self.minimumDate()
        side = min(rect.width(), rect.height()) - 6
        circle = QRectF(rect.center().x() - side / 2, rect.center().y() - side / 2, side, side)
        if selected:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(ACCENT))
            painter.drawEllipse(circle)
            painter.setPen(QColor("#ffffff"))
        else:
            if today:
                painter.setPen(QPen(QColor(ACCENT), 1.6))
                painter.setBrush(Qt.NoBrush)
                painter.drawEllipse(circle)
            painter.setPen(QColor("#c3c8cf") if (disabled or other) else (QColor(ACCENT) if today else QColor("#1b1f23")))
        f = QFont(painter.font())
        f.setPixelSize(14)
        f.setWeight(QFont.DemiBold if (selected or today) else QFont.Normal)
        painter.setFont(f)
        painter.drawText(rect, Qt.AlignCenter, str(date.day()))
        painter.restore()


class DateTimePopup(QFrame):
    """Floating panel: calendar on top, alarm wheels below, Done button."""
    accepted = Signal(QDateTime)

    def __init__(self, initial, parent=None):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setStyleSheet("DateTimePopup { background: #ffffff; border: 1px solid #d5dae1; border-radius: 14px; }"
                           "QLabel { background: transparent; }")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)

        self.calendar = ModernCalendar()
        self.calendar.setSelectedDate(initial.date())
        self.calendar.setMinimumSize(320, 230)
        lay.addWidget(self.calendar)

        sep = QFrame()
        sep.setFixedHeight(1)
        sep.setStyleSheet("background: #eceff3;")
        lay.addWidget(sep)

        cap = QLabel("TIME")
        cap.setStyleSheet("color: #6b7280; font-size: 11px; font-weight: 600; letter-spacing: 1px;")
        lay.addWidget(cap)

        self.wheels = TimeWheels()
        self.wheels.setTime(initial.time())
        lay.addWidget(self.wheels)

        self.summary = QLabel()
        self.summary.setAlignment(Qt.AlignCenter)
        self.summary.setStyleSheet("color: #374151; font-size: 13px;")
        lay.addWidget(self.summary)

        btn_row = QHBoxLayout()
        now_btn = QPushButton("Now + 2 min")
        done = QPushButton("Done")
        done.setDefault(True)
        for b in (now_btn, done):
            b.setMinimumHeight(36)
            b.setCursor(Qt.PointingHandCursor)
        now_btn.setStyleSheet("QPushButton { background: #f3f5f8; border: none; border-radius: 10px; padding: 0 14px; color: #1b1f23; }"
                              "QPushButton:hover { background: #e7ebf1; }")
        done.setStyleSheet(f"QPushButton {{ background: {ACCENT}; border: none; border-radius: 10px; padding: 0 22px; color: white; font-weight: 600; }}"
                           "QPushButton:hover { background: #0d47a1; }")
        btn_row.addWidget(now_btn)
        btn_row.addStretch(1)
        btn_row.addWidget(done)
        lay.addLayout(btn_row)

        self.calendar.selectionChanged.connect(self._update_summary)
        self.wheels.changed.connect(self._update_summary)
        now_btn.clicked.connect(self._now)
        done.clicked.connect(self._finish)
        self._update_summary()

    def value(self):
        return QDateTime(self.calendar.selectedDate(), self.wheels.time())

    def _update_summary(self):
        self.summary.setText(self.value().toString("dddd, d MMMM yyyy  ·  h:mm AP"))

    def _now(self):
        n = QDateTime.currentDateTime().addSecs(120)
        self.calendar.setSelectedDate(n.date())
        self.calendar.setCurrentPage(n.date().year(), n.date().month())
        self.wheels.setTime(n.time(), animate=True)

    def _finish(self):
        self.accepted.emit(self.value())
        self.close()


class DateTimeField(QPushButton):
    """Looks like an input; click to open the calendar + alarm-wheel popup."""
    dateTimeChanged = Signal(QDateTime)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._dt = QDateTime.currentDateTime()
        self._popup = None
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet("""
            QPushButton { text-align: left; padding: 0 12px; background: #ffffff;
                          border: 1px solid #d5dae1; border-radius: 8px; color: #1b1f23; }
            QPushButton:hover { border-color: #1565c0; }
        """)
        self.clicked.connect(self.open_popup)
        self._refresh()

    def dateTime(self):
        return self._dt

    def setDateTime(self, dt):
        self._dt = dt
        self._refresh()
        self.dateTimeChanged.emit(dt)

    def _refresh(self):
        self.setText("🗓  " + self._dt.toString("ddd, d MMM yyyy   ·   h:mm AP"))

    def open_popup(self):
        self._popup = DateTimePopup(self._dt, self)
        self._popup.accepted.connect(self.setDateTime)
        self._popup.adjustSize()
        pos = self.mapToGlobal(QPoint(0, self.height() + 4))
        self._popup.move(pos)
        self._popup.show()
