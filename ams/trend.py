"""Small time plots of pack values."""
from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import QPainter, QPen, QPolygonF
from PyQt5.QtWidgets import QWidget

from .pack_view import font

GAP = 5.0   # seconds without data: do not draw a line across


class Trend(QWidget):
    def __init__(self, title, series, unit, decimals, min_span, parent=None):
        """series: ((name, index into the points, color key), ...)"""
        super().__init__(parent)
        self.title, self.series, self.unit, self.decimals, self.min_span = title, series, unit, decimals, min_span
        self.points, self.window, self.c = [], 300, {}
        self.setMinimumHeight(54)

    def show_points(self, points, window):
        self.points, self.window = points, window
        self.update()

    def set_colors(self, c):
        self.c = c
        self.update()

    def paintEvent(self, _):
        if not self.c:
            return
        p, c = QPainter(self), self.c
        w, h = self.width(), self.height()
        p.setFont(font(11))
        p.setPen(c["dim"])
        p.drawText(QRectF(12, 2, w, 14), Qt.AlignLeft | Qt.AlignVCenter, self.title)
        x = w - 12
        for name, _i, color in reversed(self.series):
            p.setPen(c[color])
            width = p.fontMetrics().horizontalAdvance(name)
            p.drawText(QRectF(x - width, 2, width + 2, 14), Qt.AlignLeft | Qt.AlignVCenter, name)
            x -= width + 10
        plot = QRectF(12, 21, w - 68, h - 28)
        p.setPen(c["line"])
        p.drawLine(plot.topLeft(), plot.topRight())
        p.drawLine(plot.bottomLeft(), plot.bottomRight())
        if not self.points:
            return
        end = self.points[-1][0]
        shown = [q for q in self.points if q[0] >= end - self.window]
        used = [i for _n, i, _c in self.series]
        low, high = min(q[i] for q in shown for i in used), max(q[i] for q in shown for i in used)
        if high - low < self.min_span:
            mid = (high + low) / 2
            low, high = mid - self.min_span / 2, mid + self.min_span / 2
        p.setPen(c["dim"])
        for y, v in ((plot.top(), high), (plot.bottom(), low)):
            p.drawText(QRectF(plot.right() + 5, y - 7, 60, 14), Qt.AlignLeft | Qt.AlignVCenter,
                       "%.*f" % (self.decimals, v))
        p.setRenderHint(QPainter.Antialiasing)
        step = max(1, len(shown) // max(1, int(plot.width() * 2)))
        for _name, i, color in self.series:
            p.setPen(QPen(c[color], 1.4))
            line, before = QPolygonF(), None
            for q in shown[::step] + ([shown[-1]] if step > 1 else []):
                if before is not None and q[0] - before > max(GAP, step * 2.5):
                    p.drawPolyline(line)
                    line = QPolygonF()
                before = q[0]
                line.append(QPointF(plot.right() - (end - q[0]) / self.window * plot.width(),
                                    plot.bottom() - (q[i] - low) / (high - low) * plot.height()))
            p.drawPolyline(line)
