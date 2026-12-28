"""The whole pack on one page: 12 module places, every cell voltage and every temperature sensor."""
import math

from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import QFont, QFontMetricsF, QPainter
from PyQt5.QtWidgets import QWidget

from .protocol import (CELL_MAX_V, CELL_MIN_V, CELLS, MAX_MODULES, SENSOR_CHANNELS, TEMP_MAX_C)

ROWS, COLUMNS = MAX_MODULES // 2, 2
SENSORS_PER_ROW = 7
FONT = "Bahnschrift"


def font(size, bold=False):
    f = QFont(FONT)
    f.setStyleHint(QFont.SansSerif)
    f.setPixelSize(max(8, int(size)))
    if bold:
        f.setWeight(QFont.DemiBold)
    return f


class PackView(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(780, 480)
        self.frame = None
        self.c = {}
        self.warn = (CELL_MAX_V, CELL_MIN_V, TEMP_MAX_C)

    def set_colors(self, c):
        self.c = c
        self.update()

    def set_warnings(self, cell_high, cell_low, temp_high):
        self.warn = (cell_high, cell_low, temp_high)
        self.update()

    def show_frame(self, frame):
        self.frame = frame
        self.update()

    def paintEvent(self, _):
        if not self.c:
            return
        p = QPainter(self)
        c = self.c
        p.fillRect(self.rect(), c["bg"])
        legend = 24
        w, h = self.width() / COLUMNS, (self.height() - legend) / ROWS
        f = self.frame
        marks = (f.highest_cell()[1:], f.lowest_cell()[1:], f.hottest()[1:]) if f else (None,) * 3
        for m in range(MAX_MODULES):
            r = QRectF((m % COLUMNS) * w, (m // COLUMNS) * h, w, h)
            self._module(p, r, m, marks)
        p.setPen(c["line"])
        for i in range(1, ROWS + 1):
            p.drawLine(0, int(i * h), self.width(), int(i * h))
        p.drawLine(int(w), 0, int(w), int(ROWS * h))
        self._legend(p, QRectF(0, ROWS * h, self.width(), legend))

    def _module(self, p, r, m, marks):
        c, f = self.c, self.frame
        fitted = f is not None and m < f.modules
        gutter = max(58.0, r.width() * 0.105)
        r = r.adjusted(10, 5, -8, -5)
        unit = r.height() / 100
        small, normal = min(12, max(9, 9.5 * unit)), min(17, max(10, 12.5 * unit))

        p.setPen(c["text"] if fitted or f is None else c["dim"])
        p.setFont(font(min(24, 19 * unit), True))
        p.drawText(QRectF(r.x(), r.y(), gutter, 24 * unit), Qt.AlignLeft | Qt.AlignVCenter, "M%d" % (m + 1))
        area = QRectF(r.x() + gutter, r.y(), r.width() - gutter, r.height())
        if f is not None and not fitted:
            p.setFont(font(small))
            p.drawText(area, Qt.AlignCenter, "not fitted")
            return
        volts = f.volts[m] if fitted else None
        if fitted:
            p.setFont(font(small + 1))
            for i, text in enumerate(("%.2f V" % sum(volts), "\u0394 %.0f mV" % ((max(volts) - min(volts)) * 1000))):
                p.drawText(QRectF(r.x(), r.y() + (29 + 15 * i) * unit, gutter, 14 * unit),
                           Qt.AlignLeft | Qt.AlignVCenter, text)

        cw = area.width() / CELLS
        size = min(normal, cw * 0.34)
        for i in range(CELLS):
            x = area.x() + i * cw
            p.setFont(font(small - 1))
            p.setPen(c["dim"])
            p.drawText(QRectF(x, r.y(), cw, 11 * unit), Qt.AlignCenter, str(i + 1))
            track = QRectF(x + cw * 0.2, r.y() + 12 * unit, cw * 0.6, 36 * unit)
            p.fillRect(track, c["track"])
            box = QRectF(x + 1, r.y() + 50 * unit, cw - 2, 17 * unit)
            p.setFont(font(size, True))
            if not fitted:
                p.setPen(c["dim"])
                p.drawText(box, Qt.AlignCenter, "\u2013")
                continue
            v = volts[i]
            part = min(1.0, max(0.0, (v - CELL_MIN_V) / (CELL_MAX_V - CELL_MIN_V)))
            out = v > CELL_MAX_V or v < CELL_MIN_V
            near = v >= self.warn[0] or v <= self.warn[1]
            color = "bad_bg" if out else "high" if marks[0] == (m, i) else "low" if marks[1] == (m, i) else "bar"
            p.fillRect(QRectF(track.x(), track.bottom() - track.height() * part, track.width(),
                              track.height() * part), c[color])
            if c["track"] == c["panel"]:
                p.setPen(c["line"])
                p.drawRect(track)
            self._value(p, box, "%.3f" % v, out, near,
                        c[color] if color in ("high", "low") else c["text"])

        # Temperatures: one block as wide as the cells, sensors 1 to 7 above 8 to 14
        block = QRectF(area.x() + cw * 0.2, r.y() + 70 * unit, area.width() - cw * 0.4, 31 * unit)
        tw, th = block.width() / SENSORS_PER_ROW, block.height() / 2
        p.fillRect(block, c["track"])
        size = min(normal, tw * 0.24)
        for s, ch in enumerate(SENSOR_CHANNELS):
            box = QRectF(block.x() + (s % SENSORS_PER_ROW) * tw, block.y() + (s // SENSORS_PER_ROW) * th, tw, th)
            t = f.temps[m][ch] if fitted else math.nan
            hot = marks[2] == (m, s)
            p.setFont(font(size, hot))
            self._value(p, box, "\u2013" if math.isnan(t) else "%.1f" % t, t >= TEMP_MAX_C, t >= self.warn[2],
                        c["high"] if hot else c["text"] if fitted else c["dim"])
        p.setPen(c["line"] if c["track"] == c["panel"] else c["bg"])
        for i in range(1, SENSORS_PER_ROW):
            p.drawLine(QPointF(block.x() + i * tw, block.y()), QPointF(block.x() + i * tw, block.bottom()))
        p.drawLine(QPointF(block.x(), block.y() + th), QPointF(block.right(), block.y() + th))
        if c["track"] == c["panel"]:
            p.drawRect(block)
        p.setFont(font(small))
        p.setPen(c["dim"])
        p.drawText(QRectF(r.x(), block.y(), gutter, th), Qt.AlignLeft | Qt.AlignVCenter, "\u00b0C")

    def _value(self, p, box, text, out, near, pen):
        if out or near:
            p.fillRect(box, self.c["bad_bg" if out else "warn_bg"])
            pen = self.c["bad_text" if out else "warn_text"]
        p.setPen(pen)
        p.drawText(box, Qt.AlignCenter, text)

    def _legend(self, p, r):
        c = self.c
        f = font(11)
        p.setFont(f)
        fm = QFontMetricsF(f)
        x = r.x() + 10
        for color, text in (("bar", "bar: %.1f to %.1f V" % (CELL_MIN_V, CELL_MAX_V)), ("high", "highest"),
                            ("low", "lowest"), ("warn_bg", "over warning level"), ("bad_bg", "over shutdown limit")):
            p.fillRect(QRectF(x, r.center().y() - 4, 9, 9), c[color])
            p.setPen(c["dim"])
            width = fm.horizontalAdvance(text) + 4
            p.drawText(QRectF(x + 14, r.y(), width, r.height()), Qt.AlignLeft | Qt.AlignVCenter, text)
            x += 14 + width + 16
        p.drawText(r.adjusted(0, 0, -8, 0), Qt.AlignRight | Qt.AlignVCenter, "voltages in V, temperatures in \u00b0C")
