"""Short-lived local telemetry for the desktop dashboard."""

from collections import deque
from time import monotonic

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget


def rates(previous, current):
    if previous is None or current[0] <= previous[0]:
        return None
    elapsed = current[0] - previous[0]
    delta = [current[i] - previous[i] for i in (1, 2)]
    if min(delta) < 0:
        return None
    return tuple(n / elapsed / 1024 for n in delta)


class Trend(QWidget):
    def __init__(self, network=False):
        super().__init__()
        self.network = network
        self.names = ("DOWN", "UP") if network else ("CPU", "RAM")
        self.colors = ("#42d7ff", "#ffac59") if network else ("#35f4df", "#ff416e")
        self.unit = " KiB/s" if network else "%"
        self.samples = deque(maxlen=220)
        self.seconds = 60
        self.cursor = None
        self.setAccessibleName(" and ".join(self.names) + " history")
        self.setMouseTracking(True)
        self.setFixedHeight(146)

    def record(self, values):
        self.samples.append((monotonic(), values))
        self.update()

    def mouseMoveEvent(self, event):
        self.cursor = event.position().x()
        self.update()

    def leaveEvent(self, event):
        self.cursor = None
        self.update()

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.fillRect(self.rect(), QColor("#030c10"))
            p.setRenderHint(QPainter.Antialiasing)
            p.setFont(QFont("Consolas", 9))
            now = monotonic()
            left, right = 54, self.width()-18
            data = [(right-(now-t)*(right-left)/self.seconds, v)
                    for t, v in self.samples if now-t <= self.seconds and v is not None]
            peak = max((max(v) for _, v in data), default=1)
            top = max(1, int(peak*1.1)+1) if self.network else 100
            for i in range(5):
                y = 38+i*21
                x = round(left+(right-left)*i/4)
                p.setPen(QColor("#173039"))
                p.drawLine(left, y, right, y)
                p.drawLine(x, 38, x, 122)
                p.setPen(QColor("#86aab6"))
                if i%2 == 0:
                    p.drawText(6, y+4, f"{top*(4-i)/4:.3g}")
                    p.drawText(x-12, 139, f"-{self.seconds*(4-i)//4}s" if i<4 else "now")
            if not data:
                p.drawText(left+12, 84, "Waiting for samples")
                return
            focus = data[-1] if self.cursor is None else min(data, key=lambda item: abs(item[0]-self.cursor))
            if self.cursor is not None:
                p.setPen(QColor("#8bb6c0"))
                p.drawLine(round(focus[0]), 32, round(focus[0]), 122)
            for k, color in enumerate(self.colors):
                path = QPainterPath()
                last = None
                for x, values in data:
                    y = 122-84*values[k]/top
                    if last is None or x-last > 3.5*(right-left)/self.seconds:
                        path.moveTo(x, y)
                    else:
                        path.lineTo(x, y)
                    last = x
                p.setPen(QPen(QColor(color), 1.8))
                p.setBrush(Qt.NoBrush)
                p.drawPath(path)
                p.setBrush(QColor(color))
                p.drawEllipse(QPointF(focus[0], 122-84*focus[1][k]/top), 2.6, 2.6)
                p.setPen(QColor(color))
                p.drawText(14+k*self.width()//2, 21, f"{self.names[k]}  {focus[1][k]:.1f}{self.unit}")
