import re
from collections import defaultdict
from math import ceil, cos, sin, sqrt, tau

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ui.styles import text_primary_for, text_secondary_for, theme_colors


class NoteGraph(QWidget):
    selected = Signal(int)
    edit = Signal()

    def __init__(self):
        super().__init__()
        self.setMinimumSize(380, 260)
        self.setMouseTracking(True)
        self.setCursor(Qt.OpenHandCursor)
        self.setAccessibleName("Граф связей заметок")
        self.nodes = {}
        self.edges = []
        self.positions = {}
        self.active = self.hovered = self.dragging = self.origin = None
        self.zoom = 1.0
        self.pan = QPointF()

    def populate(self, notes, links, titles):
        groups = defaultdict(list)
        labels = defaultdict(list)
        for note in notes:
            groups[links.get(note.id, (None,))[0]].append(note)
            labels[note.title.casefold()].append(note.id)
        nodes, edges, positions = {}, [], {}
        count = len(groups)
        cols = max(1, ceil(sqrt(count * 1.5))) if count > 1 else 1
        radius = max((max(150, len(group) * 26) for group in groups.values()), default=150)
        for i, (book, group) in enumerate(groups.items()):
            hub = ("book", book)
            center = QPointF((i % cols) * (radius * 2 + 180), (i // cols) * (radius * 2 + 124))
            nodes[hub] = (titles.get(book, "Общий блокнот"), "book", "")
            positions[hub] = center
            for j, note in enumerate(group):
                angle = tau * j / len(group) + (0.18 if len(group) > 2 else 0)
                distance = max(150, len(group) * 26)
                positions[note.id] = center + QPointF(cos(angle) * distance * 1.32, sin(angle) * distance)
                kind = (
                    "bookmark"
                    if links.get(note.id, (None, None))[1] is not None
                    else ("thought" if note.title.startswith("Размышления · ") else "note")
                )
                nodes[note.id] = (note.title.removeprefix("Размышления · "), kind, note.body)
                edges.append((hub, note.id))
                for target in re.findall(r"\[\[([^\[\]\n]+)\]\]", note.body):
                    for other in labels[target.strip().casefold()]:
                        if other != note.id:
                            edges.append((note.id, other))
        changed = self.nodes.keys() != nodes.keys() or self.edges != edges
        self.nodes, self.edges = nodes, edges
        self.hovered = self.dragging = self.origin = None
        if changed:
            self.positions = positions
            self.fit()
        self.update()

    def fit(self):
        if not self.positions:
            return
        xs = [p.x() for p in self.positions.values()]
        ys = [p.y() for p in self.positions.values()]
        self.zoom = min(
            1.25,
            (self.width() - 24) / (max(xs) - min(xs) + 202),
            (self.height() - 32) / (max(ys) - min(ys) + 115),
        )
        self.pan = -QPointF((max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2) * self.zoom
        self.update()

    def resizeEvent(self, event):
        self.fit()

    def point(self, key):
        return QPointF(self.width() / 2, self.height() / 2) + self.pan + self.positions[key] * self.zoom

    def target(self, pos):
        for key in reversed(self.nodes):
            d = pos - self.point(key)
            if d.manhattanLength() < 20 or (abs(d.x()) < 82 and 12 < d.y() < 39):
                return key
        return None

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        self.origin = event.position()
        self.dragging = self.target(self.origin)
        self.setCursor(Qt.ClosedHandCursor)
        if isinstance(self.dragging, int):
            self.selected.emit(self.dragging)

    def mouseDoubleClickEvent(self, event):
        if isinstance(self.target(event.position()), int):
            self.dragging = self.origin = None
            self.edit.emit()

    def mouseMoveEvent(self, event):
        pos = event.position()
        if self.origin is not None and event.buttons() & Qt.LeftButton:
            delta = pos - self.origin
            if self.dragging is None:
                self.pan += delta
            else:
                self.positions[self.dragging] += delta / self.zoom
            self.origin = pos
        else:
            self.hovered = self.target(pos)
            self.setCursor(Qt.PointingHandCursor if self.hovered is not None else Qt.OpenHandCursor)
            if self.hovered is not None:
                name, _, body = self.nodes[self.hovered]
                self.setToolTip((name + "\n" + " ".join(body.split())[:180]).strip())
            else:
                self.setToolTip("")
        self.update()

    def mouseReleaseEvent(self, event):
        self.origin = self.dragging = None
        self.setCursor(Qt.OpenHandCursor)

    def leaveEvent(self, event):
        self.hovered = None
        self.update()

    def wheelEvent(self, event):
        old = self.zoom
        self.zoom = max(0.08, min(3.0, old * 1.18 ** (event.angleDelta().y() / 120)))
        offset = event.position() - QPointF(self.width() / 2, self.height() / 2)
        self.pan = offset - (offset - self.pan) * (self.zoom / old)
        event.accept()
        self.update()

    def paintEvent(self, event):
        theme = getattr(self.window(), "theme", "navy")
        colors = theme_colors(theme)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(colors["bg2"]))
        painter.drawRoundedRect(self.rect(), 14, 14)
        painter.setPen(QPen(QColor(138, 150, 164, 65), 1.4))
        for x in range(14, self.width(), 26):
            for y in range(14, self.height(), 26):
                painter.drawPoint(x, y)
        if not self.nodes:
            painter.setPen(QColor(text_secondary_for(theme)))
            painter.drawText(self.rect(), Qt.AlignCenter, "Здесь появятся связи между книгами и заметками")
            return
        focus = self.hovered if self.hovered is not None else self.active
        related = {focus}
        accent = QColor(colors["accent_hover"])
        for a, b in self.edges:
            selected = focus in (a, b)
            if selected:
                related.update((a, b))
            pen = QPen(accent if selected else QColor(138, 150, 164, 118), 1.6 if selected else 1)
            if isinstance(a, int):
                pen.setStyle(Qt.DashLine)
            painter.setPen(pen)
            painter.drawLine(self.point(a), self.point(b))
        for key, (title, kind, _) in self.nodes.items():
            pos = self.point(key)
            radius = 11 if kind == "book" else 7
            color = {
                "book": accent,
                "note": QColor(text_primary_for(theme)),
                "bookmark": QColor("#dea347"),
                "thought": QColor("#42b5a4"),
            }[kind]
            painter.setPen(Qt.NoPen)
            if key in (focus, self.active):
                halo = QColor(color)
                halo.setAlpha(58)
                painter.setBrush(halo)
                painter.drawEllipse(pos, radius + 7, radius + 7)
            painter.setBrush(color)
            painter.drawEllipse(pos, radius, radius)
            if self.zoom < 0.48 and key not in related and kind != "book":
                continue
            font = painter.font()
            font.setPixelSize(15 if kind == "book" else 13)
            font.setBold(key == focus or kind == "book")
            painter.setFont(font)
            painter.setPen(
                QColor(
                    text_primary_for(theme) if key in related or kind == "book" else text_secondary_for(theme)
                )
            )
            width = max(95, min(184, round(182 * self.zoom)))
            caption = painter.fontMetrics().elidedText(" ".join(title.split()), Qt.ElideRight, width)
            painter.drawText(QRectF(pos.x() - width / 2, pos.y() + 14, width, 26), Qt.AlignCenter, caption)
