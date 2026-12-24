import re
from bisect import bisect_right
from math import exp

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QFontMetricsF, QPainter, QTextLayout, QTextOption
from PySide6.QtWidgets import QToolTip, QWidget

from ui.styles import THEMES


def page_starts(text, font, width, height):
    metrics = QFontMetricsF(font)
    capacity = max(1, int((height - 10) / (metrics.height() + 1)))
    options = QTextOption()
    options.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
    offsets = [0]
    lines = pos = 0
    for paragraph in text.split("\n"):
        layout = QTextLayout(paragraph, font)
        layout.setTextOption(options)
        layout.beginLayout()
        while True:
            line = layout.createLine()
            if not line.isValid():
                break
            line.setLineWidth(max(10, width - 3))
            if lines >= capacity:
                at = line.textStart()
                if not paragraph.isascii() and len(paragraph.encode("utf-16-le")) != len(paragraph) * 2:
                    at = len(paragraph.encode("utf-16-le")[: 2 * at].decode("utf-16-le", "ignore"))
                if paragraph.strip():
                    offsets.append(pos + at)
                    lines = 0
            lines += 1
        layout.endLayout()
        pos += len(paragraph) + 1
    return offsets


def headings(parts, first):
    pattern = re.compile(
        r"^(?:аннотация|эпилог|пролог|предисловие|введение|заключение|[IVXLCDM]{1,8}|\d{1,3}|(?:глава|часть|книга|chapter|part) [^\n]{1,65})$",
        re.I,
    )
    found = False
    parent = ""
    for i in range(first, len(parts)):
        for match in re.finditer(r"[^\n]+", parts[i]):
            title = match.group().strip()
            if not pattern.fullmatch(title):
                continue
            if title.lower().startswith(("часть ", "книга ", "part ", "эпилог")):
                parent = title
            elif re.fullmatch(r"[IVXLCDM]+|\d+", title, re.I):
                title = (parent + " · " if parent else "") + "Глава " + title
            found = True
            yield i, match.start(), title
    if not found:
        yield first, 0, "Начало книги"


class MarkMotion:
    def __init__(self, widget):
        self.timer = QTimer(widget, interval=16)
        self.timer.timeout.connect(self.tick)
        self.widget = widget
        self.values = {}
        self.target = {}

    def focus(self, index):
        self.target = (
            {}
            if index is None
            else {i: exp(-(((i - index) / 1.85) ** 2)) for i in range(round(index) - 4, round(index) + 5)}
        )
        self.timer.start()

    def tick(self):
        moving = False
        for i in self.values.keys() | self.target.keys():
            end = self.target.get(i, 0)
            current = self.values.get(i, 0)
            if abs(end - current) > 0.01:
                self.values[i] = current + 0.28 * (end - current)
                moving = True
            elif end:
                self.values[i] = end
            else:
                self.values.pop(i, None)
        self.widget.update()
        if not moving:
            self.timer.stop()


class ChapterRail(QWidget):
    def __init__(self, reader):
        super().__init__()
        self.reader = reader
        self.setFixedHeight(38)
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self.motion = MarkMotion(self)

    def markers(self):
        r = self.reader
        marks = [(page, title, None) for page, title in r.chapters]
        marks.extend((r.page_for(s, o), "Закладка · " + q[:65], (s, o, q)) for s, o, q in r.bookmarks)
        return sorted(marks, key=lambda m: m[0])

    def spacing(self, n):
        step = min(23, self.width() / max(1, n))
        return (self.width() - step * n) / 2, step

    def locate(self, event):
        marks = self.markers()
        left, step = self.spacing(len(marks))
        n = int((event.position().x() - left) // step)
        if 0 <= n < len(marks):
            return n, marks[n]
        return None, None

    def mouseMoveEvent(self, event):
        _, mark = self.locate(event)
        left, step = self.spacing(len(self.markers()))
        self.motion.focus((event.position().x() - left) / step - 0.5 if mark else None)
        if mark:
            QToolTip.showText(event.globalPosition().toPoint(), f"{mark[1]} · стр. {mark[0] + 1}", self)
        else:
            QToolTip.hideText()

    def leaveEvent(self, event):
        self.motion.focus(None)
        QToolTip.hideText()

    def mousePressEvent(self, event):
        _, mark = self.locate(event)
        if mark and event.button() == Qt.LeftButton:
            if mark[2]:
                self.reader.open_bookmark(*mark[2])
            else:
                self.reader.jump(mark[0])

    def paintEvent(self, event):
        marks = self.markers()
        if not marks:
            return
        p = QPainter(self)
        p.setPen(Qt.NoPen)
        left, step = self.spacing(len(marks))
        accent = THEMES[getattr(self.window(), "theme", "navy")]["accent"]
        active = bisect_right([m[0] for m in marks], self.reader.number) - 1
        for i, (_, _, saved) in enumerate(marks):
            strength = self.motion.values.get(i, 0)
            color = "#dc9c34" if saved else accent if i == active or strength > 0.5 else "#8191a8"
            p.setBrush(QColor(color))
            h = round((15 if saved or i == active else 9) + 19 * strength)
            p.drawRoundedRect(
                round(left + (i + 0.5) * step) - 1, (38 - h) // 2, 3 if saved or i == active else 2, h, 1, 1
            )


def measure_pages(identity, font, width, height):
    from pathlib import Path

    from pypdf import PdfReader

    from data.book_import import reader_sections

    path = Path(identity[1])
    try:
        if path.suffix.lower() == ".pdf":
            with path.open("rb") as stream:
                return identity, len(PdfReader(stream).pages)
        sections, first = reader_sections(path)
        return identity, sum(len(page_starts(text, font, width, height)) for text in sections[first:])
    except Exception:
        return identity, 0
